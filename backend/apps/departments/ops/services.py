"""D20 Phase 1 operations services.

Operations opens for the active console holder.
Staff access alone grants nothing here, and the office grants no family records.
Every operator action here is audited (rule 11). Nothing here reads family,
business or personal records.
"""

from __future__ import annotations

import datetime

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import checks
from .logging import redact
from .models import HealthSnapshot, InfrastructureComponent, JobRun, Status


def is_technical_operator(account) -> bool:
    return bool(
        account
        and account.is_authenticated
        and account.is_active
        and getattr(account, "is_console_holder", False)
    )


def require_operator(account):
    if not is_technical_operator(account):
        raise PermissionDeniedError("Technical operators only.")


def audit(account, action: str, summary: str, after=None):
    record_audit(department="D20", action=f"ops.{action}", summary=summary, actor=account, after=after)


def history_days() -> int:
    return int(getattr(settings, "HEALTH_HISTORY_DAYS", 7))


@transaction.atomic
def record(results: list[checks.CheckResult]) -> None:
    """Store a snapshot of each check and keep the discovered inventory current."""
    env = checks.environment_name()
    now = timezone.now()
    HealthSnapshot.objects.bulk_create(
        [
            HealthSnapshot(component_key=r.key, status=r.status, latency_ms=r.latency_ms, detail=r.detail, environment=env)
            for r in results
        ]
    )
    for r in results:
        InfrastructureComponent.objects.update_or_create(
            key=r.key,
            defaults={
                "name": r.name,
                "kind": r.kind,
                "environment": env,
                "discovered": True,
                "version": r.version[:64],
                "location": r.location[:255],
                "last_status": r.status,
                "last_checked_at": now,
                "is_active": True,
            },
        )
    HealthSnapshot.objects.filter(created_at__lt=now - datetime.timedelta(days=history_days())).delete()


def run_and_record() -> list[checks.CheckResult]:
    results = checks.run_all()
    record(results)
    return results


def readiness() -> tuple[bool, dict]:
    """For load balancers and Docker: can this instance serve requests?
    Says only ready / not ready and why, in technical terms."""
    db = checks.check_database()
    ready = db.status == Status.OK
    reasons = []
    if db.status == Status.DOWN:
        reasons.append("database unreachable")
    elif db.detail.get("pending_migrations"):
        reasons.append("database migrations pending")
    return ready, {"ready": ready, "reasons": reasons}


# ---- inventory -------------------------------------------------------------------------

MANUAL_FIELDS = {"key", "name", "kind", "version", "location", "responsible", "notes"}


def _clean(data: dict, *, creating: bool) -> dict:
    unknown = set(data) - MANUAL_FIELDS - {"is_active"}
    if unknown:
        raise ValidationPlatformError(f"Unknown fields: {', '.join(sorted(unknown))}.")
    out = {}
    for field_name in MANUAL_FIELDS | {"is_active"}:
        if field_name not in data:
            continue
        value = data[field_name]
        if field_name == "is_active":
            out[field_name] = bool(value)
            continue
        value = (value or "").strip()
        if field_name == "kind":
            try:
                value = InfrastructureComponent.Kind(value).value
            except ValueError as exc:
                raise ValidationPlatformError("Unknown component kind.") from exc
        if field_name == "location" and "@" in value:
            raise ValidationPlatformError("Record a host and port, not a URL with credentials.")
        out[field_name] = value
    if creating:
        for required in ("key", "name", "kind"):
            if not out.get(required):
                raise ValidationPlatformError(f"{required} is required.")
    return out


def add_component(*, account, data: dict) -> InfrastructureComponent:
    require_operator(account)
    fields = _clean(data, creating=True)
    if InfrastructureComponent.objects.filter(key=fields["key"]).exists():
        raise ValidationPlatformError("A component with that key already exists.")
    component = InfrastructureComponent.objects.create(environment=checks.environment_name(), **fields)
    audit(account, "inventory.added", f"Infrastructure component added: {component.name}", {"key": component.key})
    return component


def update_component(*, account, component: InfrastructureComponent, data: dict) -> InfrastructureComponent:
    require_operator(account)
    fields = _clean(data, creating=False)
    if component.discovered and set(fields) - {"responsible", "notes"}:
        raise ValidationPlatformError("Discovered components are kept up to date automatically; only who is responsible and notes can be edited.")
    fields.pop("key", None)
    for name, value in fields.items():
        setattr(component, name, value)
    component.save()
    audit(account, "inventory.updated", f"Infrastructure component updated: {component.name}", {"changed": sorted(fields)})
    return component


# ---- jobs (name and outcome only; never arguments) ---------------------------------


def record_job_start(task_name: str, *, celery_id: str = "", retries: int = 0) -> JobRun:
    """Open a JobRun. Callers must pass the task name only, never args or kwargs."""
    try:
        retry_count = max(0, int(retries or 0))
    except (TypeError, ValueError):
        retry_count = 0
    return JobRun.objects.create(
        task_name=(task_name or "unknown")[:255],
        celery_id=(celery_id or "")[:64],
        status=JobRun.Status.STARTED,
        started_at=timezone.now(),
        retries=retry_count,
    )


def record_job_finish(task_name: str, *, celery_id: str = "", success: bool, error: str = "") -> JobRun:
    """Close the matching JobRun. `error` should be an exception class name, already free of payloads."""
    cleaned = redact(error)[:500] if error else ""
    cid = (celery_id or "")[:64]
    run = None
    if cid:
        run = JobRun.objects.filter(celery_id=cid, status=JobRun.Status.STARTED).order_by("-started_at").first()
        if run is None:
            run = JobRun.objects.filter(celery_id=cid).order_by("-started_at").first()
    now = timezone.now()
    if run is None:
        return JobRun.objects.create(
            task_name=(task_name or "unknown")[:255],
            celery_id=cid,
            status=JobRun.Status.SUCCEEDED if success else JobRun.Status.FAILED,
            started_at=now,
            finished_at=now,
            error=cleaned or ("" if success else "Failed"),
        )
    if run.status == JobRun.Status.SUCCEEDED:
        return run
    if run.status == JobRun.Status.FAILED:
        if cleaned and run.error in ("", "Failed"):
            run.error = cleaned
        if run.finished_at is None:
            run.finished_at = now
        run.save(update_fields=["error", "finished_at", "updated_at"])
        return run
    run.status = JobRun.Status.SUCCEEDED if success else JobRun.Status.FAILED
    run.finished_at = now
    if cleaned:
        run.error = cleaned
    elif not success:
        run.error = "Failed"
    run.save(update_fields=["status", "finished_at", "error", "updated_at"])
    return run
