"""D20 Phase 1 operations services.

Operations opens for the active console holder.
Staff access alone grants nothing here, and the office grants no family records.
Every operator action here is audited (rule 11). Nothing here reads family,
business or personal records.
"""

from __future__ import annotations

import datetime
import logging

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import checks, service_checks
from .logging import redact
from .models import HealthSnapshot, InfrastructureComponent, JobRun, Status

logger = logging.getLogger(__name__)
WEB_SERVER_EVERY_SECONDS = 4 * 60  # a little under the worker's 5 minutes
JOB_KEEP_DAYS = 2  # runs that worked or were cut off: the jobs list only needs recent ones
JOB_FAILED_KEEP_DAYS = 14  # failures are kept longer, so a problem can still be looked into
JOB_DELETE_BATCH = 500  # deleted in small pieces so a small database is never locked for long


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
    trim_job_history(now)


def trim_job_history(now=None) -> int:
    """Delete old job records in batches. Worked runs go after 2 days and failed ones after 14, but the newest
    successful run of every job is always kept: the Overview shows when each job last worked. Returns how many went."""
    now = now or timezone.now()
    worked = JobRun.objects.filter(status=JobRun.Status.SUCCEEDED)
    keep = [worked.filter(task_name=name).order_by("-started_at").values_list("id", flat=True).first()
            for name in worked.order_by().values_list("task_name", flat=True).distinct()]
    old = Q(status=JobRun.Status.FAILED, started_at__lt=now - datetime.timedelta(days=JOB_FAILED_KEEP_DAYS)) | (
        ~Q(status=JobRun.Status.FAILED) & Q(started_at__lt=now - datetime.timedelta(days=JOB_KEEP_DAYS)))
    removed = 0
    while True:
        ids = list(JobRun.objects.filter(old).exclude(id__in=keep).values_list("id", flat=True)[:JOB_DELETE_BATCH])
        if not ids:
            return removed
        removed += JobRun.objects.filter(id__in=ids).delete()[0]


def run_and_record(keys=None) -> list[checks.CheckResult]:
    """Every check, or only the ones named."""
    results = checks.run_all() if keys is None else checks.run(keys)
    record(results)
    return results


def record_web_server() -> None:
    """The web server records its own state when it is asked whether it is ready, at most every few minutes."""
    try:
        if cache.add("ops:web-server-recorded", True, WEB_SERVER_EVERY_SECONDS):
            run_and_record(checks.WEB_SERVER_CHECKS)
    except Exception as exc:  # noqa: BLE001 - keeping history must never make a ready server look unready
        logger.warning("The server's own state couldn't be recorded: %s", type(exc).__name__)


def run_from_worker() -> list[checks.CheckResult]:
    """The scheduled checks. The worker can't see the web server's settings or disk, so it calls the server from
    outside, as a phone would, and the server records its own part. No answer is recorded as down."""
    results = run_and_record([key for key in checks.CHECKS if key not in checks.WEB_SERVER_CHECKS])
    if service_checks.server_answers() is False:
        down = checks.CheckResult(key="application", name="Backend application", status=Status.DOWN,
                                  kind=InfrastructureComponent.Kind.APPLICATION, detail={"error": "no answer"})
        record([down])
        results = [*results, down]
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
