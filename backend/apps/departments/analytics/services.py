"""D19 Phase 1 services: registering sources, computing datasets for a
viewer, provenance and freshness, and small-group suppression.

Analytics administrators (d19.analytics.administer) switch sources on or
off for the family; that gives them no data they couldn't already see
(rule 17), because every dataset is computed per viewer.
"""

from __future__ import annotations

import datetime
import time

from django.db import transaction
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.authz.services import has_active_membership, has_permission
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import DatasetRun, DataSource, SourceSetting
from .sources import REGISTRY

PERM_ADMIN = "d19.analytics.administer"
RUN_RETENTION_DAYS = 30


_SYNCED: dict[str, tuple] = {}  # code -> definition already known to match the database


def _definition(s) -> dict:
    return {
        "department": s.department, "title": s.title, "description": s.description, "method": s.method,
        "unit": s.unit, "version": s.version, "chart": s.chart, "min_group_size": s.min_group_size,
        "sensitive": s.sensitive,
    }


def sync_sources() -> dict[str, DataSource]:
    """Record the code registry in the database (new sources, new versions).
    Writes only what is new or changed, and remembers what's in step, so
    reading datasets doesn't take write locks: parallel dashboard requests would lock SQLite."""
    rows = {r.code: r for r in DataSource.objects.filter(code__in=list(REGISTRY))}
    stale = [code for code, s in REGISTRY.items()
             if _SYNCED.get(code) != tuple(_definition(s).values()) or code not in rows]
    for code in stale:
        wanted = _definition(REGISTRY[code])
        row = rows.get(code)
        if row is None or any(getattr(row, f) != v for f, v in wanted.items()):
            with transaction.atomic():
                row, _ = DataSource.objects.update_or_create(code=code, defaults=wanted)
            rows[code] = row
        _SYNCED[code] = tuple(wanted.values())
    return rows


def _require_member(account, family_group):
    if not has_active_membership(person=account.person, family_group=family_group):
        raise PermissionDeniedError("You are not a member of this family group.")


def is_enabled(source: DataSource, family_group) -> bool:
    setting = SourceSetting.objects.filter(family_group=family_group, source=source).first()
    return setting.enabled if setting else True


def set_enabled(*, account, family_group, code: str, enabled: bool) -> SourceSetting:
    _require_member(account, family_group)
    if not has_permission(account=account, family_group=family_group, permission_code=PERM_ADMIN):
        raise PermissionDeniedError("Only analytics administrators can switch sources on or off.")
    source = sync_sources().get(code)
    if source is None:
        raise ValidationPlatformError("Unknown data source.")
    setting, _ = SourceSetting.objects.update_or_create(
        family_group=family_group, source=source, defaults={"enabled": bool(enabled), "changed_by": account}
    )
    record_audit(department="D19", action="analytics.source_toggled", summary=f"Analytics source {code} {'on' if enabled else 'off'}",
                 actor=account, family_group=family_group, object_type="DataSource", object_id=str(source.id))
    return setting


def suppress(rows, min_group_size: int):
    """Rule 16 / §19.1: hide groups smaller than the threshold. If anything is
    hidden, the total is hidden too, or the missing value could be worked out.
    Hidden groups are dropped entirely, labels included: naming a group that
    has one or two people in it already says something about them
   . Only how many groups were hidden is reported."""
    out, hidden = [], 0
    for label, value in rows:
        if min_group_size and 0 < value < min_group_size:
            hidden += 1
        else:
            out.append({"label": label, "value": value, "suppressed": False})
    total = None if hidden else sum(r["value"] for r in out)
    return out, total, hidden


def run(*, account, family_group, code: str, book=None) -> dict:
    """Compute one dataset for this viewer, record provenance, and return it
    with its freshness and method (§2.3, §10.3)."""
    _require_member(account, family_group)
    sources = sync_sources()
    source, definition = sources.get(code), REGISTRY.get(code)
    if source is None or definition is None:
        raise ValidationPlatformError("Unknown data source.")
    if not is_enabled(source, family_group):
        raise ValidationPlatformError("This data source is switched off for the family.")
    if definition.scope == "book":
        # Phase 3: a book's reports run inside that book, under its own access (refused here, not as "failed").
        from .sources_departments import book_for

        book_for(account, family_group, book)
    started = time.monotonic()
    try:
        raw_rows, considered = (definition.compute(account, family_group, book) if definition.scope == "book"
                                else definition.compute(account, family_group))
        rows, total, hidden = suppress(raw_rows, source.min_group_size)
        status, error = DatasetRun.Status.OK, ""
    except PermissionDeniedError:
        raise  # not allowed to see it: say so, don't record a failure
    except Exception as exc:  # a failing source must show as failed, not as zero
        rows, total, hidden, considered = [], None, 0, 0
        status, error = DatasetRun.Status.FAILED, type(exc).__name__
    duration = round((time.monotonic() - started) * 1000, 1)
    record = DatasetRun.objects.create(
        family_group=family_group, account=account, source=source, definition_version=source.version, status=status,
        records_considered=considered, rows=rows, suppressed_groups=hidden, duration_ms=duration, error=error,
    )
    result = serialize(source, record, total if definition.summable else None)
    if book:
        result["book"] = str(book)
    return result


def prune_runs() -> int:
    """Drop run records past retention. Called from the catalogue (one request
    per page view), not from every dataset request."""
    deleted, _ = DatasetRun.objects.filter(
        created_at__lt=timezone.now() - datetime.timedelta(days=RUN_RETENTION_DAYS)
    ).delete()
    return deleted


def serialize(source: DataSource, record: DatasetRun, total=None) -> dict:
    return {
        "source": source.code,
        "department": source.department,
        "title": source.title,
        "description": source.description,
        "unit": source.unit,
        "chart": source.chart,
        "summable": REGISTRY[source.code].summable if source.code in REGISTRY else True,
        "tone": REGISTRY[source.code].tone if source.code in REGISTRY else "",
        "status": record.status,
        "rows": record.rows,
        "total": total if record.status == DatasetRun.Status.OK else None,
        "provenance": {
            "basis": "Only records you are allowed to see",
            # Phase 4: forecasts are labelled "estimate" and list their assumptions (rules 6-7).
            "kind": REGISTRY[source.code].kind if source.code in REGISTRY else "actual",
            "assumptions": list(REGISTRY[source.code].assumptions) if source.code in REGISTRY else [],
            "method": source.method,
            "definition_version": record.definition_version,
            "records_considered": record.records_considered,
            "suppressed_groups": record.suppressed_groups,
            "min_group_size": source.min_group_size or None,
            "generated_at": record.created_at,
            "error": record.error or None,
        },
    }


def catalogue(*, account, family_group) -> list[dict]:
    """Every registered source, whether it's on, and when this viewer last ran it."""
    _require_member(account, family_group)
    prune_runs()
    out = []
    for code, source in sync_sources().items():
        last = DatasetRun.objects.filter(account=account, family_group=family_group, source=source).first()
        out.append({
            "code": code, "department": source.department, "title": source.title, "description": source.description,
            "method": source.method, "chart": source.chart, "unit": source.unit, "version": source.version,
            "sensitive": source.sensitive, "min_group_size": source.min_group_size or None,
            "scope": REGISTRY[code].scope or None, "kind": REGISTRY[code].kind,
            "enabled": is_enabled(source, family_group),
            "last_run": {"at": last.created_at, "status": last.status} if last else None,
        })
    return out
