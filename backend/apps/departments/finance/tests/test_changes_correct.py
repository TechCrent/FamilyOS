"""Correcting posted figures with one other adult's approval: the original is reversed and the right entry posted."""

import datetime
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.departments.finance import changes
from apps.departments.finance import investments as inv_s
from apps.departments.finance import ledger
from apps.departments.finance import services as fin
from apps.departments.finance.models import FinanceChange, Investment, JournalEntry, Transaction
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

from .test_changes_delete import _bill, _confirmed, _say, console  # noqa: F401
from .test_finance_phase2 import _assert_books_balance
from .test_finance_requests import fund  # noqa: F401

TODAY = timezone.localdate()
D = datetime.timedelta
S = FinanceChange.Status


def _expense(p, e, bank, amount="200", on=None):
    cat = e.ledger_accounts.filter(kind="expense").first()
    return fin.record_transaction(actor=p["kofi"], entity=e, kind="expense", amount=amount, date=on or TODAY - D(days=3), description="Hall hire",
                                  account_id=bank.id, category_id=cat.id)


def _correct(p, who, target_type, obj, changes_, approver="yaw", reason="Typed it wrongly"):
    return changes.ask(actor=p[who], family_group=obj.entity.family_group, kind="correct", target_type=target_type, target_id=obj.id,
                       reason=reason, approver_id=p[approver].id if approver else None, changes=changes_)


def _balance_on(e, account, day):
    return ledger.native_balance(account, as_of=day)


@pytest.mark.django_db
def test_correcting_an_amount_reverses_the_original_and_posts_the_right_one(fund, console):
    p, e, bank, cash = fund
    _confirmed(bank, cash)
    tx = _expense(p, e, bank, "200")
    assert ledger.native_balance(bank) == Decimal("4800")
    c = _correct(p, "kofi", "transaction", tx, {"amount": "150", "date": str(TODAY - D(days=4))})
    assert c.status == S.WAITING and list(c.after) == ["amount", "date"] and c.before["amount"] == "200.00"
    assert [r["label"] for r in changes.change_dict(c, p["yaw"])["rows"]] == ["Amount", "Date"]
    assert changes.change_dict(c, p["yaw"])["rows"][0] == {"key": "amount", "label": "Amount", "before": "GHS 200.00", "after": "GHS 150.00"}
    # one other adult is enough, and the console isn't asked
    assert {a.username for a in changes._assignees(c)} == {"yaw"}
    n = Notification.objects.get(recipient=p["yaw"], source_object_id=str(c.approval_id))
    assert not any(ch.isdigit() for ch in n.title + n.body + n.locked_preview)
    # Nothing moves until it's approved
    assert ledger.native_balance(bank) == Decimal("4800")
    journals = JournalEntry.objects.filter(entity=e).count()
    _say(c, p["yaw"])
    c.refresh_from_db()
    assert c.status == S.DONE and c.result["new_transaction"]
    tx.refresh_from_db()
    assert tx.status == "reversed" and tx.reversal_journal_id
    new = Transaction.objects.get(id=c.result["new_transaction"])
    assert new.amount == Decimal("150") and new.status == "settled" and new.source_type == "correction" and new.journal.approved_by == p["yaw"]
    assert JournalEntry.objects.filter(entity=e).count() == journals + 2  # a reversal and the right entry; nothing edited
    assert ledger.native_balance(bank) == Decimal("4850")
    # on every date the books read right: the reversal sits on the original date, not today
    assert _balance_on(e, bank, TODAY - D(days=3)) == Decimal("-150") == _balance_on(e, bank, TODAY - D(days=4))  # opening balance is today
    assert _balance_on(e, bank, TODAY - D(days=5)) == Decimal("0")
    _assert_books_balance(e)
    assert Notification.objects.filter(recipient=p["kofi"], title="Corrected: Hall hire").exists()
    with pytest.raises(ValidationPlatformError):  # replay
        _say(c, p["yaw"])


@pytest.mark.django_db
def test_wrong_approver_self_approval_and_the_console_only_where_it_can_see(fund, console):
    p, e, bank, cash = fund
    _confirmed(bank, cash)
    tx = _expense(p, e, bank)
    c = _correct(p, "kofi", "transaction", tx, {"amount": "100"})
    for who in (p["kofi"], p["ama"], console, p["esi"]):
        with pytest.raises(PermissionDeniedError):
            _say(c, who)
    with pytest.raises(ValidationPlatformError):
        _correct(p, "kofi", "transaction", tx, {"amount": "120"}, approver="abena")  # a child
    with pytest.raises(ValidationPlatformError):
        _correct(p, "kofi", "transaction", tx, {"amount": "120"}, approver="kofi")  # the asker
    # the console can be the one adult for a family fund, which it can see
    tx2 = _expense(p, e, bank, "20")
    c2 = changes.ask(actor=p["kofi"], family_group=e.family_group, kind="correct", target_type="transaction", target_id=tx2.id, reason="Wrong",
                     approver_id=console.id, changes={"amount": "25"})
    assert {a.username for a in changes._assignees(c2)} == {"console"}
    _say(c2, console)
    c2.refresh_from_db()
    assert c2.status == S.DONE
    assert changes.change_dict(c2, console)["rows"]


@pytest.mark.django_db
def test_only_who_could_reverse_it_may_ask_and_not_a_viewer_or_a_child(fund, console):
    p, e, bank, cash = fund
    _confirmed(bank, cash)
    tx = _expense(p, e, bank)
    for who in ("esi", "abena", "nana"):
        with pytest.raises(PermissionDeniedError):
            _correct(p, who, "transaction", tx, {"amount": "1"})
    with pytest.raises(PermissionDeniedError):  # a manager who isn't the keeper can't touch money kofi keeps
        _correct(p, "admin", "transaction", tx, {"amount": "1"})
    with pytest.raises(ValidationPlatformError, match="Nothing to correct"):
        _correct(p, "kofi", "transaction", tx, {"amount": "200"})
    with pytest.raises(ValidationPlatformError):
        _correct(p, "kofi", "transaction", tx, {"description": "new words"})  # only figures here


@pytest.mark.django_db
def test_a_record_that_changed_after_it_was_asked_lapses(fund, console):
    p, e, bank, cash = fund
    _confirmed(bank, cash)
    tx = _expense(p, e, bank)
    c = _correct(p, "kofi", "transaction", tx, {"amount": "100"})
    fin.change_transaction(actor=p["kofi"], tx=tx, action="reverse", reason="Removed it another way")
    _say(c, p["yaw"])
    c.refresh_from_db()
    assert c.status == S.LAPSED
    assert Transaction.objects.filter(source_type="correction").count() == 0
    _assert_books_balance(e)


@pytest.mark.django_db
def test_a_closed_month_and_other_workflows_are_refused_with_what_to_do(fund, console):
    p, e, bank, cash = fund
    _confirmed(bank, cash)
    old = _expense(p, e, bank, on=TODAY - D(days=70))
    month = (TODAY - D(days=70)).replace(day=1)
    fin.close_period(actor=p["admin"], entity=e, year=month.year, month=month.month)
    with pytest.raises(ValidationPlatformError, match="closed"):
        _correct(p, "kofi", "transaction", old, {"amount": "1"})
    tx = _expense(p, e, bank)
    with pytest.raises(ValidationPlatformError, match="closed"):
        _correct(p, "kofi", "transaction", tx, {"date": str(TODAY - D(days=70))})
    paid = Transaction.objects.filter(entity=e, kind="invested").first()
    assert paid is None
    req = fin.request_money(actor=p["nana"], entity=e, amount="50", description="Fees")
    fin.decide_request(actor=p["yaw"], req=req, decision="approve")
    fin.release_request(actor=p["kofi"], req=req, reference="MoMo 1")
    from_payment = Transaction.objects.filter(entity=e, source_type="payment").first()
    assert from_payment is not None
    with pytest.raises(ValidationPlatformError, match="Correct it there"):
        _correct(p, "kofi", "transaction", from_payment, {"amount": "10"})


@pytest.mark.django_db
def test_an_opening_balance_can_be_corrected(fund, console):
    p, e, bank, cash = fund
    _confirmed(bank, cash)
    ob = Transaction.objects.get(account=bank, kind="opening_balance")
    c = changes.ask(actor=p["kofi"], family_group=e.family_group, kind="correct", target_type="opening_balance", target_id=ob.id, reason="Miscounted",
                    approver_id=p["yaw"].id, changes={"amount": "5500"})
    assert c.before == {"amount": "5000.00"} and c.after == {"amount": "5500.00"}
    _say(c, p["yaw"])
    assert ledger.native_balance(bank) == Decimal("5500")
    ob.refresh_from_db()
    assert ob.status == "reversed"
    assert Transaction.objects.filter(account=bank, kind="opening_balance", status="settled").count() == 1
    _assert_books_balance(e)


def _investments(e):
    return ledger.balances(e, as_of=TODAY + D(days=1)).get(ledger.system_account(e, "investments").id, Decimal("0"))


@pytest.mark.django_db
def test_an_investments_first_entry_is_corrected_and_everything_that_follows_from_it(fund, console):
    p, e, bank, cash = fund
    _confirmed(bank, cash)
    fin.grant_access(account=p["admin"], entity=e, grantee=p["kofi"], level="manage")
    inv = _bill(p, e, bank)
    old_total = inv.expected_total
    assert ledger.native_balance(bank) == Decimal("4000")
    c = changes.ask(actor=p["kofi"], family_group=e.family_group, kind="correct", target_type="investment", target_id=inv.id, reason="Wrong amount",
                    approver_id=p["yaw"].id, changes={"amount": "1200", "date": str(TODAY - D(days=35))})
    assert set(c.after) >= {"amount", "date", "expected_total"}
    rows = {r["key"]: r for r in changes.change_dict(c, p["yaw"])["rows"]}
    assert rows["amount"]["after"] == "GHS 1,200.00" and rows["expected_total"]["before"] != rows["expected_total"]["after"]
    _say(c, p["yaw"])
    c.refresh_from_db()
    assert c.status == S.DONE, c.note
    inv = Investment.objects.get(id=inv.id)
    assert inv.amount_invested == inv.capital == inv.capital_base == Decimal("1200")
    assert inv.invested_on == TODAY - D(days=35) and inv.expected_total > old_total
    assert ledger.native_balance(bank) == Decimal("3800") and _investments(e) == Decimal("1200")
    live = [a for a in inv_s._live(inv)]
    assert len(live) == 1 and live[0].kind == "invested" and live[0].amount == Decimal("1200")
    assert inv.activity.filter(kind="reversal").count() == 1
    _assert_books_balance(e)
    assert inv_s.standing(inv)  # still reads fine


@pytest.mark.django_db
def test_an_investment_with_later_records_must_have_them_undone_first_and_account_and_currency_follow(fund, console):
    p, e, bank, cash = fund
    _confirmed(bank, cash)
    fin.grant_access(account=p["admin"], entity=e, grantee=p["kofi"], level="manage")
    inv = _bill(p, e, bank)
    top = inv_s.record(actor=p["kofi"], inv=inv, kind="top_up", data={"amount": "100", "account_id": str(bank.id), "date": str(TODAY)})
    with pytest.raises(ValidationPlatformError, match="Undo those records first"):
        _correct(p, "kofi", "investment", inv, {"amount": "900"})
    inv_s.record(actor=p["kofi"], inv=inv, kind="reversal", data={"activity_id": str(top.id), "note": "Wrong"})
    c = _correct(p, "kofi", "investment", inv, {"paid_from_id": str(cash.id)})
    assert c.after["paid_from"] == "Cash box"
    _say(c, p["yaw"])
    c.refresh_from_db()
    assert c.status == S.DONE
    assert ledger.native_balance(bank) == Decimal("5000") and ledger.native_balance(cash) == Decimal("-700")
    inv = Investment.objects.get(id=inv.id)
    assert inv.paid_from_id == cash.id and inv.capital == Decimal("1000")
    _assert_books_balance(e)


@pytest.mark.django_db
def test_an_approver_who_left_cannot_finish_a_correction(fund, console):
    from apps.departments.families.models import FamilyMembership

    p, e, bank, cash = fund
    _confirmed(bank, cash)
    tx = _expense(p, e, bank)
    c = _correct(p, "kofi", "transaction", tx, {"amount": "100"})
    FamilyMembership.objects.filter(person=p["yaw"].person).update(status=FamilyMembership.MembershipStatus.INACTIVE)
    _say(c, p["yaw"])
    c.refresh_from_db()
    assert c.status == S.LAPSED and Transaction.objects.filter(source_type="correction").count() == 0


@pytest.mark.django_db
def test_a_transfer_can_be_moved_to_other_accounts_and_the_books_follow(fund, console):
    p, e, bank, cash = fund
    _confirmed(bank, cash)
    other = fin.add_account(actor=p["admin"], entity=e, name="Second bank", currency="GHS")
    _confirmed(other)
    tx = fin.record_transaction(actor=p["kofi"], entity=e, kind="transfer", amount="100", date=TODAY - D(days=2), description="Banked",
                                account_id=cash.id, to_account_id=bank.id)
    b0, c0 = ledger.native_balance(bank), ledger.native_balance(cash)
    c = _correct(p, "kofi", "transaction", tx, {"to_account_id": str(other.id), "amount": "80"})
    rows = {r["key"]: r for r in changes.change_dict(c, p["yaw"])["rows"]}
    assert rows["to_account"]["after"] == "Second bank" and rows["amount"]["after"] == "GHS 80.00"
    _say(c, p["yaw"])
    c.refresh_from_db()
    assert c.status == S.DONE, c.note
    assert ledger.native_balance(bank) == b0 - Decimal("100") and ledger.native_balance(other) == Decimal("80")
    assert ledger.native_balance(cash) == c0 + Decimal("100") - Decimal("80")
    _assert_books_balance(e)
    with pytest.raises(ValidationPlatformError, match="two different accounts"):
        new = Transaction.objects.get(source_type="correction", source_id=str(tx.id))
        _correct(p, "kofi", "transaction", new, {"to_account_id": str(cash.id)})


@pytest.mark.django_db
def test_a_contribution_payment_is_corrected_and_the_amount_owed_follows_and_a_loan_repayment_is_refused(fund, console):
    from apps.departments.finance.models import ContributionDue

    p, e, bank, cash = fund
    _confirmed(bank, cash)
    plan = fin.create_plan(actor=p["admin"], entity=e, name="Monthly dues", amount="50", frequency="monthly", starts_on=TODAY.replace(day=1),
                           contributors=[p["nana"].person], authority="Family assembly")
    due = plan.dues.filter(contributor=p["nana"].person).order_by("due_on").first()
    tx = fin.pay_due(actor=p["kofi"], due=due, amount="20", account_id=bank.id)
    b0 = ledger.native_balance(bank)
    with pytest.raises(ValidationPlatformError, match="more than is owed"):
        _correct(p, "kofi", "transaction", tx, {"amount": "80"})
    c = _correct(p, "kofi", "transaction", tx, {"amount": "30"})
    _say(c, p["yaw"])
    c.refresh_from_db()
    assert c.status == S.DONE, c.note
    due = ContributionDue.objects.get(id=due.id)
    assert due.amount_paid == Decimal("30") and due.status == "partially_paid"
    assert ledger.native_balance(bank) == b0 + Decimal("10")
    _assert_books_balance(e)
    tx.refresh_from_db()
    assert tx.status == "reversed"
    # A loan repayment is left out, with the reason
    loan = Transaction.objects.filter(entity=e).first()
    loan.kind, loan.source_type = "loan_repayment", "loan"
    loan.save(update_fields=["kind", "source_type"])
    with pytest.raises(ValidationPlatformError, match="interest on what follows"):
        _correct(p, "kofi", "transaction", loan, {"amount": "1"})


@pytest.mark.django_db
def test_correcting_the_amount_keeps_typed_figures_and_rescales_shares(fund, console):
    p, e, bank, cash = fund
    _confirmed(bank, cash)
    fin.grant_access(account=p["admin"], entity=e, grantee=p["kofi"], level="manage")
    inv = _bill(p, e, bank, expected_total="1100", investors=[{"person_id": str(p["nana"].person_id), "amount": "600"}, {"person_id": str(p["esi"].person_id), "amount": "400"}])
    assert inv.typed_total == Decimal("1100.00")
    c = changes.ask(actor=p["kofi"], family_group=e.family_group, kind="correct", target_type="investment", target_id=inv.id, reason="Wrong amount",
                    approver_id=p["yaw"].id, changes={"amount": "2000"})
    assert Decimal(c.after["expected_total"]) > Decimal("2100")  # moved by the difference and its own interest, not recomputed
    _say(c, p["yaw"])
    inv = Investment.objects.get(id=inv.id)
    assert inv.typed_total is not None and inv.expected_total > Decimal("2100")
    assert sorted(i.amount for i in inv.investors.all()) == [Decimal("800.00"), Decimal("1200.00")]


@pytest.mark.django_db
def test_correcting_the_date_moves_a_maturity_worked_out_from_its_term_and_shows_what_changes(fund, console):
    p, e, bank, cash = fund
    _confirmed(bank, cash)
    fin.grant_access(account=p["admin"], entity=e, grantee=p["kofi"], level="manage")
    inv = _bill(p, e, bank, maturity_on="", term_days=182)
    old_maturity = inv.maturity_on
    assert old_maturity == inv.invested_on + D(days=182)
    c = changes.ask(actor=p["kofi"], family_group=e.family_group, kind="correct", target_type="investment", target_id=inv.id, reason="Wrong date",
                    approver_id=p["yaw"].id, changes={"date": str(TODAY - D(days=35))})
    assert c.after["maturity_on"] == str(TODAY - D(days=35) + D(days=182))
    assert "maturity_on" in c.after
    labels = [r["label"] for r in changes.change_dict(c, p["yaw"])["rows"]]
    assert "Maturity date" in labels
    _say(c, p["yaw"])
    inv = Investment.objects.get(id=inv.id)
    assert inv.maturity_on == TODAY - D(days=35) + D(days=182) and inv.term_days == 182
    typed = _bill(p, e, bank, name="typed date", maturity_on=str(TODAY + D(days=200)))
    c2 = changes.ask(actor=p["kofi"], family_group=e.family_group, kind="correct", target_type="investment", target_id=typed.id, reason="Wrong date",
                     approver_id=p["yaw"].id, changes={"date": str(TODAY - D(days=35))})
    assert "maturity_on" not in c2.after


@pytest.mark.django_db
def test_correcting_the_amount_of_something_with_no_interest_schedule_moves_its_forecast_too(fund, console):
    p, e, bank, cash = fund
    _confirmed(bank, cash)
    fin.grant_access(account=p["admin"], entity=e, grantee=p["kofi"], level="manage")
    shares = dict(name="Shares", kind="shares", return_kind="percent_total", return_value="10", maturity_on=str(TODAY + D(days=152)))
    worked_out = _bill(p, e, bank, **shares)
    typed = _bill(p, e, bank, **{**shares, "expected_total": "1300"})
    assert worked_out.expected_total == Decimal("1100.00")
    for inv, after in ((worked_out, "2200.00"), (typed, "2300.00")):
        c = _correct(p, "kofi", "investment", inv, {"amount": "2000"})
        assert "expected_total" in c.after  # the approver sees it
        _say(c, p["yaw"])
        inv.refresh_from_db()
        assert inv.expected_total == Decimal(after)


@pytest.mark.django_db
def test_a_same_currency_transfer_never_shows_an_amount_received_of_none(fund, console):
    p, e, bank, cash = fund
    _confirmed(bank, cash)
    tx = fin.record_transaction(actor=p["kofi"], entity=e, kind="transfer", amount="400", date=TODAY, account_id=str(bank.id), to_account_id=str(cash.id),
                                description="To the box")
    Transaction.objects.filter(id=tx.id).update(to_amount=Decimal("400"))
    c = _correct(p, "kofi", "transaction", Transaction.objects.get(id=tx.id), {"amount": "300"})
    assert [r["key"] for r in changes.change_dict(c, p["yaw"])["rows"]] == ["amount"]


@pytest.mark.django_db
def test_whoever_cannot_ask_is_told_who_can(fund, console):
    p, e, bank, cash = fund
    with pytest.raises(ValidationPlatformError, match="keeps this account, so they ask"):
        changes.preview(p["admin"], e.family_group, "delete", "account", bank.id)


@pytest.mark.django_db
@pytest.mark.parametrize("how", ["paid from outside the books", "corrected first"])
def test_an_investment_with_only_its_first_entry_can_always_be_deleted(fund, console, how):
    p, e, bank, cash = fund
    _confirmed(bank, cash)
    before = ledger.native_balance(bank)
    inv = _bill(p, e, bank, **({"paid_from_id": None} if how != "corrected first" else {}))
    if how == "corrected first":
        c = _correct(p, "kofi", "investment", inv, {"amount": "900"})
        _say(c, p["yaw"])
        assert Investment.objects.get(id=inv.id).amount_invested == Decimal("900")
    c = changes.ask(actor=p["kofi"], family_group=e.family_group, kind="delete", target_type="investment", target_id=inv.id, reason="Twice", approver_id=p["yaw"].id)
    _say(c, p["yaw"]), _say(c, console)
    c.refresh_from_db()
    assert c.status == "done" and not Investment.objects.filter(id=inv.id).exists()
    assert ledger.native_balance(bank) == before and _investments(e) == 0
    _assert_books_balance(e)


@pytest.mark.django_db
def test_an_answered_request_leaves_the_list_after_a_week_and_a_waiting_one_stays(fund, console):
    p, e, bank, cash = fund
    _confirmed(bank, cash)
    old, waiting = _bill(p, e, bank), _bill(p, e, bank, name="Other")
    c = _correct(p, "kofi", "investment", old, {"amount": "900"})
    _say(c, p["yaw"])
    w = _correct(p, "kofi", "investment", waiting, {"amount": "800"})
    assert {x.id for x in changes.mine(p["kofi"], e.family_group)} == {c.id, w.id}
    FinanceChange.objects.filter(id=c.id).update(closed_at=timezone.now() - D(days=8))
    assert {x.id for x in changes.mine(p["kofi"], e.family_group)} == {w.id}


@pytest.mark.django_db
def test_a_keeper_who_does_not_manage_the_book_can_ask_to_correct_their_own_account_only(fund, console):
    p, e, bank, cash = fund
    _confirmed(bank, cash)
    fin.grant_access(account=p["admin"], entity=e, grantee=p["nana"], level="view")
    type(cash).objects.filter(pk=cash.pk).update(keeper=p["nana"])
    cash.refresh_from_db()
    mine, other = (Transaction(entity=e, kind="opening_balance", status="settled", date=TODAY, amount=Decimal("5"), account=a) for a in (cash, bank))
    changes.may_ask(p["nana"], e, "opening_balance", mine)
    with pytest.raises(PermissionDeniedError):
        changes.may_ask(p["nana"], e, "opening_balance", other)  # someone else keeps that one
    with pytest.raises(PermissionDeniedError):
        changes.may_ask(p["nana"], e, "account", cash)  # deleting still needs manage access
