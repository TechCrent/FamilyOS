"""Make every D19 dataset available to D01 dashboards as a widget data source.
Each widget computes the dataset for the person viewing it, so a shared or
copied dashboard never shows anyone else's permitted data (§4.2)."""

from apps.departments.dashboards.widget_data import ADAPTERS

from .sources import REGISTRY


def _adapter(code):
    def adapter(*, account, family_group, config):
        from .services import run

        result = run(account=account, family_group=family_group, code=code)
        return {
            "label": result["title"],
            "value": result["total"],
            "rows": result["rows"],
            "chart": result["chart"],
            "summable": result.get("summable", True),
            "tone": result.get("tone", ""),
            "unit": result["unit"],
            "status": result["status"],
            "provenance": result["provenance"],
            "source": code,
        }

    return adapter


for _code, _source in REGISTRY.items():
    if not _source.scope:  # a book's own reports need the book, so they aren't dashboard widgets
        ADAPTERS.setdefault(_code, _adapter(_code))


# Batch 14: a saved report or a KPI as a widget. D01 only shows what D19 already worked out: a report
# shows its latest run (run it again from the report itself), a KPI is evaluated by D19. Both are the
# viewer's own; anyone else's id shows as "not_allowed", never the figures.

REPORT_WIDGET = "d19.report"
KPI_WIDGET = "d19.kpi"


def _unavailable(source, label):
    return {"label": label, "value": None, "status": "not_allowed", "source": source}


def saved_report(*, account, family_group, config):
    from rest_framework.exceptions import NotFound

    from .models import ReportRun
    from .reports import _own_definition

    try:
        definition = _own_definition(account, family_group, (config or {}).get("report_id"))
    except NotFound:
        return _unavailable(REPORT_WIDGET, "Report")
    run = ReportRun.objects.filter(definition=definition, owner=account, family_group=family_group).order_by("-created_at").first()
    figures = [{
        "title": r.get("title"), "status": r.get("status"), "total": r.get("total"), "unit": r.get("unit") or "",
        "kind": r.get("kind") or "actual",
    } for r in ((run.results if run else None) or [])][:4]
    return {
        "label": definition.title, "value": None, "status": run.status if run else "not_run",
        "ran_at": run.created_at.isoformat() if run else None, "figures": figures,
        "open": {"kind": "report", "id": str(definition.id)}, "source": REPORT_WIDGET,
    }


def kpi(*, account, family_group, config):
    from rest_framework.exceptions import NotFound

    from .reports import evaluate_kpi

    try:
        result = evaluate_kpi(account=account, family_group=family_group, kpi_id=(config or {}).get("kpi_id"), audit=False)
    except NotFound:
        return _unavailable(KPI_WIDGET, "KPI")
    return {
        "label": result["title"], "value": result["value"], "status": result["status"], "target": result["target"],
        "direction": result["direction"], "unit": result["unit"], "kind": result["kind"], "notice": result["notice"],
        "open": {"kind": "kpi", "id": result["kpi_id"]}, "source": KPI_WIDGET,
    }


ADAPTERS[REPORT_WIDGET] = saved_report
ADAPTERS[KPI_WIDGET] = kpi