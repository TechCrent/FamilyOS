from django.core.cache import cache
from rest_framework import status
from rest_framework.permissions import AllowAny, BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.exceptions import ValidationPlatformError

from . import checks, overview, services
from .deployment import deployment_info
from .models import HealthSnapshot, InfrastructureComponent


class IsTechnicalOperator(BasePermission):
    message = "Technical operators only."

    def has_permission(self, request, view):
        # ADR 0003: Operations is part of the console, so console sessions only.
        session = getattr(request, "auth_session", None)
        return services.is_technical_operator(request.user) and session is not None and session.surface == "console"


def _component(c: InfrastructureComponent) -> dict:
    return {
        "id": str(c.id),
        "key": c.key,
        "name": c.name,
        "kind": c.kind,
        "environment": c.environment,
        "discovered": c.discovered,
        "version": c.version,
        "location": c.location,
        "responsible": c.responsible,
        "notes": c.notes,
        "is_active": c.is_active,
        "last_status": c.last_status,
        "last_checked_at": c.last_checked_at,
    }


class ReadinessView(APIView):
    """Public: ready / not ready only, for Docker and load balancers."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        ready, body = services.readiness()
        if ready:
            services.record_web_server()
        return Response(body, status=status.HTTP_200_OK if ready else status.HTTP_503_SERVICE_UNAVAILABLE)


class OpsStatusView(APIView):
    permission_classes = [IsTechnicalOperator]

    def get(self, request):
        results = checks.run_all()
        services.audit(request.user, "status.viewed", "Technical status viewed")
        return Response(
            {
                "environment": checks.environment_name(),
                "deployment": deployment_info(),
                "overall": checks.overall(results),
                "components": [r.as_dict() for r in results],
            }
        )


class OverviewView(APIView):
    """The Overview tab in one reply. It refreshes every 30 s, so a view is audited at most once an hour."""

    permission_classes = [IsTechnicalOperator]
    AUDIT_EVERY_SECONDS = 60 * 60

    def get(self, request):
        if cache.add(f"ops:overview-audited:{request.user.pk}", True, self.AUDIT_EVERY_SECONDS):
            services.audit(request.user, "overview.viewed", "Operations overview viewed")
        return Response(overview.build())


class RunChecksView(APIView):
    permission_classes = [IsTechnicalOperator]

    def post(self, request):
        service = request.data.get("service") if isinstance(request.data, dict) else None
        if service is not None and (not isinstance(service, str) or service not in overview.PARTS):
            raise ValidationPlatformError("Unknown service.")
        results = services.run_and_record(overview.PARTS[service] if service else None)
        what = f"{service} checked" if service else "Health checks run and recorded"
        services.audit(request.user, "checks.run", what)
        return Response({"overall": checks.overall(results), "components": [r.as_dict() for r in results]})


class HealthHistoryView(APIView):
    permission_classes = [IsTechnicalOperator]

    def get(self, request):
        qs = HealthSnapshot.objects.all()
        if request.query_params.get("component"):
            qs = qs.filter(component_key=request.query_params["component"])
        return Response(
            [
                {"component": s.component_key, "status": s.status, "latency_ms": s.latency_ms, "detail": s.detail, "at": s.created_at}
                for s in qs[:500]
            ]
        )


class InventoryView(APIView):
    permission_classes = [IsTechnicalOperator]

    def get(self, request):
        return Response([_component(c) for c in InfrastructureComponent.objects.all()])

    def post(self, request):
        component = services.add_component(account=request.user, data=dict(request.data))
        return Response(_component(component), status=status.HTTP_201_CREATED)


class InventoryDetailView(APIView):
    permission_classes = [IsTechnicalOperator]

    def patch(self, request, component_id):
        component = InfrastructureComponent.objects.filter(id=component_id).first()
        if component is None:
            return Response({"error": {"code": "not_found", "message": "Component not found."}}, status=404)
        component = services.update_component(account=request.user, component=component, data=dict(request.data))
        return Response(_component(component))
