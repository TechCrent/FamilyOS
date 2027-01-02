"""Furniture and equipment, room templates and room checks."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.exceptions import ValidationPlatformError

from . import items, items_rooms
from .views import _get


def _scope(request, property_id, look):
    prop, acts = _get(request, property_id, look=look)
    return items.Scope(request.user, prop, acts if look else None)


def _data(request) -> dict:
    return dict(request.data) if hasattr(request.data, "items") else {}


def _one(scope, item, code=status.HTTP_200_OK):
    return Response(items.item_dict(items.Scope(scope.account, scope.prop), item), status=code)


class ItemsView(APIView):
    """GET ?component=<id>|none &inside=1 &q= &owner= &condition= &gone=1 &page=: {items, total, page, page_size, categories, conditions, can}.
    POST {name, category, quantity, component_id?, condition?, code?, owner_kind?, owner_*_id?, owner_name?, bought_on?, value?, warranty_until?, notes?}."""

    def get(self, request, property_id):
        scope = _scope(request, property_id, True)
        body, total = items.listing(scope, request.query_params)
        response = Response(body)
        response["X-Total-Count"] = str(total)
        return response

    def post(self, request, property_id):
        prop, _ = _get(request, property_id)
        item = items.add(account=request.user, prop=prop, d=_data(request))
        return _one(items.Scope(request.user, prop), item, status.HTTP_201_CREATED)


class ItemView(APIView):
    """GET; PATCH {name?, category?, quantity?, condition?, code?, owner..., bought_on?, value?, warranty_until?, notes?};
    POST move/ {component_id|null, quantity?}; POST gone/ {reason, quantity?}."""

    def get(self, request, property_id, item_id):
        scope = _scope(request, property_id, True)
        return Response(items.one(scope, item_id))

    def patch(self, request, property_id, item_id):
        prop, _ = _get(request, property_id)
        item = items.change(account=request.user, prop=prop, item_id=item_id, d=_data(request))
        return _one(items.Scope(request.user, prop), item)

    def post(self, request, property_id, item_id, action=""):
        prop, _ = _get(request, property_id)
        d = _data(request)
        if action == "move":
            return Response(items.move(account=request.user, prop=prop, item_id=item_id, component_id=d.get("component_id") or None, quantity=d.get("quantity")))
        if action == "gone":
            return Response(items.gone(account=request.user, prop=prop, item_id=item_id, reason=d.get("reason"), quantity=d.get("quantity")))
        raise ValidationPlatformError("Unknown action.")


class AppliancesView(APIView):
    def get(self, request, property_id):
        return Response(items.appliances(_scope(request, property_id, True)))


class BringView(APIView):
    """POST {appliance_id, component_id?}."""

    def post(self, request, property_id):
        prop, _ = _get(request, property_id)
        d = _data(request)
        item = items.bring(account=request.user, prop=prop, appliance_id=d.get("appliance_id"), component_id=d.get("component_id") or None)
        return _one(items.Scope(request.user, prop), item, status.HTTP_201_CREATED)


class TemplatesView(APIView):
    """GET: {templates: [{id, name, rows: [{name, category, quantity}]}], can}. POST {name, rows}."""

    def get(self, request, property_id):
        return Response(items_rooms.templates(_scope(request, property_id, True)))

    def post(self, request, property_id):
        prop, _ = _get(request, property_id)
        t = items_rooms.add_template(account=request.user, prop=prop, d=_data(request))
        return Response(items_rooms.template_dict(t), status=status.HTTP_201_CREATED)


class TemplateView(APIView):
    """PATCH {name?, rows?}; DELETE."""

    def patch(self, request, property_id, template_id):
        prop, _ = _get(request, property_id)
        return Response(items_rooms.template_dict(items_rooms.change_template(account=request.user, prop=prop, template_id=template_id, d=_data(request))))

    def delete(self, request, property_id, template_id):
        prop, _ = _get(request, property_id)
        items_rooms.delete_template(account=request.user, prop=prop, template_id=template_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class TemplateUseView(APIView):
    """POST {component_ids: [...]}: {template, rooms, added: [{component_id, component, rows}], items_added}."""

    def post(self, request, property_id, template_id):
        prop, _ = _get(request, property_id)
        return Response(items_rooms.use_template(account=request.user, prop=prop, template_id=template_id, component_ids=_data(request).get("component_ids")))


class ChecksView(APIView):
    """GET ?component= &page=: one page of {id, component, checked_on, problems, rows, note, checked_by}. POST {component_id, rows: [{item_id, found, condition}], note?}."""

    def get(self, request, property_id):
        scope = _scope(request, property_id, True)
        rows, total, page = items_rooms.checks(scope, request.query_params)
        response = Response({"results": rows, "count": total, "page": page, "pages": max(1, -(-total // items.PAGE)), "page_size": items.PAGE})
        response["X-Total-Count"] = str(total)
        return response

    def post(self, request, property_id):
        prop, _ = _get(request, property_id)
        d = _data(request)
        c = items_rooms.record_check(account=request.user, prop=prop, component_id=d.get("component_id"), rows=d.get("rows"), note=d.get("note") or "")
        return Response(items_rooms.check_dict(c), status=status.HTTP_201_CREATED)


class CheckStartView(APIView):
    """GET ?component=<id>: the list to check."""

    def get(self, request, property_id):
        return Response(items_rooms.start(_scope(request, property_id, True), request.query_params.get("component")))
