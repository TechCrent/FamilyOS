"""Disputes over one approver's decision (rules: disputes.py)."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import disputes, services
from .models import DecisionDispute, ExpenseClaim, PaymentRequest

HIDDEN = "Not found, or you don't have access to it."


def _find(model, family, pk):
    from django.core.exceptions import ValidationError

    try:
        return model.objects.select_related("entity").filter(id=pk, entity__family_group=family).first()
    except (ValueError, ValidationError):
        return None


class DisputeListView(APIView):
    """GET: the console's list, or the ones you raised. POST source_type, source_id, reason: dispute a decision."""

    def get(self, request):
        return Response(disputes.rows_for(request.user, resolve_family_group(request)))

    def post(self, request):
        family = resolve_family_group(request)
        model = {"payment": PaymentRequest, "claim": ExpenseClaim}.get(str(request.data.get("source_type") or ""))
        if model is None:
            raise ValidationPlatformError("Unknown kind of decision.")
        obj = _find(model, family, request.data.get("source_id"))
        if obj is None or not services.access_of(request.user, obj.entity).summary:
            raise PermissionDeniedError(HIDDEN)
        disputes.raise_dispute(actor=request.user, obj=obj, reason=str(request.data.get("reason") or ""))
        return Response(disputes.shown(_find(model, family, obj.id), request.user), status=status.HTTP_201_CREATED)


class DisputeActionView(APIView):
    """POST action=withdraw, or the console's keep | change | vote, with a reason (and the account that pays, for a claim)."""

    def post(self, request, dispute_id):
        family = resolve_family_group(request)
        dispute = _find(DecisionDispute, family, dispute_id)
        if dispute is None or not disputes.may_act_on(request.user, dispute):
            raise PermissionDeniedError(HIDDEN)
        action = str(request.data.get("action") or "")
        if action == "withdraw":
            disputes.withdraw(actor=request.user, dispute=dispute)
        else:
            disputes.answer(actor=request.user, dispute=dispute, decision=action, reason=str(request.data.get("reason") or ""))
        return Response({"ok": True})
