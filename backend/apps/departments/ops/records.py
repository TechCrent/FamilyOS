"""D20 phases 2–4: operator records.

Every write is an auditable row. None of these functions shell out, apply
schema changes, copy backups, restart services, or read family tables.
"""

from __future__ import annotations

import datetime
import re

from django.db import transaction
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.platform.common.exceptions import ValidationPlatformError

from . import backup_state, checks, jobs, services
from .environment import ENVIRONMENTS
from .logging import redact
from .models import (
    BackupRun,
    ChangeRecord,
    IntegrityCheck,
    JobRun,
    PrivilegedAccessRequest,
    Release,
    TechnicalIncident,
)

_SECRET = re.compile(r"(?i)password\s*=|api[_-]?key")
# Pasted chat exports and mail headers. Ordinary incident notes do not look like these.
_PRIVATE_MESSAGE = re.compile(
    r"(?ims)(whatsapp chat with\b|"
    r"\b\d{1,2}/\d{1,2}/\d{2,4},\s+\d{1,2}:\d{2}\s+-\s+\w+:\s+\S|"
    r"^\s*from:\s*\S+@\S+\s*$.*^\s*subject:)"
)

_INCIDENT_NEXT = {
    TechnicalIncident.Status.REPORTED: TechnicalIncident.Status.ACKNOWLEDGED,
    TechnicalIncident.Status.ACKNOWLEDGED: TechnicalIncident.Status.INVESTIGATING,
    TechnicalIncident.Status.INVESTIGATING: TechnicalIncident.Status.MITIGATED,
    TechnicalIncident.Status.MITIGATED: TechnicalIncident.Status.RESOLVED,
    TechnicalIncident.Status.RESOLVED: TechnicalIncident.Status.REVIEWED,
}

_BACKUP_WARNING = (
    "Recovery is not demonstrated. The latest database backup is missing, unverified, or older than 7 days. "
    "A row in this list is not proof that a restore works."
)
_BACKUP_NOTE = "These rows record backups that already happened. Verification and restore tests are records too."
_DETAIL_KEYS = {"connected", "vendor", "pending_migrations", "error"}


def _reject_unknown(data: dict, allowed: set[str]) -> None:
    unknown = set(data) - allowed
    if unknown:
        raise ValidationPlatformError(f"Unknown fields: {', '.join(sorted(unknown))}.")


def _text(value, field: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValidationPlatformError(f"{field} must be a string.")
    return value


def guard_text(value, *, field: str) -> str:
    """Redact leftover secrets. Refuse passwords, API keys, and pasted private messages."""
    text = _text(value, field).strip()
    if _SECRET.search(text):
        raise ValidationPlatformError(f"{field} cannot contain a password or API key.")
    if _PRIVATE_MESSAGE.search(text):
        raise ValidationPlatformError(
            f"{field} looks like a family member's message. Record the technical fact only."
        )
    return redact(text)


def _choice(enum, value, label: str) -> str:
    try:
        return enum(value).value
    except ValueError as exc:
        raise ValidationPlatformError(f"Unknown {label}.") from exc


def _environment(value) -> str:
    env = _text(value, "environment").strip() if value else checks.environment_name()
    if env not in ENVIRONMENTS:
        raise ValidationPlatformError(f"environment must be one of: {', '.join(ENVIRONMENTS)}.")
    return env


def _username(user) -> str | None:
    # Account username only. Never the linked person, which is family data.
    return user.username if user else None


def _when(value, field: str):
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise ValidationPlatformError(f"{field} must be an ISO date and time.")
    parsed = parse_datetime(value)
    if parsed is None:
        raise ValidationPlatformError(f"{field} must be an ISO date and time.")
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, datetime.timezone.utc)
    return parsed


def migration_names() -> tuple[list[str], list[str]]:
    """Applied and unapplied migration names. Reads the loader; applies nothing."""
    from django.db import connection
    from django.db.migrations.loader import MigrationLoader

    loader = MigrationLoader(connection, ignore_no_migrations=True)
    applied = {f"{app}.{name}" for app, name in loader.applied_migrations}
    on_disk = {f"{app}.{name}" for app, name in loader.disk_migrations}
    return sorted(applied), sorted(on_disk - applied)


def migration_report() -> dict:
    applied, unapplied = migration_names()
    return {
        "applied_count": len(applied),
        "unapplied_count": len(unapplied),
        "applied": applied,
        "unapplied": unapplied,
    }


# ---- releases -----------------------------------------------------------------------


def release_payload(release: Release) -> dict:
    return {
        "id": str(release.id),
        "version": release.version,
        "environment": release.environment,
        "status": release.status,
        "summary": release.summary,
        "started_at": release.started_at,
        "finished_at": release.finished_at,
        "rollback_reason": release.rollback_reason,
        "recorded_by": _username(release.recorded_by),
        "effect": "record_only",
    }


@transaction.atomic
def create_release(*, account, data: dict) -> Release:
    services.require_operator(account)
    _reject_unknown(data, {"version", "environment", "summary"})
    version = guard_text(data.get("version"), field="Version")
    if not version:
        raise ValidationPlatformError("version is required.")
    if len(version) > 64:
        raise ValidationPlatformError("version is too long.")
    release = Release.objects.create(
        version=version,
        environment=_environment(data.get("environment")),
        summary=guard_text(data.get("summary"), field="Summary"),
        status=Release.Status.PLANNED,
        recorded_by=account,
    )
    services.audit(
        account, "release.created", f"Release {release.version} recorded",
        {"id": str(release.id), "effect": "record_only"},
    )
    return release


@transaction.atomic
def act_on_release(*, account, release: Release, data: dict) -> Release:
    services.require_operator(account)
    _reject_unknown(data, {"action", "reason"})
    action = _text(data.get("action"), "action").strip()
    now = timezone.now()
    if action == "start":
        if release.status != Release.Status.PLANNED:
            raise ValidationPlatformError("Only a planned release can be marked in progress.")
        release.status = Release.Status.IN_PROGRESS
        release.started_at = release.started_at or now
        audit_action = "release.started"
    elif action == "complete":
        if release.status not in {Release.Status.PLANNED, Release.Status.IN_PROGRESS}:
            raise ValidationPlatformError("Only a planned or in-progress release can be marked completed.")
        release.status = Release.Status.COMPLETED
        release.started_at = release.started_at or now
        release.finished_at = now
        audit_action = "release.completed"
    elif action == "rollback":
        if release.status not in {Release.Status.IN_PROGRESS, Release.Status.COMPLETED}:
            raise ValidationPlatformError("Only an in-progress or completed release can be marked rolled back.")
        reason = guard_text(data.get("reason"), field="Reason")
        if not reason:
            raise ValidationPlatformError("Rollback requires a reason. This records the decision and undoes nothing.")
        release.status = Release.Status.ROLLED_BACK
        release.rollback_reason = reason
        release.finished_at = release.finished_at or now
        audit_action = "release.rolled_back"
    else:
        raise ValidationPlatformError("Unknown action. Use start, complete, or rollback.")
    release.save()
    services.audit(
        account, audit_action, f"Release {release.version} marked {release.status}",
        {"id": str(release.id), "status": release.status, "effect": "record_only"},
    )
    return release


# ---- integrity ----------------------------------------------------------------------


@transaction.atomic
def run_integrity_check(*, account, data: dict | None = None) -> IntegrityCheck:
    """Confirm the database answers and count unapplied migrations. Read-only."""
    services.require_operator(account)
    _reject_unknown(data or {}, set())
    from django.db import connection

    detail: dict = {"connected": False, "vendor": connection.vendor}
    pending = 0
    status = "down"
    try:
        connection.ensure_connection()
        detail["connected"] = True
        _applied, unapplied = migration_names()
        pending = len(unapplied)
        detail["pending_migrations"] = pending
        status = "degraded" if pending else "ok"
    except Exception as exc:
        detail["error"] = type(exc).__name__
        status = "down"
    detail = {key: value for key, value in detail.items() if key in _DETAIL_KEYS}
    row = IntegrityCheck.objects.create(
        at=timezone.now(),
        status=status,
        pending_migrations=pending,
        detail=detail,
        recorded_by=account,
    )
    services.audit(
        account, "integrity.checked", f"Database integrity recorded as {row.status}",
        {"id": str(row.id), "status": row.status, "pending_migrations": pending},
    )
    return row


def integrity_payload(row: IntegrityCheck) -> dict:
    return {
        "id": str(row.id),
        "at": row.at,
        "status": row.status,
        "pending_migrations": row.pending_migrations,
        "detail": row.detail,
        "effect": "record_only",
    }


# ---- jobs ---------------------------------------------------------------------------


def job_payload(run: JobRun) -> dict:
    return {
        "id": str(run.id),
        "task_name": run.task_name,
        "celery_id": run.celery_id,
        "status": jobs.shown_status(run),
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "error": run.error,
        "retries": run.retries,
    }


# ---- backups ------------------------------------------------------------------------


def _location(value) -> str:
    location = guard_text(value, field="Location")
    if not location:
        raise ValidationPlatformError("location is required.")
    if "://" in location and "@" in location:
        raise ValidationPlatformError("Record a path or label, not a URL with credentials.")
    return location[:255]


def backup_payload(backup: BackupRun) -> dict:
    return {
        "id": str(backup.id),
        "kind": backup.kind,
        "location": backup.location,
        "started_at": backup.started_at,
        "finished_at": backup.finished_at,
        "status": backup.status,
        "checksum": backup.checksum,
        "notes": backup.notes,
        "recorded_by": _username(backup.recorded_by),
        "automatic": _automatic(backup),
        "kept": backup_state.kept(backup),
        "effect": "record_only",
    }


def _automatic(backup: BackupRun) -> bool:
    return backup.recorded_by_id is None and backup.location.startswith("s3:")


def _refuse_automatic(backup: BackupRun) -> None:
    if _automatic(backup):
        raise ValidationPlatformError("The server checks its nightly backups itself, so they can't be marked by hand.")


def latest_database_backup() -> BackupRun | None:
    return (
        BackupRun.objects.filter(kind=BackupRun.Kind.DATABASE)
        .annotate(when=Coalesce("finished_at", "started_at", "created_at"))
        .order_by("-when")
        .first()
    )


def recovery_not_demonstrated() -> bool:
    """With nightly backups on, only what is really in the storage counts; without them, the rows written by hand do."""
    if (nightly := backup_state.current())["set_up"]:
        return nightly["state"] != "ok"
    latest = latest_database_backup()
    if latest is None:
        return True
    if latest.status not in {BackupRun.Status.VERIFIED, BackupRun.Status.RESTORE_TESTED}:
        return True
    when = latest.finished_at or latest.started_at or latest.created_at
    return when < timezone.now() - datetime.timedelta(days=7)


def backup_list_payload() -> dict:
    flagged = recovery_not_demonstrated()
    return {
        "effect": "record_only",
        "nightly": backup_state.current(),
        "recovery_not_demonstrated": flagged,
        "warning": _BACKUP_WARNING if flagged else None,
        "note": _BACKUP_NOTE,
        "results": [backup_payload(row) for row in BackupRun.objects.select_related("recorded_by")[:200]],
    }


@transaction.atomic
def record_backup(*, account, data: dict) -> BackupRun:
    services.require_operator(account)
    _reject_unknown(data, {"kind", "location", "started_at", "finished_at", "notes", "status"})
    kind = _choice(BackupRun.Kind, _text(data.get("kind"), "kind").strip(), "backup kind")
    status = _text(data.get("status") or BackupRun.Status.RECORDED, "status").strip()
    if status not in {BackupRun.Status.RECORDED, BackupRun.Status.FAILED}:
        raise ValidationPlatformError("Record the backup as recorded or failed. Verification is a separate step.")
    now = timezone.now()
    backup = BackupRun.objects.create(
        kind=kind,
        location=_location(data.get("location")),
        started_at=_when(data.get("started_at"), "started_at") or now,
        finished_at=_when(data.get("finished_at"), "finished_at"),
        status=status,
        notes=guard_text(data.get("notes"), field="Notes"),
        recorded_by=account,
    )
    services.audit(
        account, "backup.recorded", f"{backup.kind} backup recorded as {backup.status}",
        {"id": str(backup.id), "kind": backup.kind, "status": backup.status, "effect": "record_only"},
    )
    return backup


@transaction.atomic
def verify_backup(*, account, backup: BackupRun, data: dict) -> BackupRun:
    services.require_operator(account)
    _reject_unknown(data, {"checksum"})
    _refuse_automatic(backup)
    if backup.status == BackupRun.Status.FAILED:
        raise ValidationPlatformError("A failed backup cannot be verified.")
    if backup.status == BackupRun.Status.RESTORE_TESTED:
        raise ValidationPlatformError("This backup is already recorded as restore-tested.")
    # Checksums are long hex strings. Reject secrets, but do not run the log-blob
    # redactor, which would replace a real SHA-256 with "[redacted]".
    checksum = _text(data.get("checksum"), "Checksum").strip()
    if _SECRET.search(checksum) or _PRIVATE_MESSAGE.search(checksum):
        raise ValidationPlatformError("Checksum cannot contain a password, API key, or message.")
    if not checksum:
        raise ValidationPlatformError("Verification requires a checksum.")
    if len(checksum) > 128:
        raise ValidationPlatformError("Checksum is too long.")
    backup.checksum = checksum
    backup.status = BackupRun.Status.VERIFIED
    backup.save(update_fields=["checksum", "status", "updated_at"])
    services.audit(
        account, "backup.verified", f"{backup.kind} backup marked verified",
        {"id": str(backup.id), "effect": "record_only"},
    )
    return backup


@transaction.atomic
def restore_test_backup(*, account, backup: BackupRun, data: dict) -> BackupRun:
    services.require_operator(account)
    _reject_unknown(data, {"note", "notes"})
    _refuse_automatic(backup)
    if backup.status == BackupRun.Status.FAILED:
        raise ValidationPlatformError("A failed backup cannot be marked restore-tested.")
    note = guard_text(data.get("note") or data.get("notes"), field="Note")
    if not note:
        raise ValidationPlatformError("A restore test requires a note of what was checked.")
    backup.notes = f"{backup.notes}\nRestore test: {note}".strip()
    backup.status = BackupRun.Status.RESTORE_TESTED
    backup.save(update_fields=["notes", "status", "updated_at"])
    services.audit(
        account, "backup.restore_tested", f"{backup.kind} backup marked restore-tested",
        {"id": str(backup.id), "effect": "record_only"},
    )
    return backup


# ---- incidents ----------------------------------------------------------------------


def _next_incident_reference() -> str:
    from django.db import connection

    year = timezone.now().year
    prefix = f"INC-TECH-{year}-"
    qs = TechnicalIncident.objects.filter(reference__startswith=prefix)
    if connection.features.has_select_for_update:
        qs = qs.select_for_update()
    number = 1
    for ref in qs.values_list("reference", flat=True):
        try:
            number = max(number, int(ref.rsplit("-", 1)[-1]) + 1)
        except ValueError:
            continue
    return f"{prefix}{number:04d}"


def _append_note(incident: TechnicalIncident, account, text: str) -> None:
    cleaned = guard_text(text, field="Note")
    if not cleaned:
        raise ValidationPlatformError("Note text is required.")
    timeline = list(incident.timeline or [])
    timeline.append({
        "at": timezone.now().isoformat(),
        "by": str(account.id),
        "text": cleaned,
        "status": incident.status,
    })
    incident.timeline = timeline


def incident_payload(incident: TechnicalIncident) -> dict:
    return {
        "id": str(incident.id),
        "reference": incident.reference,
        "severity": incident.severity,
        "status": incident.status,
        "summary": incident.summary,
        "timeline": incident.timeline,
        "resolution_confirmation": incident.resolution_confirmation,
        "same_operator": incident.same_operator,
        "reported_by": _username(incident.reported_by),
        "resolved_by": _username(incident.resolved_by),
        "reviewed_by": _username(incident.reviewed_by),
        "effect": "record_only",
    }


@transaction.atomic
def report_incident(*, account, data: dict) -> TechnicalIncident:
    services.require_operator(account)
    _reject_unknown(data, {"summary", "severity"})
    summary = guard_text(data.get("summary"), field="Summary")
    if not summary:
        raise ValidationPlatformError("summary is required.")
    severity = _choice(TechnicalIncident.Severity, _text(data.get("severity"), "severity").strip(), "severity")
    incident = TechnicalIncident.objects.create(
        reference=_next_incident_reference(),
        severity=severity,
        summary=summary,
        status=TechnicalIncident.Status.REPORTED,
        reported_by=account,
        timeline=[{
            "at": timezone.now().isoformat(),
            "by": str(account.id),
            "text": summary,
            "status": TechnicalIncident.Status.REPORTED,
        }],
    )
    services.audit(
        account, "incident.reported", f"Technical incident {incident.reference} reported",
        {"id": str(incident.id), "reference": incident.reference, "severity": incident.severity},
    )
    return incident


@transaction.atomic
def act_on_incident(*, account, incident: TechnicalIncident, data: dict) -> TechnicalIncident:
    services.require_operator(account)
    _reject_unknown(data, {"action", "note", "confirmation"})
    action = _text(data.get("action"), "action").strip()
    if action == "note":
        _append_note(incident, account, data.get("note") or "")
        incident.save(update_fields=["timeline", "updated_at"])
        services.audit(
            account, "incident.updated", f"Note added to {incident.reference}",
            {"id": str(incident.id), "status": incident.status},
        )
        return incident
    expected = _INCIDENT_NEXT.get(incident.status)
    if action != expected:
        raise ValidationPlatformError(
            f"Incident cannot move from {incident.status} to {action or 'that status'}."
        )
    if action == TechnicalIncident.Status.RESOLVED:
        confirmation = guard_text(data.get("confirmation"), field="Confirmation")
        if not confirmation:
            raise ValidationPlatformError("Resolving requires a written confirmation.")
        incident.resolution_confirmation = confirmation
        incident.resolved_by = account
        incident.status = TechnicalIncident.Status.RESOLVED
        _append_note(incident, account, confirmation)
    elif action == TechnicalIncident.Status.REVIEWED:
        from django.contrib.auth import get_user_model

        staff_count = get_user_model().objects.filter(is_staff=True, is_active=True).count()
        prior = incident.resolved_by_id or incident.reported_by_id
        same = prior is not None and prior == account.id
        if same and staff_count > 1:
            raise ValidationPlatformError("A different technical operator should review this incident.")
        incident.same_operator = bool(same)
        incident.reviewed_by = account
        incident.status = TechnicalIncident.Status.REVIEWED
        if data.get("note"):
            _append_note(incident, account, data.get("note"))
    else:
        incident.status = action
        if data.get("note"):
            _append_note(incident, account, data.get("note"))
    incident.save()
    services.audit(
        account, "incident.updated", f"Technical incident {incident.reference} marked {incident.status}",
        {"id": str(incident.id), "status": incident.status, "same_operator": incident.same_operator},
    )
    return incident


# ---- changes ------------------------------------------------------------------------


def change_payload(change: ChangeRecord) -> dict:
    return {
        "id": str(change.id),
        "title": change.title,
        "reason": change.reason,
        "environment": change.environment,
        "status": change.status,
        "requested_by": _username(change.requested_by),
        "approved_by": _username(change.approved_by),
        "effect": "record_only",
    }


@transaction.atomic
def propose_change(*, account, data: dict) -> ChangeRecord:
    services.require_operator(account)
    _reject_unknown(data, {"title", "reason", "environment"})
    title = guard_text(data.get("title"), field="Title")
    reason = guard_text(data.get("reason"), field="Reason")
    if not title:
        raise ValidationPlatformError("title is required.")
    if not reason:
        raise ValidationPlatformError("reason is required.")
    if len(title) > 255:
        raise ValidationPlatformError("title is too long.")
    change = ChangeRecord.objects.create(
        title=title,
        reason=reason,
        environment=_environment(data.get("environment")),
        status=ChangeRecord.Status.PROPOSED,
        requested_by=account,
    )
    services.audit(
        account, "change.proposed", f"Change proposed: {change.title}",
        {"id": str(change.id), "effect": "record_only"},
    )
    return change


@transaction.atomic
def act_on_change(*, account, change: ChangeRecord, data: dict) -> ChangeRecord:
    services.require_operator(account)
    _reject_unknown(data, {"action"})
    action = _text(data.get("action"), "action").strip()
    if action == "approve":
        if change.status != ChangeRecord.Status.PROPOSED:
            raise ValidationPlatformError("Only a proposed change can be approved.")
        if change.requested_by_id is None or change.requested_by_id == account.id:
            raise ValidationPlatformError("The requester cannot approve their own change.")
        change.status = ChangeRecord.Status.APPROVED
        change.approved_by = account
        audit_action = "change.approved"
    elif action == "reject":
        if change.status != ChangeRecord.Status.PROPOSED:
            raise ValidationPlatformError("Only a proposed change can be rejected.")
        change.status = ChangeRecord.Status.REJECTED
        audit_action = "change.rejected"
    elif action == "done":
        if change.status != ChangeRecord.Status.APPROVED:
            raise ValidationPlatformError("A change is recorded done only after a different operator approves it.")
        change.status = ChangeRecord.Status.DONE
        audit_action = "change.done"
    else:
        raise ValidationPlatformError("Unknown action. Use approve, reject, or done.")
    change.save()
    services.audit(
        account, audit_action, f"Change {change.title} marked {change.status}",
        {"id": str(change.id), "status": change.status, "effect": "record_only"},
    )
    return change


# ---- privileged access (no grant, no data) ------------------------------------------


def privileged_payload(row: PrivilegedAccessRequest) -> dict:
    return {
        "id": str(row.id),
        "purpose": row.purpose,
        "status": row.status,
        "requested_by": _username(row.requested_by),
        "decided_by": _username(row.decided_by),
        "created_at": row.created_at,
        "data_access": False,
        "effect": "record_only",
    }


@transaction.atomic
def request_privileged_access(*, account, data: dict) -> PrivilegedAccessRequest:
    services.require_operator(account)
    _reject_unknown(data, {"purpose"})
    purpose = guard_text(data.get("purpose"), field="Purpose")
    if not purpose:
        raise ValidationPlatformError("purpose is required.")
    row = PrivilegedAccessRequest.objects.create(
        purpose=purpose,
        status=PrivilegedAccessRequest.Status.REQUESTED,
        requested_by=account,
    )
    services.audit(
        account, "access.requested", "Privileged access requested",
        {"id": str(row.id), "data_access": False},
    )
    return row


@transaction.atomic
def act_on_privileged_access(*, account, row: PrivilegedAccessRequest, data: dict) -> PrivilegedAccessRequest:
    services.require_operator(account)
    _reject_unknown(data, {"action"})
    action = _text(data.get("action"), "action").strip()
    if action in {"approve", "grant"}:
        raise ValidationPlatformError(
            "There is no approval that grants data. Technical access stays separate from family records."
        )
    if action not in {"deny", "close"}:
        raise ValidationPlatformError("The only actions are deny and close.")
    if row.status != PrivilegedAccessRequest.Status.REQUESTED:
        raise ValidationPlatformError("This request is already closed.")
    if row.requested_by_id is not None and row.requested_by_id == account.id:
        raise ValidationPlatformError("A second technical operator has to deny or close this request.")
    if action == "deny":
        row.status = PrivilegedAccessRequest.Status.DENIED
        audit_action = "access.denied"
    else:
        row.status = PrivilegedAccessRequest.Status.EXPIRED
        audit_action = "access.closed"
    row.decided_by = account
    row.save(update_fields=["status", "decided_by", "updated_at"])
    services.audit(
        account, audit_action, f"Privileged access request marked {row.status}",
        {"id": str(row.id), "status": row.status, "data_access": False},
    )
    return row
