"""D19 Phase 2: private report definitions, immutable runs, templates,
KPIs and formula-safe CSV export (spec §5–§7, §19, §25).

A definition stores source codes, never another person's rows. Running it
calls each registered source for this viewer only. Disabled sources are
skipped. A source that raises is failed, with empty rows, never a zero.
Old runs keep the snapshot taken at the time, so later edits do not
rewrite them.

KPIs compare one source with a target when the figure is complete. A
failure is not a miss. Suppressed groups are not a miss. The result decides
nothing: it does not create tasks, payments, or any other record.

No forecasts, scenarios, scheduled delivery, alerts, or external sharing.
"""

from __future__ import annotations

import csv
import io
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from rest_framework.exceptions import NotFound

from apps.platform.audit.services import record_audit
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import KpiDefinition, ReportDefinition, ReportRun
from .services import _require_member, is_enabled, suppress, sync_sources
from .sources import REGISTRY
from .templates import BY_CODE, TEMPLATES

NOTICE = "Derived figures. Not an authoritative record."
KPI_NOTICE = "Informational only. Missing a target does not create a task, a payment, or any other record."
_FORMULA = "=+-@"


def list_templates(*, account, family_group) -> list[dict]:
    _require_member(account, family_group)
    return [_public_template(item) for item in TEMPLATES]


def list_definitions(*, account, family_group) -> list[dict]:
    _require_member(account, family_group)
    rows = ReportDefinition.objects.filter(owner=account, family_group=family_group)
    return [serialize_definition(row) for row in rows]


def create_definition(*, account, family_group, title="", description="", source_codes=None, template=None) -> ReportDefinition:
    _require_member(account, family_group)
    chosen = _template(template)
    title = str(title or "").strip()
    description = str(description or "")
    codes = list(chosen["source_codes"]) if chosen else None
    if not title and chosen:
        title = chosen["title"]
    if not description and chosen:
        description = chosen["description"]
    if source_codes is not None:
        codes = _clean_codes(source_codes)
    if not codes:
        raise ValidationPlatformError("Choose at least one data source.")
    _known(codes)
    title = _title(title)
    row = ReportDefinition.objects.create(
        family_group=family_group, owner=account, title=title, description=description, source_codes=codes,
    )
    _audit(account, family_group, "analytics.report_created", "ReportDefinition", row.id, "Created a private report.")
    return row


def update_definition(*, account, family_group, definition_id, title=None, description=None, source_codes=None) -> ReportDefinition:
    """Change the definition from now on. Stored runs keep their snapshots."""
    row = _own_definition(account, family_group, definition_id)
    if title is not None:
        row.title = _title(title)
    if description is not None:
        row.description = str(description)
    if source_codes is not None:
        codes = _clean_codes(source_codes)
        if not codes:
            raise ValidationPlatformError("Choose at least one data source.")
        _known(codes)
        row.source_codes = codes
    row.save()
    _audit(account, family_group, "analytics.report_edited", "ReportDefinition", row.id, "Edited a private report.")
    return row


def delete_definition(*, account, family_group, definition_id) -> None:
    """Your own report only. Past runs are kept as they were."""
    definition = _own_definition(account, family_group, definition_id)
    _audit(account, family_group, "analytics.report_deleted", "ReportDefinition", definition.id, "Deleted a private report.")
    definition.delete()  # its runs stay, unchanged, as the record of what was shown (rule 8)


def get_definition(*, account, family_group, definition_id) -> dict:
    return serialize_definition(_own_definition(account, family_group, definition_id))


def run_report(*, account, family_group, definition_id) -> dict:
    """Compute every source for this owner and store an immutable run."""
    definition = _own_definition(account, family_group, definition_id)
    codes = [code for code in list(definition.source_codes or []) if isinstance(code, str)]
    sources = sync_sources()
    results = [_compute_source(account, family_group, code, sources) for code in codes]
    snapshot = {
        "title": definition.title,
        "source_codes": codes,
        "definition_versions": {result["source"]: result["definition_version"] for result in results},
    }
    run = ReportRun.objects.create(
        family_group=family_group,
        owner=account,
        definition=definition,
        status=_overall(results),
        snapshot=snapshot,
        results=results,
    )
    _audit(account, family_group, "analytics.report_run", "ReportRun", run.id, "Ran a private report.")
    return serialize_run(run)


def list_runs(*, account, family_group, definition_id) -> list[dict]:
    definition = _own_definition(account, family_group, definition_id)
    runs = definition.runs.filter(owner=account, family_group=family_group).order_by("-created_at")[:100]
    return [serialize_run(run) for run in runs]


def get_run(*, account, family_group, run_id) -> dict:
    return serialize_run(_own_run(account, family_group, run_id))


def export_csv(*, account, family_group, run_id) -> dict:
    """Formula-safe CSV for one of your runs. Anyone else gets a 404."""
    run = _own_run(account, family_group, run_id)
    _audit(account, family_group, "analytics.report_exported", "ReportRun", run.id, "Exported a private report.")
    title = (run.snapshot or {}).get("title") or "report"
    return {"csv": render_csv(run), "filename": _filename(title)}


def list_kpis(*, account, family_group) -> list[dict]:
    _require_member(account, family_group)
    rows = KpiDefinition.objects.filter(owner=account, family_group=family_group)
    return [serialize_kpi(row) for row in rows]


def create_kpi(*, account, family_group, title="", source_code="", target=None, direction="", unit="") -> KpiDefinition:
    _require_member(account, family_group)
    code = str(source_code or "").strip()
    if code not in REGISTRY:
        raise ValidationPlatformError("Unknown data source.")
    title = _title(title, what="A KPI needs a title.")
    number = _target(target)
    if direction not in {KpiDefinition.Direction.AT_LEAST, KpiDefinition.Direction.AT_MOST}:
        raise ValidationPlatformError("Direction must be at least or at most.")
    unit = str(unit or REGISTRY[code].unit or "").strip()[:32]
    row = KpiDefinition.objects.create(
        family_group=family_group, owner=account, title=title, source_code=code,
        target=number, direction=direction, unit=unit,
    )
    _audit(account, family_group, "analytics.kpi_defined", "KpiDefinition", row.id, "Defined a private KPI.")
    return row


def evaluate_kpi(*, account, family_group, kpi_id, audit=True) -> dict:
    """Compare one source with the target when the figure is complete.

    A failed source is failed, not a miss. If any group was suppressed, the
    total is withheld and the target is not judged: a partial sum is not a
    miss. decides is always false; nothing is written to any other department.
    """
    kpi = _own_kpi(account, family_group, kpi_id)
    result = _compute_source(account, family_group, kpi.source_code, sync_sources())
    payload = {
        "kpi_id": str(kpi.id),
        "title": kpi.title,
        "source_code": kpi.source_code,
        "target": format(kpi.target, "f"),
        "direction": kpi.direction,
        "unit": kpi.unit,
        "decides": False,
        "notice": KPI_NOTICE,
        "definition_version": result["definition_version"],
        "records_considered": result["records_considered"],
        "suppressed_groups": result["suppressed_groups"],
        "error": result["error"],
        "basis": "Only records you are allowed to see",
    }
    if audit:  # a Home widget reading your own KPI on every refresh isn't worth an audit line each time
        _audit(account, family_group, "analytics.kpi_evaluated", "KpiDefinition", kpi.id, "Evaluated a private KPI.")
    if result["status"] == "failed":
        return {**payload, "status": "failed", "value": None, "met": None, "kind": "incomplete"}
    # Skipped (switched off) or any suppressed group: do not compare. The
    # dataset hides its total in that case, and a KPI value is that total.
    if result["status"] != "ok" or result["suppressed_groups"]:
        return {**payload, "status": "unavailable", "value": None, "met": None, "kind": "incomplete"}
    value = _sum_shown(result["rows"])
    if value is None:
        return {**payload, "status": "unavailable", "value": None, "met": None, "kind": "incomplete"}
    met = value >= kpi.target if kpi.direction == KpiDefinition.Direction.AT_LEAST else value <= kpi.target
    return {
        **payload,
        "status": "met" if met else "missed",
        "value": _json_number(value),
        "met": met,
        # An estimate stays labelled as one, with its assumptions (Phase 4).
        "kind": REGISTRY[kpi.source_code].kind if kpi.source_code in REGISTRY else "actual",
        "assumptions": list(REGISTRY[kpi.source_code].assumptions) if kpi.source_code in REGISTRY else [],
    }


def serialize_definition(row: ReportDefinition) -> dict:
    return {
        "id": str(row.id),
        "title": row.title,
        "description": row.description,
        "source_codes": list(row.source_codes or []),
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def serialize_run(run: ReportRun) -> dict:
    return {
        "id": str(run.id),
        "definition_id": str(run.definition_id) if run.definition_id else None,
        "status": run.status,
        "created_at": run.created_at,
        "snapshot": run.snapshot,
        "results": run.results,
        "decides": False,
        "notice": NOTICE,
    }


def serialize_kpi(row: KpiDefinition) -> dict:
    return {
        "id": str(row.id),
        "title": row.title,
        "source_code": row.source_code,
        "target": format(row.target, "f"),
        "direction": row.direction,
        "unit": row.unit,
        "created_at": row.created_at,
    }


def render_csv(run: ReportRun) -> str:
    snapshot = run.snapshot or {}
    versions = snapshot.get("definition_versions") or {}
    version_text = "; ".join(
        f"{code} v{versions[code]}" if versions.get(code) is not None else f"{code} unknown"
        for code in snapshot.get("source_codes") or list(versions)
    )
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow([_cell("title"), _cell(snapshot.get("title") or "")])
    writer.writerow([_cell("generated_at"), _cell(run.created_at.isoformat() if run.created_at else "")])
    writer.writerow([_cell("definition_versions"), _cell(version_text)])
    writer.writerow([_cell("notice"), _cell(NOTICE)])
    writer.writerow([])
    writer.writerow([_cell(name) for name in (
        "source", "status", "label", "value", "records_considered", "suppressed_groups", "error",
    )])
    for result in run.results or []:
        rows = result.get("rows") or []
        if result.get("status") != "ok" or not rows:
            writer.writerow([
                _cell(result.get("source")),
                _cell(result.get("status")),
                "",
                "",
                _cell(result.get("records_considered")),
                _cell(result.get("suppressed_groups")),
                _cell(result.get("error") or ""),
            ])
            continue
        for row in rows:
            writer.writerow([
                _cell(result.get("source")),
                _cell(result.get("status")),
                _cell(row.get("label")),
                _cell(row.get("value")),
                _cell(result.get("records_considered")),
                _cell(result.get("suppressed_groups")),
                "",
            ])
    return buffer.getvalue()


def _compute_source(account, family_group, code: str, sources: dict) -> dict:
    source = sources.get(code)
    definition = REGISTRY.get(code)
    if source is None or definition is None:
        return {
            "source": code, "title": code, "unit": "", "chart": "bars", "status": "failed",
            "rows": [], "error": "UnknownSource", "records_considered": 0, "suppressed_groups": 0,
            "total": None, "definition_version": None,
        }
    base = {
        "source": code,
        "title": source.title,
        "unit": source.unit,
        "chart": source.chart,
        "summable": definition.summable,
        "tone": definition.tone,
        "definition_version": source.version,
        # Phase 4: estimates stay labelled inside saved reports too.
        "kind": definition.kind,
        "assumptions": list(definition.assumptions),
        "records_considered": 0,
        "suppressed_groups": 0,
        "total": None,
        "rows": [],
        "error": None,
    }
    if not is_enabled(source, family_group):
        return {**base, "status": "skipped"}
    try:
        raw_rows, considered = definition.compute(account, family_group)
        rows, total, hidden = suppress(raw_rows, source.min_group_size)
    except PermissionDeniedError:
        # This viewer may not see it (e.g. family-wide totals): nothing is shown, and it isn't a failure.
        return {**base, "status": "not_allowed", "error": None}
    except Exception as exc:  # a failing source must show as failed, not as zero
        return {**base, "status": "failed", "error": type(exc).__name__}
    return {
        **base,
        "status": "ok",
        "rows": rows,
        "records_considered": considered,
        "suppressed_groups": hidden,
        "total": total if definition.summable else None,
    }


def _overall(results: list[dict]) -> str:
    attempted = [result for result in results if result["status"] != "skipped"]
    if not attempted:
        return ReportRun.Status.PARTIAL
    failed = [result for result in attempted if result["status"] == "failed"]
    if len(failed) == len(attempted):
        return ReportRun.Status.FAILED
    if failed:
        return ReportRun.Status.PARTIAL
    return ReportRun.Status.OK


def _sum_shown(rows) -> Decimal | None:
    """Sum of values that are not suppressed. None if a suppressed row is present,
    so the caller does not compare a partial figure with the target."""
    total = Decimal(0)
    for row in rows:
        if row.get("suppressed"):
            return None
        value = row.get("value")
        if value is None or isinstance(value, bool):
            continue
        if not isinstance(value, (int, float, str, Decimal)):
            continue
        total += Decimal(str(value))
    return total


def _json_number(value: Decimal):
    integral = value.to_integral_value()
    if value == integral:
        return int(integral)
    return float(value)


def _own_definition(account, family_group, definition_id) -> ReportDefinition:
    _require_member(account, family_group)
    try:
        return ReportDefinition.objects.get(id=definition_id, owner=account, family_group=family_group)
    except (ReportDefinition.DoesNotExist, ValidationError, ValueError):
        raise NotFound("Not found.") from None


def _own_run(account, family_group, run_id) -> ReportRun:
    _require_member(account, family_group)
    try:
        return ReportRun.objects.get(id=run_id, owner=account, family_group=family_group)
    except (ReportRun.DoesNotExist, ValidationError, ValueError):
        raise NotFound("Not found.") from None


def _own_kpi(account, family_group, kpi_id) -> KpiDefinition:
    _require_member(account, family_group)
    try:
        return KpiDefinition.objects.get(id=kpi_id, owner=account, family_group=family_group)
    except (KpiDefinition.DoesNotExist, ValidationError, ValueError):
        raise NotFound("Not found.") from None


def _template(code):
    if code is None or str(code).strip() == "":
        return None
    chosen = BY_CODE.get(str(code).strip())
    if chosen is None:
        raise ValidationPlatformError("Unknown report template.")
    return chosen


def _clean_codes(source_codes) -> list[str]:
    if not isinstance(source_codes, list) or any(not isinstance(code, str) or not code.strip() for code in source_codes):
        raise ValidationPlatformError("Source codes must be a list of known sources.")
    return list(dict.fromkeys(code.strip() for code in source_codes))


def _known(codes: list[str]) -> None:
    if any(code not in REGISTRY for code in codes):
        raise ValidationPlatformError("Unknown data source.")
    if any(REGISTRY[code].scope for code in codes):
        raise ValidationPlatformError("A book's own reports run inside that book, not in a saved report.")


def _title(title, what="A report needs a title.") -> str:
    text = str(title or "").strip()
    if not text or len(text) > 255:
        raise ValidationPlatformError(what)
    return text


def _target(value) -> Decimal:
    if value is None or value == "":
        raise ValidationPlatformError("A KPI needs a target.")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValidationPlatformError("Target must be a number.") from None
    if not number.is_finite():
        raise ValidationPlatformError("Target must be a number.")
    return number


def _cell(value) -> str:
    """Prefix formula triggers so a spreadsheet does not execute them."""
    if value is None:
        return ""
    text = str(value)
    if text.lstrip(" \t\r\n")[:1] in _FORMULA:
        return "'" + text
    return text


def _filename(title: str) -> str:
    slug = "".join(ch.lower() if ch.isalnum() else "-" for ch in title).strip("-")
    while "--" in slug:
        slug = slug.replace("--", "-")
    return f"{(slug or 'report')[:60]}.csv"


def _public_template(item: dict) -> dict:
    return {
        "code": item["code"],
        "title": item["title"],
        "description": item["description"],
        "source_codes": list(item["source_codes"]),
    }


def _audit(account, family_group, action: str, object_type: str, object_id, summary: str) -> None:
    # Summaries name the action only. Rows, titles and source codes stay off
    # the audit payload so an audit reader does not receive the figure.
    record_audit(
        department="D19", action=action, summary=summary, actor=account, family_group=family_group,
        object_type=object_type, object_id=str(object_id),
    )
