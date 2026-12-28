"""Deleting and correcting books with approval (changes.py). The services decide who may do what; these views read
the request and shape the answer."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import ValidationPlatformError

from . import changes


def _data(request) -> dict:
    return request.data.dict() if hasattr(request.data, "dict") else dict(request.data)


class ChangeListView(APIView):
    """GET ?scope=open|deleted&book=<id>: requests you asked or must answer, or what can still be restored.
    POST: ask to delete or correct."""

    def get(self, request):
        family = resolve_family_group(request)
        scope = request.query_params.get("scope", "open")
        if scope not in ("open", "deleted"):
            raise ValidationPlatformError("Unknown list.")
        rows = changes.mine(request.user, family, scope=scope, entity=request.query_params.get("book") or None)
        return Response([changes.change_dict(c, request.user) for c in rows])

    def post(self, request):
        family = resolve_family_group(request)
        d = _data(request)
        change = changes.ask(actor=request.user, family_group=family, kind=str(d.get("kind") or ""), target_type=str(d.get("target_type") or ""),
                             target_id=d.get("target_id"), reason=d.get("reason") or "", approver_id=d.get("approver_id") or None,
                             changes=request.data.get("changes") if isinstance(request.data.get("changes"), dict) else None)
        return Response(changes.change_dict(change, request.user), status=status.HTTP_201_CREATED)


class ChangeEditView(APIView):
    """POST target_type, target_id and the plain fields: edits that move no money (no approval)."""

    def post(self, request):
        from . import changes_edit

        family = resolve_family_group(request)
        d = _data(request)
        obj = changes_edit.edit(actor=request.user, family_group=family, target_type=str(d.pop("target_type", "")), target_id=d.pop("target_id", None), values=d)
        return Response({"ok": True, "name": getattr(obj, "name", "")})


class ChangePreviewView(APIView):
    """GET ?kind=&target_type=&target_id=: what would go, what must be settled first, who can be asked."""

    def get(self, request):
        family = resolve_family_group(request)
        p = request.query_params
        return Response(changes.preview(request.user, family, p.get("kind", ""), p.get("target_type", ""), p.get("target_id")))


class ChangeView(APIView):
    def get(self, request, change_id):
        family = resolve_family_group(request)
        return Response(changes.change_dict(changes.find_change(request.user, family, change_id), request.user))


class ChangeActionView(APIView):
    """POST withdraw | restore | approve | reject."""

    def post(self, request, change_id, action):
        family = resolve_family_group(request)
        d = _data(request)
        if action == "withdraw":
            c = changes.withdraw(actor=request.user, family_group=family, change_id=change_id)
        elif action == "restore":
            c = changes.restore(actor=request.user, family_group=family, change_id=change_id)
        elif action in ("approve", "reject"):
            c = changes.decide(actor=request.user, family_group=family, change_id=change_id, decision=action, reason=d.get("reason") or "")
        else:
            raise ValidationPlatformError("Unknown action.")
        return Response(changes.change_dict(c, request.user))
