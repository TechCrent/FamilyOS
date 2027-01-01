"""Successors and handovers over HTTP (successors.py, handover.py). The services decide; these read the request and shape the answer."""

from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import ValidationPlatformError

from . import handover, successors


def _data(request) -> dict:
    return request.data.dict() if hasattr(request.data, "dict") else dict(request.data)


def _yes(value) -> bool:
    if isinstance(value, bool):
        return value
    if str(value).lower() in ("true", "1", "yes"):
        return True
    if str(value).lower() in ("false", "0", "no"):
        return False
    raise ValidationPlatformError("Say yes or no.")


class SuccessorsView(APIView):
    """GET ?target_type=&target_id=: who is named. PUT {target_type?, target_id?, person_ids}: name them."""

    def get(self, request):
        family = resolve_family_group(request)
        p = request.query_params
        return Response(successors.view(account=request.user, family_group=family, target_type=p.get("target_type", ""), target_id=p.get("target_id")))

    def put(self, request):
        family = resolve_family_group(request)
        d = request.data
        ids = d.get("person_ids", [])
        if not isinstance(ids, list):
            raise ValidationPlatformError("Send the people as a list.")
        return Response(successors.set_line(account=request.user, family_group=family, person_ids=ids, target_type=str(d.get("target_type") or ""),
                                            target_id=d.get("target_id") or None))


class SuccessorAnswerView(APIView):
    def post(self, request, row_id):
        resolve_family_group(request)
        return Response(successors.answer(account=request.user, row_id=row_id, yes=_yes(request.data.get("yes"))))


class SuccessorsAskedView(APIView):
    def get(self, request):
        return Response(successors.asked_of(account=request.user, family_group=resolve_family_group(request)))


class HandoversView(APIView):
    def get(self, request):
        return Response(handover.for_account(account=request.user, family_group=resolve_family_group(request)))


class HandoverActionView(APIView):
    """POST accept | decline | choose {person_id}."""

    def post(self, request, handover_id, action):
        family = resolve_family_group(request)
        if action == "accept":
            h = handover.accept(account=request.user, handover_id=handover_id)
        elif action == "decline":
            h = handover.decline(account=request.user, handover_id=handover_id)
        elif action == "choose":
            h = handover.choose(account=request.user, handover_id=handover_id, person_id=request.data.get("person_id"))
        else:
            raise ValidationPlatformError("Unknown action.")
        h.refresh_from_db()
        return Response(handover.serialize(h, request.user))
