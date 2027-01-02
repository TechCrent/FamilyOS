"""The parts of a property, one level at a time."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.exceptions import ValidationPlatformError

from . import parts
from . import services as svc
from .views import _get


def _level(request, prop, under=None, code=status.HTTP_200_OK):
    return Response(parts.level(request.user, prop, svc.actions_for(request.user, prop), under), status=code)


class PartsView(APIView):
    """GET ?under=<part id>: one level. POST: add one ({name, component_type, parent_id?}) or many ({count, first?, ...})."""

    def get(self, request, property_id):
        prop, acts = _get(request, property_id, look=True)
        return Response(parts.level(request.user, prop, acts, request.query_params.get("under") or None))

    def post(self, request, property_id):
        prop, _ = _get(request, property_id)
        d = request.data
        given = {"account": request.user, "prop": prop, "component_type": d.get("component_type") or "", "parent_id": d.get("parent_id") or None}
        if d.get("count") not in (None, ""):
            parts.add_many(**given, count=d["count"], first=d.get("first") if d.get("first") not in (None, "") else 1, name=d.get("name") or "")
        else:
            parts.add(**given, name=d.get("name"), reference=d.get("reference") or "", description=d.get("description") or "")
        return _level(request, prop, given["parent_id"], status.HTTP_201_CREATED)


class PartView(APIView):
    """PATCH {name?, reference?, description?}; POST move/ {parent_id}; POST close/ {reason?}."""

    def patch(self, request, property_id, part_id):
        prop, _ = _get(request, property_id)
        part = parts.find(prop, part_id)
        parts.edit(account=request.user, prop=prop, component=part, changes=dict(request.data))
        return _level(request, prop, str(part.id))

    def post(self, request, property_id, part_id, action=""):
        prop, _ = _get(request, property_id)
        part = parts.find(prop, part_id)
        if action == "move":
            parts.move(account=request.user, prop=prop, component=part, parent_id=request.data.get("parent_id") or None)
            return _level(request, prop, str(part.id))
        if action == "close":
            parts.close(account=request.user, prop=prop, component=part, reason=request.data.get("reason") or "")
            return _level(request, prop, str(part.parent_id) if part.parent_id else None)
        raise ValidationPlatformError("Unknown action.")
