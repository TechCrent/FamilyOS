"""Family debt: money the family has borrowed (family_debt.py). The rules are in the services; these read the request and
shape the answer. Letting a debt go, cancelling it and undoing a repayment are asked through the finance changes
(POST finance/changes/ with kind "correct", target_type "debt" or "debt_repayment" and changes {"action": ...})."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group

from . import family_debt as fd
from .charges import charged
from . import services


def _data(request) -> dict:
    return request.data.dict() if hasattr(request.data, "dict") else dict(request.data)


def _member(request):
    family = resolve_family_group(request)
    services._member(request.user, family)
    return family


class FamilyDebtListView(APIView):
    """GET: the total still owed per currency, the debts, the paid-off ones, and the books a debt can be added to. POST: add one."""

    def get(self, request):
        return Response(fd.overview(request.user, _member(request)))

    def post(self, request):
        family = _member(request)
        d = _data(request)
        entity, _ = services.get_entity(request.user, family, d.get("fund_id"), "manage")
        loan = fd.add_debt(
            actor=request.user, entity=entity, amount=d.get("amount"), lender_person_id=d.get("lender_person_id") or None,
            lender_name=d.get("lender_name") or "", rate=d.get("rate") or 0, plan=d.get("plan") or "none",
            term_months=d.get("term_months"), first_due_on=d.get("first_due_on") or None, repay_by=d.get("repay_by") or None,
            purpose=d.get("purpose") or "",
            into=d.get("into") or "account", account_id=d.get("account_id") or None, date=d.get("date") or None,
            owed_since=d.get("owed_since") or None)
        return Response(fd.debt_dict(loan, request.user, detail=True), status=status.HTTP_201_CREATED)


class FamilyDebtView(APIView):
    def get(self, request, loan_id):
        loan = fd.find_debt(request.user, _member(request), loan_id)
        return Response(fd.debt_dict(loan, request.user, detail=True))


class FamilyDebtRepayView(APIView):
    """POST account_id, amount, date: a repayment, in parts. Sent again, it is refused rather than recorded twice."""

    @charged
    def post(self, request, loan_id):
        loan = fd.find_debt(request.user, _member(request), loan_id)
        d = _data(request)
        loan = fd.repay(actor=request.user, loan=loan, account_id=d.get("account_id"), amount=d.get("amount"), date=d.get("date") or None)
        return Response(fd.debt_dict(loan, request.user, detail=True))


class FamilyDebtEditView(APIView):
    """POST reason and any of: lender_person_id, lender_name, purpose, rate, first_due_on, repay_by."""

    def post(self, request, loan_id):
        loan = fd.find_debt(request.user, _member(request), loan_id)
        d = _data(request)
        reason = d.pop("reason", "")
        loan = fd.edit_debt(actor=request.user, loan=loan, reason=reason, values={k: v for k, v in d.items() if k in fd.EDITABLE})
        return Response(fd.debt_dict(loan, request.user, detail=True))
