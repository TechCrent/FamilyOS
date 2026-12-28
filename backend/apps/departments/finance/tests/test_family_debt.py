"""Family debt: money the family has borrowed."""

import datetime
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.departments.finance import changes, family_debt as fd, ledger, totals
from apps.departments.finance import services as fin
from apps.departments.finance.models import FinanceChange, JournalEntry, Loan, LoanPayment, Transaction
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

from .test_changes_delete import _confirmed, _say
from .test_finance_phase2 import _assert_books_balance, _client
from .test_finance_requests import fund  # noqa: F401  (kofi keeps and manages; yaw and ama approve; esi views; nana linked; abena 12)

TODAY = timezone.localdate()
D = datetime.timedelta
L = Loan.Status
S = FinanceChange.Status


@pytest.fixture
def money(fund):
    p, e, bank, cash = fund
    _confirmed(bank, cash)
    return p, e, bank, cash


def _borrow(p, e, bank, amount="1000", **kw):
    args = dict(actor=p["kofi"], entity=e, amount=amount, lender_name="Uncle Kojo", rate=0, plan="none", into="account", account_id=bank.id,
                purpose="Roof repair")
    args.update(kw)
    return fd.add_debt(**args)


def _correct(p, who, loan_or_payment, target_type, action, approver="yaw"):
    return changes.ask(actor=p[who], family_group=_family(p), kind="correct",
                       target_type=target_type, target_id=loan_or_payment.id, reason="Agreed with the family", approver_id=p[approver].id,
                       changes={"action": action})


def _family(p):
    from apps.departments.families.models import FamilyMembership

    return FamilyMembership.objects.filter(person=p["kofi"].person).first().family_group


# --- adding -------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_debt_paid_into_an_account_adds_the_money_and_the_liability(money):
    p, e, bank, _ = money
    loan = _borrow(p, e, bank)
    assert loan.status == L.ACTIVE and loan.direction == "borrowed" and loan.principal_outstanding == 1000
    assert loan.owed_since == loan.last_interest_date and not loan.opening  # the day the money came in, not the day it was typed
    assert ledger.native_balance(bank) == Decimal("6000.00")
    assert ledger.balance_sheet(e, TODAY)["balanced"]
    _assert_books_balance(e)
    assert not Notification.objects.filter(recipient=p["kofi"], source_object_id=str(loan.id)).exists()  # not told of their own doing


@pytest.mark.django_db
def test_a_debt_the_family_already_had_moves_no_money_and_is_not_income(money):
    p, e, bank, _ = money
    since = TODAY - D(days=90)
    loan = fd.add_debt(actor=p["kofi"], entity=e, amount="2500", lender_name="The bank", into="existing", owed_since=str(since), rate="12")
    assert loan.opening and loan.status == L.ACTIVE and loan.last_interest_date == since
    assert ledger.native_balance(bank) == Decimal("5000.00")  # no account gained anything
    assert not Transaction.objects.filter(source_type="loan", source_id=str(loan.id)).exists()
    income = ledger.income_statement(e, since - D(days=1), TODAY)
    assert Decimal(str(income["total_income"])) == 0
    _assert_books_balance(e)
    assert fd.interest_due(loan) > 0


@pytest.mark.django_db
def test_adding_needs_manage_access_a_family_book_and_a_just_once_click(money):
    p, e, bank, _ = money
    with pytest.raises(PermissionDeniedError):
        _borrow(p, e, bank, actor=p["esi"])  # may see the book, may not manage it
    with pytest.raises(PermissionDeniedError):
        _borrow(p, e, bank, actor=p["yaw"])
    with pytest.raises(ValidationPlatformError):
        _borrow(p, e, bank, lender_name="")
    with pytest.raises(ValidationPlatformError):
        _borrow(p, e, bank, amount="0")
    with pytest.raises(ValidationPlatformError):
        _borrow(p, e, bank, rate="120")
    with pytest.raises(ValidationPlatformError):
        fd.add_debt(actor=p["kofi"], entity=e, amount="10", lender_name="X", into="existing", owed_since=str(TODAY + D(days=3)))
    _borrow(p, e, bank)
    with pytest.raises(ValidationPlatformError):
        _borrow(p, e, bank)  # the same click again
    assert Loan.objects.filter(entity=e).count() == 1
    assert ledger.native_balance(bank) == Decimal("6000.00")


@pytest.mark.django_db
def test_a_personal_book_has_no_family_debt(money):
    p, *_ = money
    mine = fin.create_financial_entity(account=p["kofi"], family_group=_family(p), name="Kofi's own", entity_type="person")
    with pytest.raises(PermissionDeniedError):
        fd.add_debt(actor=p["kofi"], entity=mine, amount="10", lender_name="X", into="existing", owed_since=str(TODAY))


# --- who sees ------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_only_people_who_may_see_the_books_records_see_its_debts(money):
    p, e, bank, _ = money
    _borrow(p, e, bank)
    fam = _family(p)
    for who in ("kofi", "yaw", "esi"):
        assert len(fd.overview(p[who], fam)["open"]) == 1, who
    for who in ("nana", "abena"):  # a linked member sees their own part; a child sees no amounts
        assert fd.overview(p[who], fam)["open"] == []
    assert fd.overview(p["kofi"], fam)["totals"] == [{"currency": "GHS", "owed": "1000.00"}]
    assert fd.overview(p["nana"], fam)["totals"] == []
    loan = Loan.objects.get()
    with pytest.raises(PermissionDeniedError):
        fd.find_debt(p["nana"], fam, loan.id)


@pytest.mark.django_db
def test_the_overview_totals_gain_debts_per_currency_for_those_who_may_see(money):
    p, e, bank, _ = money
    _borrow(p, e, bank, "1000")
    fam = _family(p)
    t = totals.totals_for(p["yaw"], fam)
    assert t["debts"] == {"count": 1, "currencies": [{"currency": "GHS", "owed": "1000.00"}]}
    assert t["funds"]["currencies"][0]["held"] == "6300.00"  # funds are not reduced by what is owed
    assert totals.totals_for(p["nana"], fam)["debts"] == {"count": 0, "currencies": []}


# --- repaying ------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_repayment_takes_interest_first_and_can_be_in_parts(money):
    p, e, bank, _ = money
    loan = fd.add_debt(actor=p["kofi"], entity=e, amount="1000", lender_name="Uncle Kojo", rate="10", into="existing",
                       owed_since=str(TODAY - D(days=73)))
    due = fd.interest_due(loan)
    assert due == Decimal("20.00")  # 1000 x 10% x 73 / 365
    fd.repay(actor=p["kofi"], loan=loan, account_id=bank.id, amount="120")
    loan.refresh_from_db()
    assert loan.interest_paid == Decimal("20.00") and loan.principal_outstanding == Decimal("900.00")
    assert ledger.native_balance(bank) == Decimal("4880.00")
    pay = loan.payments.get()
    assert (pay.principal, pay.interest) == (Decimal("100.00"), Decimal("20.00"))
    fd.repay(actor=p["kofi"], loan=loan, account_id=bank.id, amount="900", date=str(TODAY))
    loan.refresh_from_db()
    assert loan.status == L.SETTLED and loan.principal_outstanding == 0
    _assert_books_balance(e)
    assert fd.overview(p["yaw"], _family(p))["paid"][0]["id"] == str(loan.id)


@pytest.mark.django_db
def test_a_repayment_is_refused_when_too_much_wrong_account_wrong_person_or_sent_twice(money):
    p, e, bank, cash = money
    loan = _borrow(p, e, bank, "500")
    with pytest.raises(ValidationPlatformError):
        fd.repay(actor=p["kofi"], loan=loan, account_id=bank.id, amount="501")
    for who in ("yaw", "esi", "nana"):  # approvers and viewers don't move the money
        with pytest.raises(PermissionDeniedError):
            fd.repay(actor=p[who], loan=loan, account_id=bank.id, amount="10")
    with pytest.raises(ValidationPlatformError):
        fd.repay(actor=p["kofi"], loan=loan, account_id=bank.id, amount="10", date=str(TODAY + D(days=2)))
    fd.repay(actor=p["kofi"], loan=loan, account_id=bank.id, amount="100")
    with pytest.raises(ValidationPlatformError):
        fd.repay(actor=p["kofi"], loan=loan, account_id=bank.id, amount="100")  # the same click again
    loan.refresh_from_db()
    assert loan.principal_outstanding == 400 and loan.payments.count() == 1
    assert ledger.native_balance(bank) == Decimal("5400.00")
    fd.repay(actor=p["kofi"], loan=loan, account_id=bank.id, amount="150")  # a different amount is a new payment
    assert loan.payments.count() == 2


@pytest.mark.django_db
def test_the_lender_cannot_record_a_repayment_to_themselves(money):
    p, e, bank, _ = money
    loan = _borrow(p, e, bank, "500", lender_name="", lender_person_id=p["kofi"].person_id)
    assert loan.counterparty_person == p["kofi"].person
    with pytest.raises(PermissionDeniedError):
        fd.repay(actor=p["kofi"], loan=loan, account_id=bank.id, amount="10")


@pytest.mark.django_db
def test_instalments_show_the_next_payment_and_overdue(money):
    p, e, bank, _ = money
    loan = _borrow(p, e, bank, "1200", plan="instalments", term_months="12", first_due_on=str(TODAY + D(days=10)))
    nxt = fd.next_payment(loan)
    assert nxt == {"on": str(TODAY + D(days=10)), "amount": "100.00"} and not fd.is_overdue(loan)
    Loan.objects.filter(pk=loan.pk).update(first_due_on=TODAY - D(days=5))
    loan.refresh_from_db()
    assert fd.is_overdue(loan) and fd.debt_dict(loan, p["yaw"])["overdue"]
    fd.repay(actor=p["kofi"], loan=loan, account_id=bank.id, amount="100")
    loan.refresh_from_db()
    assert fd.next_payment(loan)["on"] == str(fin._add_months(TODAY - D(days=5), 1))


# --- mistakes -----------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_manager_edits_the_lender_purpose_rate_and_dates_with_a_reason(money):
    p, e, bank, _ = money
    loan = _borrow(p, e, bank, "1000", plan="date", repay_by=str(TODAY + D(days=60)))
    with pytest.raises(ValidationPlatformError):
        fd.edit_debt(actor=p["kofi"], loan=loan, reason="", values={"rate": "5"})
    with pytest.raises(PermissionDeniedError):
        fd.edit_debt(actor=p["yaw"], loan=loan, reason="Wrong name", values={"rate": "5"})
    with pytest.raises(ValidationPlatformError):
        fd.edit_debt(actor=p["kofi"], loan=loan, reason="Wrong", values={"amount": "5"})
    fd.edit_debt(actor=p["kofi"], loan=loan, reason="Rate was 5 not 0", values={"rate": "5", "lender_name": "Uncle Kwaku", "repay_by": str(TODAY + D(days=90))})
    loan.refresh_from_db()
    assert loan.annual_interest_rate == 5 and loan.counterparty == "Uncle Kwaku" and loan.repay_by == TODAY + D(days=90)
    assert any("Rate was 5 not 0" in h["text"] for h in fd.debt_dict(loan, p["kofi"], detail=True)["history"])


@pytest.mark.django_db
def test_letting_a_debt_go_needs_another_adult_and_the_rest_becomes_other_income(money):
    p, e, bank, _ = money
    loan = _borrow(p, e, bank, "800")
    fd.repay(actor=p["kofi"], loan=loan, account_id=bank.id, amount="300")
    c = _correct(p, "kofi", loan, "debt", "let_go")
    assert c.status == S.WAITING and {a.username for a in changes._assignees(c)} == {"yaw"}
    assert changes.change_dict(c, p["yaw"])["name"] == "debt to Uncle Kojo"
    assert "Let go of the debt to Uncle Kojo" in Notification.objects.get(recipient=p["yaw"], source_object_id=str(c.approval_id)).title
    with pytest.raises(PermissionDeniedError):
        _say(c, p["kofi"])  # the person asking never answers
    _say(c, p["yaw"])
    c.refresh_from_db(), loan.refresh_from_db()
    assert c.status == S.DONE and loan.status == L.SETTLED and loan.forgiven == 500 and loan.principal_outstanding == 0
    income = ledger.income_statement(e, TODAY - D(days=1), TODAY)
    assert Decimal(str(income["total_income"])) == 500
    assert ledger.native_balance(bank) == Decimal("5500.00")  # 5000 + 800 borrowed - 300 repaid: letting it go moves no cash
    _assert_books_balance(e)
    assert fd.debt_dict(loan, p["kofi"])["reason"] == "Agreed with the family"


@pytest.mark.django_db
def test_an_approver_may_not_ask_for_what_only_a_manager_may(money):
    p, e, bank, _ = money
    loan = _borrow(p, e, bank, "800")
    with pytest.raises(PermissionDeniedError):
        _correct(p, "esi", loan, "debt", "let_go")
    with pytest.raises(ValidationPlatformError):
        _correct(p, "kofi", loan, "debt", "shred")


@pytest.mark.django_db
def test_a_debt_nobody_repaid_can_be_cancelled_and_the_money_goes_back(money):
    p, e, bank, _ = money
    loan = _borrow(p, e, bank, "800")
    assert ledger.native_balance(bank) == Decimal("5800.00")
    c = _correct(p, "kofi", loan, "debt", "cancel")
    _say(c, p["yaw"])
    loan.refresh_from_db()
    assert loan.status == L.CANCELLED and ledger.native_balance(bank) == Decimal("5000.00")
    assert fd.overview(p["kofi"], _family(p))["open"] == [] and fd.overview(p["kofi"], _family(p))["paid"] == []
    _assert_books_balance(e)
    # one with a repayment can't be cancelled
    second = _borrow(p, e, bank, "300", lender_name="Aunt Ama")
    fd.repay(actor=p["kofi"], loan=second, account_id=bank.id, amount="50")
    with pytest.raises(ValidationPlatformError):
        _correct(p, "kofi", second, "debt", "cancel")


@pytest.mark.django_db
def test_a_debt_recorded_as_already_existing_is_cancelled_by_reversing_the_opening_entry(money):
    p, e, bank, _ = money
    loan = fd.add_debt(actor=p["kofi"], entity=e, amount="400", lender_name="Bank", into="existing", owed_since=str(TODAY - D(days=5)))
    _say(_correct(p, "kofi", loan, "debt", "cancel"), p["yaw"])
    loan.refresh_from_db()
    assert loan.status == L.CANCELLED
    assert ledger.balances(e)  # still adds up
    _assert_books_balance(e)


@pytest.mark.django_db
def test_only_the_latest_repayment_can_be_undone_and_it_is_put_back_exactly(money):
    p, e, bank, _ = money
    loan = fd.add_debt(actor=p["kofi"], entity=e, amount="1000", lender_name="Uncle Kojo", rate="10", into="existing", owed_since=str(TODAY - D(days=73)))
    fd.repay(actor=p["kofi"], loan=loan, account_id=bank.id, amount="120", date=str(TODAY - D(days=30)))
    loan.refresh_from_db()
    fd.repay(actor=p["kofi"], loan=loan, account_id=bank.id, amount="200", date=str(TODAY))
    first, second = loan.payments.order_by("created_at")
    with pytest.raises(ValidationPlatformError):
        _correct(p, "kofi", first, "debt_repayment", "undo")
    c = _correct(p, "kofi", second, "debt_repayment", "undo")
    assert "Undo repayment of GHS 200.00" in Notification.objects.get(recipient=p["yaw"], source_object_id=str(c.approval_id)).title
    _say(c, p["yaw"])
    loan.refresh_from_db(), second.refresh_from_db()
    assert second.undone_at and loan.status == L.ACTIVE and loan.last_interest_date == TODAY - D(days=30)
    assert loan.principal_outstanding == Decimal("891.78") and loan.interest_paid == Decimal("11.78")  # 43 days of interest on 1000 at 10%, then the rest to principal
    assert ledger.native_balance(bank) == Decimal("4880.00")
    _assert_books_balance(e)
    assert fd.debt_dict(loan, p["kofi"])["actions"]["undo"]  # the earlier one is now the latest


@pytest.mark.django_db
def test_undoing_a_repayment_that_settled_the_debt_makes_it_open_again(money):
    p, e, bank, _ = money
    loan = _borrow(p, e, bank, "100")
    fd.repay(actor=p["kofi"], loan=loan, account_id=bank.id, amount="100")
    loan.refresh_from_db()
    assert loan.status == L.SETTLED
    _say(_correct(p, "kofi", loan.payments.get(), "debt_repayment", "undo"), p["yaw"])
    loan.refresh_from_db()
    assert loan.status == L.ACTIVE and loan.principal_outstanding == 100


@pytest.mark.django_db
def test_an_answered_request_cannot_be_used_twice_and_the_books_changing_lapses_it(money):
    p, e, bank, _ = money
    loan = _borrow(p, e, bank, "300")
    c = _correct(p, "kofi", loan, "debt", "cancel")
    fd.repay(actor=p["kofi"], loan=loan, account_id=bank.id, amount="50")  # the debt changed after it was asked
    _say(c, p["yaw"])
    c.refresh_from_db(), loan.refresh_from_db()
    assert c.status == S.LAPSED and loan.status == L.ACTIVE


# --- reminders ----------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_reminders_go_to_managers_and_keepers_7_days_before_on_the_day_and_weekly_never_twice(money):
    p, e, bank, _ = money
    loan = _borrow(p, e, bank, "300", plan="date", repay_by=str(TODAY + D(days=7)))
    assert fd.remind(TODAY) > 0 and fd.remind(TODAY) == 0  # never twice in a day
    assert Notification.objects.filter(recipient=p["kofi"], source_object_id=str(loan.id), title__contains="Due in 7 days").exists()
    assert not Notification.objects.filter(recipient=p["yaw"], source_object_id=str(loan.id), title__contains="Due in").exists()
    assert fd.remind(TODAY + D(days=3)) == 0
    assert fd.remind(TODAY + D(days=7)) > 0
    assert Notification.objects.filter(recipient=p["kofi"], title__contains="Due today").exists()
    assert fd.remind(TODAY + D(days=8)) > 0  # late, the first time
    assert Notification.objects.filter(recipient=p["kofi"], title__startswith="Overdue").exists()
    assert fd.remind(TODAY + D(days=9)) == 0 and fd.remind(TODAY + D(days=14)) == 0  # not yet a week since the last
    assert fd.remind(TODAY + D(days=15)) > 0
    assert Notification.objects.filter(recipient=p["kofi"], source_object_id=str(loan.id)).count() == 4


@pytest.mark.django_db
def test_no_reminder_for_a_debt_with_no_date_or_one_that_is_paid(money):
    p, e, bank, _ = money
    loan = _borrow(p, e, bank, "100")
    assert fd.remind(TODAY) == 0
    Loan.objects.filter(pk=loan.pk).update(repay_by=TODAY, status=L.SETTLED)
    assert fd.remind(TODAY) == 0


# --- the api ------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_the_api_lists_adds_repays_and_hides_from_others(money, family_group):
    p, e, bank, _ = money
    c = _client("kofi", family_group)
    r = c.post("/api/v1/finance/family-debt/", {"fund_id": str(e.id), "amount": "700", "lender_name": "Uncle Kojo", "plan": "none", "into": "account",
                                                "account_id": str(bank.id)}, format="json")
    assert r.status_code == 201, r.content
    loan_id = r.json()["id"]
    assert r.json()["left"] == "700.00" and r.json()["actions"]["repay"]
    body = _client("yaw", family_group).get("/api/v1/finance/family-debt/").json()
    assert body["totals"] == [{"currency": "GHS", "owed": "700.00"}] and len(body["open"]) == 1 and body["funds"] == []
    assert _client("nana", family_group).get("/api/v1/finance/family-debt/").json()["open"] == []
    assert _client("nana", family_group).get(f"/api/v1/finance/family-debt/{loan_id}/").status_code == 403
    assert _client("esi", family_group).post(f"/api/v1/finance/family-debt/{loan_id}/repay/", {"account_id": str(bank.id), "amount": "5"}, format="json").status_code == 403
    r = c.post(f"/api/v1/finance/family-debt/{loan_id}/repay/", {"account_id": str(bank.id), "amount": "200"}, format="json")
    assert r.status_code == 200 and r.json()["left"] == "500.00" and len(r.json()["payments"]) == 1
    again = c.post(f"/api/v1/finance/family-debt/{loan_id}/repay/", {"account_id": str(bank.id), "amount": "200"}, format="json")
    assert again.status_code == 400
    r = c.post(f"/api/v1/finance/family-debt/{loan_id}/edit/", {"reason": "Wrong lender", "lender_name": "Aunt Ama"}, format="json")
    assert r.status_code == 200 and r.json()["lender"] == "Aunt Ama"
    assert body["funds"] == [] and _client("kofi", family_group).get("/api/v1/finance/family-debt/").json()["funds"][0]["accounts"]


# --- interest a payment didn't cover --------------------------------------------------------------------------------


@pytest.mark.django_db
def test_interest_a_payment_did_not_cover_stays_owed_and_undo_puts_it_back(money):
    p, e, bank, _ = money
    start = TODAY - D(days=200)
    loan = fd.add_debt(actor=p["kofi"], entity=e, amount="1000", lender_name="The bank", into="existing", owed_since=str(start), rate="36.5")
    loan = fd.repay(actor=p["kofi"], loan=loan, account_id=bank.id, amount="60", date=str(start + D(days=100)))  # 100.00 was due
    assert (loan.principal_outstanding, loan.interest_paid, loan.interest_unpaid) == (1000, 60, 40)
    assert fd.interest_due(loan) == Decimal("140.00")  # the 40 left, and 100 more: no interest on interest
    loan = fd.repay(actor=p["kofi"], loan=loan, account_id=bank.id, amount="1140")
    assert loan.status == L.SETTLED and loan.interest_paid == 200 and loan.interest_unpaid == 0
    c = _correct(p, "kofi", fd.latest_payment(loan), "debt_repayment", "undo")
    _say(c, p["yaw"])
    loan.refresh_from_db()
    assert (loan.status, loan.principal_outstanding, loan.interest_unpaid, fd.interest_due(loan)) == (L.ACTIVE, 1000, 40, Decimal("140.00"))
    _assert_books_balance(e)


@pytest.mark.django_db
def test_a_repayment_from_the_older_loans_screen_can_be_undone_too(money):
    p, e, bank, _ = money
    loan = fd.add_debt(actor=p["kofi"], entity=e, amount="1000", lender_name="The bank", into="existing", owed_since=str(TODAY - D(days=100)), rate="36.5")
    fin.change_loan(actor=p["kofi"], loan=loan, action="repay", amount="300", account_id=bank.id)
    loan.refresh_from_db()
    kept = fd.latest_payment(loan)
    assert (kept.principal, kept.interest, kept.before_last_interest_date) == (200, 100, TODAY - D(days=100))


@pytest.mark.django_db
def test_money_cannot_have_come_in_on_a_later_date(money):
    p, e, bank, _ = money
    with pytest.raises(ValidationPlatformError):
        _borrow(p, e, bank, date=str(TODAY + D(days=1)))


@pytest.mark.django_db
def test_a_notice_about_a_family_debt_opens_only_for_who_may_see_it(money):
    from apps.platform.notifications.about import visible_ids

    p, e, bank, _ = money
    loan = _borrow(p, e, bank)
    seen = {name: visible_ids(account=p[name], family_group=_family(p), kind="FamilyDebt", ids=[str(loan.id)]) for name in ("kofi", "esi", "abena")}
    assert seen == {"kofi": {str(loan.id)}, "esi": {str(loan.id)}, "abena": set()}


@pytest.mark.django_db
def test_a_debt_whose_only_repayment_was_undone_can_be_cancelled(money):
    p, e, bank, _ = money
    loan = _borrow(p, e, bank, "300")
    fd.repay(actor=p["kofi"], loan=loan, account_id=bank.id, amount="50")
    loan.refresh_from_db()
    _say(_correct(p, "kofi", loan.payments.get(), "debt_repayment", "undo"), p["yaw"])
    loan.refresh_from_db()
    assert fd.debt_dict(loan, p["kofi"])["actions"]["cancel"]
    _say(_correct(p, "kofi", loan, "debt", "cancel"), p["yaw"])
    loan.refresh_from_db()
    shown = fd.debt_dict(loan, p["kofi"])
    assert loan.status == L.CANCELLED and shown["repaid"] == "0.00" and shown["progress"] == "0"
    _assert_books_balance(e)


@pytest.mark.django_db
def test_the_older_loans_screen_follows_the_same_dates(money):
    p, e, bank, _ = money
    loan = _borrow(p, e, bank, "300")
    for day in (TODAY - D(days=400), TODAY + D(days=2)):
        with pytest.raises(ValidationPlatformError, match="date"):
            fin.change_loan(actor=p["kofi"], loan=loan, action="repay", amount="50", account_id=bank.id, date=str(day))
