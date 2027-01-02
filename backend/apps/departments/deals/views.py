"""The deals API (/api/v1/deals/). Every answer is for the account asking: see presenters.py."""

from __future__ import annotations

from django.db import transaction
from django.db.models import Q
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from apps.departments.finance.charges import charged
from . import access, closing, moves, presenters, services
from .models import Deal, DealMove

PAGE = 10
MAX_PAGE = 50


def _data(request) -> dict:
    return request.data if isinstance(request.data, dict) else {}


def _one(request, deal_id):
    return services.get(request.user, resolve_family_group(request), deal_id)


def _detail(request, deal_id, code=status.HTTP_200_OK):
    deal, acts = services.get(request.user, resolve_family_group(request), deal_id)
    return Response(presenters.detail(deal, acts, request.user), status=code)


class DealListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        qs = Deal.objects.filter(family_group=family, is_archived=False).select_related("owner_person", "entity", "run_by")
        if request.query_params.get("status"):
            qs = qs.filter(status=request.query_params["status"])
        if request.query_params.get("q"):
            qs = qs.filter(Q(name__icontains=request.query_params["q"]))
        rows = []
        for deal in qs:
            acts = access.acts_of(request.user, deal)
            if acts:
                rows.append(presenters.basic(deal, acts, request.user))
        try:
            size = min(max(int(request.query_params.get("page_size") or PAGE), 1), MAX_PAGE)
            page = max(int(request.query_params.get("page") or 1), 1)
        except ValueError as exc:
            raise ValidationPlatformError("Give the page as a number.") from exc
        total = len(rows)
        # The old screens read a plain list; "page" and "page_size" are optional and the answer is still the rows themselves.
        out = rows[(page - 1) * size: page * size] if "page" in request.query_params else rows
        response = Response(out)
        response["X-Total-Count"] = str(total)
        return response

    def post(self, request):
        deal = services.create_deal(actor=request.user, family_group=resolve_family_group(request), d=_data(request))
        return _detail(request, deal.id, status.HTTP_201_CREATED)


class DealDetailView(APIView):
    def get(self, request, deal_id):
        return _detail(request, deal_id)

    def patch(self, request, deal_id):
        deal, _ = _one(request, deal_id)
        d = _data(request)
        with transaction.atomic():
            if set(d) - {"run_by_person_id"}:
                services.update_deal(actor=request.user, deal=deal, d=d)
            if d.get("run_by_person_id"):
                services.set_runner(actor=request.user, deal=deal, person_id=d["run_by_person_id"])
        return _detail(request, deal_id)


class WaitingView(APIView):
    """Money records waiting for this person, who keeps the account they are in."""

    def get(self, request):
        family = resolve_family_group(request)
        out = []
        for m in moves.waiting_for(request.user, family):
            acts = access.acts_of(request.user, m.deal)
            row = presenters.move_row(m, m.deal, acts, request.user)
            # They answer for the money, so they read how much; which private deal it is for stays its owner's.
            out.append({**row, "amount": str(m.amount), "deal_id": str(m.deal_id), "deal_name": m.deal.name if acts else "A private deal",
                        "account_name": m.account.name, **({} if acts else {"note": "", "partner_name": None})})
        return Response(out)


class PartnersView(APIView):
    def post(self, request, deal_id):
        deal, _ = _one(request, deal_id)
        p = services.add_partner(actor=request.user, deal=deal, row=_data(request))
        deal, acts = _one(request, deal_id)
        return Response(presenters.partner_row(p, deal, acts, request.user), status=status.HTTP_201_CREATED)


class PartnerView(APIView):
    def patch(self, request, deal_id, partner_id):
        deal, _ = _one(request, deal_id)
        p = services.change_partner(actor=request.user, deal=deal, partner_id=partner_id, d=_data(request))
        deal, acts = _one(request, deal_id)
        return Response(presenters.partner_row(p, deal, acts, request.user))

    def delete(self, request, deal_id, partner_id):
        deal, _ = _one(request, deal_id)
        services.remove_partner(actor=request.user, deal=deal, partner_id=partner_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class NamingView(APIView):
    yes = True

    def post(self, request, deal_id):
        services.answer_naming(actor=request.user, deal_id=deal_id, family_group=resolve_family_group(request), yes=self.yes)
        try:
            return _detail(request, deal_id)
        except PermissionDeniedError:  # they said no and left: the deal is no longer theirs to see
            return Response({"left": True})


class LeaveView(NamingView):
    yes = False


class MovesView(APIView):
    def get(self, request, deal_id):
        deal, acts = _one(request, deal_id)
        if "see" not in acts:
            return Response([])
        return Response([presenters.move_row(m, deal, acts, request.user) for m in moves.history(deal)])

    @charged
    def post(self, request, deal_id):
        move = moves.record(actor=request.user, family_group=resolve_family_group(request), deal_id=deal_id, d=_data(request))
        deal, acts = _one(request, deal_id)
        row = presenters.move_row(DealMove.objects.select_related("partner__person", "account", "recorded_by__person").get(pk=move.pk), deal, acts, request.user)
        return Response({**row, "waiting_for": _waiting_for(move)}, status=status.HTTP_201_CREATED)


def _waiting_for(move) -> str | None:
    from apps.departments.finance import keepers

    return keepers.answers_for(move.account) if move.status == DealMove.Status.WAITING and move.account_id else None


class MoveConfirmView(APIView):
    def post(self, request, deal_id, move_id):
        m = moves.confirm(actor=request.user, family_group=resolve_family_group(request), move_id=move_id)
        return Response({"id": str(m.id), "status": m.status})


class MoveDeclineView(APIView):
    def post(self, request, deal_id, move_id):
        m = moves.decline(actor=request.user, family_group=resolve_family_group(request), move_id=move_id, reason=_data(request).get("reason"))
        return Response({"id": str(m.id), "status": m.status})


class MoveWithdrawView(APIView):
    def post(self, request, deal_id, move_id):
        m = moves.withdraw(actor=request.user, family_group=resolve_family_group(request), move_id=move_id)
        return Response({"id": str(m.id), "status": m.status})


class UndoView(APIView):
    def post(self, request, deal_id):
        d = _data(request)
        moves.undo(actor=request.user, family_group=resolve_family_group(request), deal_id=deal_id, move_id=d.get("move_id"), reason=d.get("reason"))
        return _detail(request, deal_id)


class ProposeCloseView(APIView):
    def post(self, request, deal_id):
        closing.propose(actor=request.user, family_group=resolve_family_group(request), deal_id=deal_id)
        return _detail(request, deal_id)


class ConfirmView(APIView):
    def post(self, request, deal_id):
        closing.confirm(actor=request.user, family_group=resolve_family_group(request), deal_id=deal_id, d=_data(request))
        return _detail(request, deal_id)


class DisputeView(APIView):
    def post(self, request, deal_id):
        closing.dispute(actor=request.user, family_group=resolve_family_group(request), deal_id=deal_id, reason=_data(request).get("reason"))
        return _detail(request, deal_id)


class CancelView(APIView):
    def post(self, request, deal_id):
        services.cancel(actor=request.user, deal_id=deal_id, family_group=resolve_family_group(request))
        return _detail(request, deal_id)


class CopyView(APIView):
    def post(self, request, deal_id):
        new = services.copy(actor=request.user, deal_id=deal_id, family_group=resolve_family_group(request))
        return _detail(request, new.id, status.HTTP_201_CREATED)


class ToBusinessView(APIView):
    def post(self, request, deal_id):
        return Response(services.to_business(actor=request.user, deal_id=deal_id, family_group=resolve_family_group(request)), status=status.HTTP_201_CREATED)
