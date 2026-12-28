"""Finance phase 4: family loans from money requests."""

import datetime
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.departments.finance import ledger
from apps.departments.finance import services as fin
from apps.departments.finance.models import FinancialAccessGrant, Loan, RepaymentReport, Transaction
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

from .test_finance_phase2 import _assert_books_balance, _client
from .test_finance_requests import fund  # noqa: F401  (kofi keeps, esi second-keeps, yaw and ama approve, nana linked)

G = FinancialAccessGrant.AccessLevel
TODAY = timezone.localdate()


def _lend(p, e, who="nana", amount="300", repay_by=None):
    req = fin.request_money(actor=p[who], entity=e, amount=amount, description="School fees", is_loan=True,
                            repay_by=str(repay_by or TODAY + datetime.timedelta(days=60)))
    fin.decide_request(actor=p["yaw"], req=req, decision="approve")
    fin.release_request(actor=p["kofi"], req=req)
    req.refresh_from_db()
    return req, req.loan


@pytest.mark.django_db
def test_releasing_an_ill_pay_it_back_request_makes_a_loan(fund):
    p, e, bank, _ = fund
    req, loan = _lend(p, e)
    assert loan.status == Loan.Status.ACTIVE and loan.principal_outstanding == 300 and loan.counterparty_person == p["nana"].person
    assert loan.approved_by == p["yaw"] and loan.repay_by and not loan.term_months
    assert req.transaction.kind == Transaction.Kind.LOAN_DISBURSEMENT
    assert ledger.native_balance(bank) == Decimal("4700.00")
    _assert_books_balance(e)
    mine = fin.my_finance(account=p["nana"], family_group=e.family_group)["loans"]
    assert mine[0]["outstanding"] == "300.00" and mine[0]["actions"]["report"] and mine[0]["repay_by"]


@pytest.mark.django_db
def test_the_keeper_records_repayments_not_the_borrower_or_an_approver(fund):
    p, e, bank, _ = fund
    _, loan = _lend(p, e)
    with pytest.raises(PermissionDeniedError):
        fin.change_loan(actor=p["yaw"], loan=loan, action="repay", account_id=bank.id, amount="100")
    fin.change_loan(actor=p["kofi"], loan=loan, action="repay", account_id=bank.id, amount="100")
    loan.refresh_from_db()
    assert loan.principal_outstanding == 200 and ledger.native_balance(bank) == Decimal("4800.00")
    with pytest.raises(PermissionDeniedError):
        fin.change_loan(actor=p["admin"], loan=loan, action="repay", account_id=bank.id, amount="200")  # a manager doesn't hold it
    fin.change_loan(actor=p["kofi"], loan=loan, action="repay", account_id=bank.id, amount="200")
    loan.refresh_from_db()
    assert loan.status == Loan.Status.SETTLED
    _assert_books_balance(e)


@pytest.mark.django_db
def test_a_borrowers_word_counts_only_once_the_keeper_confirms(family_group, fund):
    p, e, bank, _ = fund
    _, loan = _lend(p, e)
    with pytest.raises(PermissionDeniedError):
        fin.report_repayment(actor=p["kofi"], loan=loan, amount="50", date=str(TODAY))  # only the borrower says so
    with pytest.raises(ValidationPlatformError):
        fin.report_repayment(actor=p["nana"], loan=loan, amount="5000", date=str(TODAY))
    r = _client("nana", family_group).post(f"/api/v1/finance/loans/{loan.id}/repaid/", {"amount": "120", "date": str(TODAY), "note": "MoMo"}, format="json")
    assert r.status_code == 201 and r.json()["status"] == "reported"
    loan.refresh_from_db()
    assert loan.principal_outstanding == 300  # not counted yet
    assert Notification.objects.filter(recipient=p["kofi"], title__contains="Repayment to confirm").exists()
    rep = RepaymentReport.objects.get()
    with pytest.raises(PermissionDeniedError):
        fin.confirm_repayment(actor=p["yaw"], report=rep, account_id=bank.id)  # approvers don't hold the money
    fin.confirm_repayment(actor=p["kofi"], report=rep, account_id=bank.id)
    loan.refresh_from_db()
    rep.refresh_from_db()
    assert loan.principal_outstanding == 180 and rep.status == "confirmed" and rep.transaction is not None
    # A second report the keeper doesn't recognise.
    rep2 = fin.report_repayment(actor=p["nana"], loan=loan, amount="80", date=str(TODAY))
    with pytest.raises(ValidationPlatformError):
        fin.decline_repayment(actor=p["kofi"], report=rep2, reason="")
    fin.decline_repayment(actor=p["kofi"], report=rep2, reason="Nothing came into the account")
    loan.refresh_from_db()
    assert loan.principal_outstanding == 180


@pytest.mark.django_db
def test_when_the_only_keeper_borrows_an_approver_confirms(fund):
    p, e, bank, _ = fund
    _, loan = _lend(p, e, who="kofi")  # kofi keeps the fund and borrows from it (approved first, released to himself)
    assert loan.counterparty_person == p["kofi"].person
    with pytest.raises(PermissionDeniedError):
        fin.change_loan(actor=p["kofi"], loan=loan, action="repay", account_id=bank.id, amount="50")
    assert fin.loan_actions(p["yaw"], loan)["repay"]
    fin.change_loan(actor=p["yaw"], loan=loan, action="repay", account_id=bank.id, amount="50")
    loan.refresh_from_db()
    assert loan.principal_outstanding == 250


@pytest.mark.django_db
def test_writing_off_needs_an_approver_who_isnt_the_borrower(fund):
    p, e, bank, _ = fund
    _, loan = _lend(p, e, who="ama")  # an approver borrows; yaw (the other approver) approved it
    with pytest.raises(PermissionDeniedError):
        fin.change_loan(actor=p["kofi"], loan=loan, action="write_off", reason="x")  # keepers don't forgive
    with pytest.raises(PermissionDeniedError):
        fin.change_loan(actor=p["ama"], loan=loan, action="write_off", reason="x")  # nor the borrower
    fin.change_loan(actor=p["yaw"], loan=loan, action="write_off", reason="Forgiven: wedding gift")
    loan.refresh_from_db()
    assert loan.status == Loan.Status.WRITTEN_OFF
    _assert_books_balance(e)


@pytest.mark.django_db
def test_overdue_after_the_pay_back_date_and_no_direct_lending(family_group, fund):
    p, e, bank, _ = fund
    _, loan = _lend(p, e)
    Loan.objects.filter(id=loan.id).update(repay_by=TODAY - datetime.timedelta(days=1))
    loan.refresh_from_db()
    assert fin.schedule(loan)["arrears"] == "300.00"
    rows = _client("kofi", family_group).get(f"/api/v1/finance/entities/{e.id}/loans/").json()
    assert rows[0]["overdue"] and rows[0]["actions"]["repay"] and not rows[0]["actions"]["write_off"]
    r = _client("kofi", family_group).post(f"/api/v1/finance/entities/{e.id}/loans/", {
        "direction": "lent", "counterparty": "Nana", "principal": "100", "term_months": 2, "first_due_on": str(TODAY)}, format="json")
    assert r.status_code == 400 and "money request" in r.content.decode()
