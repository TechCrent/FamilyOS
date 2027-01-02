from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError

from . import asking, info, lifecycle
from . import requests as pr_
from .models import PlaceRequest


def _text(value) -> str:
    """What was typed; anything that isn't text reads as nothing, so it is refused in plain words."""
    return value if isinstance(value, str) else ""


def _mine(request, request_id) -> PlaceRequest:
    """A request this person may see, or the same refusal as for one that doesn't exist."""
    family = resolve_family_group(request)
    pr = PlaceRequest.objects.filter(id=request_id, family_group=family).select_related("approval", "requester__person", "family_group").first()
    if pr is None or not pr_.may_see(pr, request.user):
        raise PermissionDeniedError(asking.NOT_FOUND)
    return pr


class InfoView(APIView):
    def get(self, request):
        resolve_family_group(request)
        return Response(info.info_list())


class OptionsView(APIView):
    def get(self, request):
        p = request.query_params
        return Response(asking.options(actor=request.user, family_group=resolve_family_group(request), kind=p.get("kind") or "",
                                       target_type=p.get("target_type") or "", target_id=p.get("target_id") or ""))


class RequestsView(APIView):
    def post(self, request):
        d = request.data
        pr = asking.ask(actor=request.user, family_group=resolve_family_group(request), kind=_text(d.get("kind")),
                        target_type=_text(d.get("target_type")), target_id=_text(d.get("target_id")), reason=_text(d.get("reason")),
                        approver_id=d.get("approver_id") or None)
        return Response(pr_.brief(pr, request.user), status=status.HTTP_201_CREATED)


class WithdrawView(APIView):
    def post(self, request, request_id):
        pr = pr_.withdraw(request=_mine(request, request_id), actor=request.user)
        return Response(pr_.brief(pr, request.user))


class ResubmitView(APIView):
    def post(self, request, request_id):
        pr = pr_.resubmit(request=_mine(request, request_id), actor=request.user, note=_text(request.data.get("note")))
        return Response(pr_.brief(pr, request.user))


class DeletedView(APIView):
    def get(self, request):
        return Response(lifecycle.deleted_rows(request.user, resolve_family_group(request)))


class RestoreView(APIView):
    def post(self, request, request_id):
        pr = lifecycle.restore(actor=request.user, family_group=resolve_family_group(request), request_id=request_id)
        return Response({"id": str(pr.id), "status": pr.status, "target_type": pr.target_type, "target_id": str(pr.target_id)})
