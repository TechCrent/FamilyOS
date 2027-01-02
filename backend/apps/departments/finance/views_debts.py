"""Debts between people, phone and family web only. Wire `urls_debts.urlpatterns` into finance/urls.py.

Every route finds the debt through `debts.get_debt`, so someone who isn't on it gets the same answer as for an id that isn't there."""

from __future__ import annotations

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import ValidationPlatformError

from .charges import charged
from . import debts as d
from . import debts_book as book
from . import debts_money as money
from . import debts_split as splits
from . import debts_view as show


def _data(request) -> dict:
    return request.data.dict() if hasattr(request.data, "dict") else dict(request.data)


def _fresh(account, family_group, debt_id) -> dict:
    """The debt as the account sees it now, with its history."""
    debt = d.get_debt(account, family_group, debt_id)
    return show.detail(debt, account, family_group)


class DebtListView(APIView):
    """GET: my totals and every debt I'm on. POST: add one (a person, or a name for a private outside debt)."""

    def get(self, request):
        return Response(show.overview(request.user, resolve_family_group(request)))

    def post(self, request):
        family, v = resolve_family_group(request), _data(request)
        debt = d.add_debt(
            actor=request.user, family_group=family, direction=v.get("direction"), person_id=v.get("person_id") or None,
            outside_name=v.get("outside_name") or "", amount=v.get("amount"), currency=v.get("currency"), reason=v.get("reason"),
            happened_on=v.get("happened_on") or None, pay_back_by=v.get("pay_back_by") or None, client_key=v.get("client_key"))
        return Response(_fresh(request.user, family, debt.id), status=status.HTTP_201_CREATED)


class DebtPeopleView(APIView):
    """Who I can name in a debt or a split, and my own accounts a debt can be added to (for the pickers)."""

    def get(self, request):
        family = resolve_family_group(request)
        if show.services_is_off(request.user):
            return Response({"me": None, "people": [], "places": []})
        return Response({"me": str(request.user.person_id), "people": d.candidates(request.user, family),
                         "places": book.own_places(request.user, family)})


class DebtSplitView(APIView):
    """POST {total, currency, reason, method: equal|exact, sharers: [{person_id | outside_name, amount?}], client_key}"""

    def post(self, request):
        family, v = resolve_family_group(request), _data(request)
        split = splits.split_cost(
            actor=request.user, family_group=family, total=v.get("total"), currency=v.get("currency"), reason=v.get("reason"),
            sharers=v.get("sharers"), method=v.get("method") or "equal", happened_on=v.get("happened_on") or None,
            client_key=v.get("client_key"))
        return Response(splits.view_for(split, request.user), status=status.HTTP_201_CREATED)


def _terms(v) -> dict:
    return {k: v.get(k) for k in ("amount", "reason", "happened_on", "pay_back_by") if v.get(k)} | (
        {"clear_pay_back_by": True} if v.get("clear_pay_back_by") else {})


class DebtView(APIView):
    """GET: one debt, for the two people on it. POST {action, ...}: every step."""

    def get(self, request, debt_id):
        return Response(_fresh(request.user, resolve_family_group(request), debt_id))

    @charged
    def post(self, request, debt_id):
        family, v, who = resolve_family_group(request), _data(request), request.user
        base = {"actor": who, "family_group": family, "debt_id": debt_id}
        step = ACTIONS.get(v.get("action"))
        if step is None:
            raise ValidationPlatformError("Unknown action.")
        step(base, v)
        return Response(_fresh(who, family, debt_id))


def _yes(v) -> bool:
    return v.get("accept") in (True, "true", "1", 1)


ACTIONS = {
    "answer": lambda b, v: d.answer(**b, accept=_yes(v), reason=v.get("reason") or ""),
    "edit": lambda b, v: d.change_before_yes(**b, **_terms(v)),
    "withdraw": lambda b, v: d.withdraw(**b),
    "repay": lambda b, v: money.repay(**b, amount=v.get("amount"), paid_on=v.get("paid_on") or None, note=v.get("note") or "",
                                      client_key=v.get("client_key")),
    "answer_repayment": lambda b, v: money.answer_repayment(**b, repayment_id=v.get("repayment_id"), accept=_yes(v),
                                                            reason=v.get("reason") or ""),
    "withdraw_repayment": lambda b, v: money.withdraw_repayment(**b, repayment_id=v.get("repayment_id")),
    "forgive": lambda b, v: money.forgive(**b, amount=v.get("amount") or None, note=v.get("note") or "", client_key=v.get("client_key")),
    "propose_change": lambda b, v: d.propose_change(**b, why=v.get("why") or "", **_terms(v)),
    "answer_change": lambda b, v: d.answer_change(**b, change_id=v.get("change_id"), accept=_yes(v), reason=v.get("reason") or ""),
    "withdraw_change": lambda b, v: d.withdraw_change(**b, change_id=v.get("change_id")),
    "dispute": lambda b, v: d.dispute(**b, reason=v.get("reason")),
    "close_dispute": lambda b, v: d.close_dispute(**b),
    "remind": lambda b, v: d.nudge(**b),
    "add_to_book": lambda b, v: book.add_to_my_book(**b, account_id=v.get("account_id"), repayment_id=v.get("repayment_id") or None),
}
