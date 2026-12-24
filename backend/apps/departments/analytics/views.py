from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group

from . import reports as report_services
from . import services
from .models import DatasetRun


class SourceListView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        from apps.platform.authz.services import has_permission

        return Response({
            "can_administer": has_permission(account=request.user, family_group=family, permission_code=services.PERM_ADMIN),
            "sources": services.catalogue(account=request.user, family_group=family),
        })


class SourceSettingView(APIView):
    def patch(self, request, code):
        family = resolve_family_group(request)
        setting = services.set_enabled(account=request.user, family_group=family, code=code, enabled=bool(request.data.get("enabled")))
        return Response({"code": code, "enabled": setting.enabled})


class DatasetView(APIView):
    def get(self, request, code):
        family = resolve_family_group(request)
        return Response(services.run(account=request.user, family_group=family, code=code,
                                     book=request.query_params.get("book") or None))


class RunHistoryView(APIView):
    """Your own runs only: provenance and freshness of what you've looked at."""

    def get(self, request):
        family = resolve_family_group(request)
        runs = DatasetRun.objects.filter(account=request.user, family_group=family).select_related("source")[:100]
        return Response([
            {"source": r.source.code, "status": r.status, "definition_version": r.definition_version,
             "records_considered": r.records_considered, "suppressed_groups": r.suppressed_groups,
             "duration_ms": r.duration_ms, "at": r.created_at}
            for r in runs
        ])


def _body(request) -> dict:
    return request.data if isinstance(request.data, dict) else {}


class TemplateListView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        return Response(report_services.list_templates(account=request.user, family_group=family))


class ReportListView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        from .planning import subscribed_ids

        monthly = subscribed_ids(request.user, family)
        return Response([{**row, "monthly": row["id"] in monthly}
                         for row in report_services.list_definitions(account=request.user, family_group=family)])

    def post(self, request):
        family = resolve_family_group(request)
        body = _body(request)
        row = report_services.create_definition(
            account=request.user, family_group=family,
            title=body.get("title") or "",
            description=body.get("description") or "",
            source_codes=body.get("source_codes") if "source_codes" in body else None,
            template=body.get("template") or None,
        )
        return Response(report_services.serialize_definition(row), status=status.HTTP_201_CREATED)


class ReportDetailView(APIView):
    def get(self, request, report_id):
        family = resolve_family_group(request)
        return Response(report_services.get_definition(account=request.user, family_group=family, definition_id=report_id))

    def patch(self, request, report_id):
        family = resolve_family_group(request)
        body = _body(request)
        row = report_services.update_definition(
            account=request.user, family_group=family, definition_id=report_id,
            title=body.get("title") if "title" in body else None,
            description=body.get("description") if "description" in body else None,
            source_codes=body.get("source_codes") if "source_codes" in body else None,
        )
        return Response(report_services.serialize_definition(row))

    def delete(self, request, report_id):
        family = resolve_family_group(request)
        report_services.delete_definition(account=request.user, family_group=family, definition_id=report_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ReportRunView(APIView):
    def post(self, request, report_id):
        family = resolve_family_group(request)
        return Response(report_services.run_report(account=request.user, family_group=family, definition_id=report_id))


class ReportRunListView(APIView):
    def get(self, request, report_id):
        family = resolve_family_group(request)
        return Response(report_services.list_runs(account=request.user, family_group=family, definition_id=report_id))


class SavedRunView(APIView):
    def get(self, request, run_id):
        family = resolve_family_group(request)
        return Response(report_services.get_run(account=request.user, family_group=family, run_id=run_id))


class SavedRunExportView(APIView):
    def get(self, request, run_id):
        family = resolve_family_group(request)
        return Response(report_services.export_csv(account=request.user, family_group=family, run_id=run_id))


class KpiListView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        return Response(report_services.list_kpis(account=request.user, family_group=family))

    def post(self, request):
        family = resolve_family_group(request)
        body = _body(request)
        row = report_services.create_kpi(
            account=request.user, family_group=family,
            title=body.get("title") or "",
            source_code=body.get("source_code") or "",
            target=body.get("target"),
            direction=body.get("direction") or "",
            unit=body.get("unit") or "",
        )
        return Response(report_services.serialize_kpi(row), status=status.HTTP_201_CREATED)


class KpiEvaluateView(APIView):
    def post(self, request, kpi_id):
        family = resolve_family_group(request)
        return Response(report_services.evaluate_kpi(account=request.user, family_group=family, kpi_id=kpi_id))

class ScenarioListView(APIView):
    """Phase 4 what-if plans: finance only, private to you."""

    def get(self, request):
        from . import planning

        return Response(planning.list_scenarios(account=request.user, family_group=resolve_family_group(request),
                                                book_id=request.query_params.get("book") or None))

    def post(self, request):
        from . import planning

        body = _body(request)
        return Response(planning.save_scenario(account=request.user, family_group=resolve_family_group(request),
                                               book_id=body.get("book_id"), data=body), status=status.HTTP_201_CREATED)


class ScenarioDetailView(APIView):
    def get(self, request, scenario_id):
        from . import planning

        return Response(planning.project(account=request.user, family_group=resolve_family_group(request),
                                         scenario_id=scenario_id))

    def put(self, request, scenario_id):
        from . import planning

        family = resolve_family_group(request)
        body = _body(request)
        current = planning._own_scenario(request.user, family, scenario_id)
        return Response(planning.save_scenario(account=request.user, family_group=family, book_id=current.book_id,
                                               data=body, scenario_id=scenario_id))

    def delete(self, request, scenario_id):
        from . import planning

        planning.delete_scenario(account=request.user, family_group=resolve_family_group(request), scenario_id=scenario_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class DataQualityView(APIView):
    def get(self, request):
        from . import planning

        return Response(planning.data_quality(account=request.user, family_group=resolve_family_group(request)))


class ReportMonthlyView(APIView):
    """Phase 5: include this report in your monthly summary on the 1st."""

    def put(self, request, report_id):
        from . import planning

        return Response(planning.subscribe(account=request.user, family_group=resolve_family_group(request),
                                           definition_id=report_id, on=bool(_body(request).get("monthly"))))


class ReportShareView(APIView):
    def post(self, request, report_id):
        from . import planning

        return Response(planning.share(account=request.user, family_group=resolve_family_group(request),
                                       definition_id=report_id, username=_body(request).get("username") or ""),
                        status=status.HTTP_201_CREATED)
