from django.db import models
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import Dashboard, DashboardTemplate, DashboardWidget, WidgetDefinition
from .serializers import (
    DashboardSectionSerializer,
    DashboardSerializer,
    DashboardTemplateSerializer,
    DashboardWidgetSerializer,
    FamilyOverviewSerializer,
    WidgetDefinitionSerializer,
)
from . import services


def _board_payload(board, *, is_owner: bool) -> dict:
    from apps.surfaces.console import actor_label

    data = DashboardSerializer(board).data
    if not is_owner:
        # Viewers see what's on the board, not how the owner set each widget up (review finding).
        for widget in data.get("widgets") or []:
            widget.pop("config", None)
    data["is_owner"] = is_owner
    data["owner"] = actor_label(board.owner)
    return data


class DashboardListCreateView(APIView):
    def get(self, request):
        if request.query_params.get("shared") in ("1", "true"):
            # Boards shared with you (Batch 15, G4).
            return Response([_board_payload(b, is_owner=False) for b in services.shared_with(account=request.user)])
        qs = Dashboard.objects.filter(owner=request.user, is_archived=False)
        return Response([_board_payload(b, is_owner=True) for b in qs])

    def post(self, request):
        title = (request.data.get("title") or "").strip()
        if not title:
            raise ValidationPlatformError("title is required.")
        family = None
        if request.data.get("family_group_id") or request.headers.get("X-Family-Group-Id"):
            family = resolve_family_group(request, required=False)
        dashboard = services.create_dashboard(
            owner=request.user,
            title=title,
            is_default=bool(request.data.get("is_default", False)),
            family_context=family,
        )
        if request.data.get("description"):
            dashboard.description = request.data["description"]
            dashboard.save(update_fields=["description", "updated_at"])
        return Response(
            DashboardSerializer(dashboard).data, status=status.HTTP_201_CREATED
        )


class DashboardDetailView(APIView):
    def _get(self, request, dashboard_id) -> Dashboard:
        return services.board_for(dashboard_id=dashboard_id, account=request.user, edit=True)[0]

    def get(self, request, dashboard_id):
        board, is_owner = services.board_for(dashboard_id=dashboard_id, account=request.user)
        return Response(_board_payload(board, is_owner=is_owner))

    def patch(self, request, dashboard_id):
        dashboard = self._get(request, dashboard_id)
        for field in ("title", "description"):
            if field in request.data:
                setattr(dashboard, field, request.data[field])
        if "layout" in request.data:
            # Whether a board is Home is fixed when it's made: a shared board can't become Home (review finding).
            layout = dict(request.data["layout"] or {}) if isinstance(request.data["layout"], dict) else {}
            layout.pop("home", None)
            if (dashboard.layout or {}).get("home"):
                layout["home"] = True
            dashboard.layout = layout
        if "is_default" in request.data and request.data["is_default"]:
            Dashboard.objects.filter(owner=request.user, is_default=True).update(
                is_default=False
            )
            dashboard.is_default = True
        dashboard.save()
        return Response(DashboardSerializer(dashboard).data)

    def delete(self, request, dashboard_id):
        dashboard = self._get(request, dashboard_id)
        dashboard.is_archived = True
        dashboard.save(update_fields=["is_archived", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class DashboardWidgetCollectionView(APIView):
    def post(self, request, dashboard_id):
        try:
            dashboard = Dashboard.objects.get(
                id=dashboard_id, owner=request.user, is_archived=False
            )
        except Dashboard.DoesNotExist as exc:
            raise PermissionDeniedError("Dashboard not found.") from exc
        code = request.data.get("widget_code")
        if not code:
            raise ValidationPlatformError("widget_code is required.")
        placement = services.add_widget(
            dashboard=dashboard,
            actor=request.user,
            widget_code=code,
            position_x=int(request.data.get("position_x", 0)),
            position_y=int(request.data.get("position_y", 0)),
            width=request.data.get("width"),
            height=request.data.get("height"),
            config=request.data.get("config") or {},
        )
        return Response(
            DashboardWidgetSerializer(placement).data, status=status.HTTP_201_CREATED
        )


class DashboardWidgetDetailView(APIView):
    def patch(self, request, dashboard_id, widget_id):
        try:
            dashboard = Dashboard.objects.get(
                id=dashboard_id, owner=request.user, is_archived=False
            )
        except Dashboard.DoesNotExist as exc:
            raise PermissionDeniedError("Dashboard not found.") from exc
        placement = services.rearrange_widget(
            dashboard=dashboard,
            actor=request.user,
            widget_placement_id=widget_id,
            position_x=int(request.data.get("position_x", 0)),
            position_y=int(request.data.get("position_y", 0)),
            width=int(request.data.get("width", 4)),
            height=int(request.data.get("height", 2)),
        )
        if "config" in request.data:
            placement.config = request.data["config"] or {}
            placement.save(update_fields=["config", "updated_at"])
        if "title_override" in request.data:
            placement.title_override = request.data["title_override"] or ""
            placement.save(update_fields=["title_override", "updated_at"])
        return Response(DashboardWidgetSerializer(placement).data)

    def delete(self, request, dashboard_id, widget_id):
        try:
            dashboard = Dashboard.objects.get(
                id=dashboard_id, owner=request.user, is_archived=False
            )
        except Dashboard.DoesNotExist as exc:
            raise PermissionDeniedError("Dashboard not found.") from exc
        services.remove_widget(
            dashboard=dashboard, actor=request.user, widget_placement_id=widget_id
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class DashboardShareView(APIView):
    """Who a board is shared with (Batch 15, G4). The owner only."""

    def _board(self, request, dashboard_id):
        return services.board_for(dashboard_id=dashboard_id, account=request.user, edit=True)[0]

    def _list(self, board):
        from apps.surfaces.console import actor_label

        return [
            {"username": s.account.username, "name": actor_label(s.account), "shared_at": s.created_at}
            for s in board.shares.select_related("account")
        ]

    def get(self, request, dashboard_id):
        return Response(self._list(self._board(request, dashboard_id)))

    def post(self, request, dashboard_id):
        board = self._board(request, dashboard_id)
        services.share_board(dashboard=board, actor=request.user, username=request.data.get("username") or "")
        return Response(self._list(board), status=status.HTTP_201_CREATED)

    def delete(self, request, dashboard_id):
        board = self._board(request, dashboard_id)
        services.unshare_board(dashboard=board, actor=request.user, username=request.query_params.get("username") or "")
        return Response(self._list(board))


class WidgetCatalogView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        widgets = services.permitted_widget_catalog(
            account=request.user, family_group=family
        )
        department = request.query_params.get("department")
        if department:
            widgets = [w for w in widgets if w.department == department]
        return Response(WidgetDefinitionSerializer(widgets, many=True).data)


class DashboardTemplateListView(APIView):
    def get(self, request):
        family = resolve_family_group(request, required=False)
        qs = DashboardTemplate.objects.filter(is_archived=False)
        if family is not None:
            qs = qs.filter(
                models.Q(family_group__isnull=True) | models.Q(family_group=family)
            )
        else:
            qs = qs.filter(family_group__isnull=True)
        return Response(DashboardTemplateSerializer(qs, many=True).data)

    def post(self, request):
        """Apply a template to create a new private personal dashboard."""
        code = (request.data.get("template_code") or "").strip()
        if not code:
            raise ValidationPlatformError("template_code is required.")
        family = None
        if request.data.get("family_group_id") or request.headers.get("X-Family-Group-Id"):
            family = resolve_family_group(request, required=False)
        dashboard = services.apply_template(
            owner=request.user,
            template_code=code,
            family_context=family,
            title=(request.data.get("title") or "").strip() or None,
            is_default=bool(request.data.get("is_default", False)),
        )
        return Response(
            DashboardSerializer(dashboard).data, status=status.HTTP_201_CREATED
        )


class DashboardSectionCollectionView(APIView):
    def post(self, request, dashboard_id):
        try:
            dashboard = Dashboard.objects.get(
                id=dashboard_id, owner=request.user, is_archived=False
            )
        except Dashboard.DoesNotExist as exc:
            raise PermissionDeniedError("Dashboard not found.") from exc
        section = services.add_section(
            dashboard=dashboard,
            actor=request.user,
            title=request.data.get("title") or "",
            position=request.data.get("position"),
        )
        return Response(
            DashboardSectionSerializer(section).data, status=status.HTTP_201_CREATED
        )


class FamilyOverviewView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        snapshot = services.build_family_overview(
            account=request.user, family_group=family
        )
        return Response(FamilyOverviewSerializer(snapshot).data)


class WidgetDataView(APIView):
    def get(self, request, dashboard_id, widget_id):
        from .widget_data import resolve_widget_data

        dashboard, is_owner = services.board_for(dashboard_id=dashboard_id, account=request.user)
        try:
            placement = dashboard.widgets.select_related("widget").get(id=widget_id)
        except DashboardWidget.DoesNotExist as exc:
            raise PermissionDeniedError("Widget placement not found.") from exc
        if is_owner:
            family = resolve_family_group(request)
            if dashboard.family_context_id and dashboard.family_context_id != family.id:
                raise PermissionDeniedError("Switch to this board's family to see its figures.")
        else:
            # Someone it's shared with sees it in the board's own family, whichever family is active on their
            # phone; board_for already checked they're an active member there (review finding).
            family = dashboard.family_context
        # Figures are always worked out for the person looking, from their own access (Batch 15, G4). Someone a
        # board is shared with sees "Not available to you" where they lack access; the owner's board is untouched.
        not_available = {
            "label": placement.title_override or placement.widget.title,
            "value": None,
            "status": "not_available",
            "note": "Not available to you.",
        }
        if not services.widget_data_allowed(
            account=request.user, family_group=family, widget=placement.widget
        ):
            if is_owner:
                raise PermissionDeniedError("Not authorised for this widget data.")
            payload = not_available
        else:
            try:
                payload = resolve_widget_data(
                    account=request.user,
                    family_group=family,
                    data_source=placement.widget.data_source,
                    config=placement.config,
                )
            except PermissionDeniedError:
                if is_owner:
                    raise
                payload = not_available
            if not is_owner and payload.get("status") == "not_allowed":
                payload = not_available
        return Response(
            {
                "dashboard_id": str(dashboard.id),
                "widget_id": str(placement.id),
                "widget_code": placement.widget.code,
                "data": payload,
            }
        )


class FamilyOverviewExportView(APIView):
    """X.3: your dashboard's figures, as CSV or PDF. The same counts you see, worked out the same way."""

    def get(self, request):
        from apps.platform.common.exports import make_file

        family = resolve_family_group(request)
        snapshot = services.build_family_overview(account=request.user, family_group=family)
        rows = []
        for code, summary in sorted((snapshot.department_summaries or {}).items()):
            for key, value in summary.items():
                if key not in ("label", "source"):
                    rows.append([summary.get("label") or code, key.replace("_", " ").capitalize(), value])
        return Response(make_file(title="My dashboard", fmt=request.query_params.get("file") or "csv",
                                  note="Counts of records you are allowed to see.",
                                  sections=[("Figures", ["Area", "Figure", "Value"], rows)]))


class HomeWidgetsView(APIView):
    """Batch 14: your saved reports and KPIs on Home."""

    def get(self, request):
        from . import home

        return Response(home.home_widgets(account=request.user, family_group=resolve_family_group(request)))

    def post(self, request):
        from . import home

        row = home.add_home_widget(account=request.user, family_group=resolve_family_group(request),
                                   kind=str(request.data.get("kind") or ""), item_id=request.data.get("id"))
        return Response(row, status=status.HTTP_201_CREATED)

    def delete(self, request):
        """Off Home by what it shows: ?kind=report&id=..."""
        from . import home

        home.remove_home_widget(account=request.user, family_group=resolve_family_group(request),
                                kind=request.query_params.get("kind"), item_id=request.query_params.get("id"))
        return Response(status=status.HTTP_204_NO_CONTENT)


class HomeWidgetDetailView(APIView):
    def delete(self, request, placement_id):
        from . import home

        home.remove_home_widget(account=request.user, family_group=resolve_family_group(request), placement_id=placement_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class HomeSuggestionsView(APIView):
    """Batch 14: plain-rule suggestions, each with why it's shown."""

    def get(self, request):
        from . import home

        return Response(home.suggestions(account=request.user, family_group=resolve_family_group(request)))


class HomeSuggestionDismissView(APIView):
    def post(self, request):
        from . import home

        home.dismiss(account=request.user, family_group=resolve_family_group(request), key=request.data.get("key"))
        return Response(status=status.HTTP_204_NO_CONTENT)
