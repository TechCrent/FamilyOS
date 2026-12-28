"""Debts between people: adding, agreeing, repaying, forgiving, changing, disputing, reminders. Part B of docs/plans/debts-and-area-money.md."""

import datetime
from decimal import Decimal

import pytest

from apps.departments.finance import debts as d
from apps.departments.finance import debts_money as money
from apps.departments.finance import debts_remind, debts_view
from apps.departments.finance.models_debts import DebtRepayment, PersonDebt
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

from .debts_helpers import DAY, TODAY, folks  # noqa: F401

S, R = PersonDebt.Status, DebtRepayment.Status


def lend(p, fg, amount="100", who="ama", to="kofi", **kw):
    """`who` lent `to` money; it still waits for `to`'s yes."""
    return d.add_debt(actor=p[who], family_group=fg, direction="lent", person_id=str(p[to].person_id), amount=amount, currency="GHS",
                      reason="School fees", **kw)


def agreed(p, fg, amount="100", **kw):
    debt = lend(p, fg, amount, **kw)
    return d.answer(actor=p["kofi"], family_group=fg, debt_id=debt.id, accept=True)


def totals(p, fg, who):
    o = debts_view.overview(p[who], fg)
    return {t["currency"]: Decimal(t["total"]) for t in o["owe"]}, {t["currency"]: Decimal(t["total"]) for t in o["owed"]}


@pytest.mark.django_db
def test_a_debt_counts_only_once_the_other_person_agrees(folks, family_group):
    debt = lend(folks, family_group)
    assert debt.status == S.WAITING
    assert totals(folks, family_group, "ama") == ({}, {})
    n = Notification.objects.get(recipient=folks["kofi"], source_object_id=str(debt.id))
    assert n.locked_preview == d.ASK_PREVIEW and "100" not in n.locked_preview and "Ama" not in n.locked_preview
    with pytest.raises(ValidationPlatformError):  # the one who added it can't answer for the other
        d.answer(actor=folks["ama"], family_group=family_group, debt_id=debt.id, accept=True)
    d.answer(actor=folks["kofi"], family_group=family_group, debt_id=debt.id, accept=True)
    assert totals(folks, family_group, "ama") == ({}, {"GHS": Decimal("100")})
    assert totals(folks, family_group, "kofi") == ({"GHS": Decimal("100")}, {})


@pytest.mark.django_db
def test_a_no_needs_a_reason_and_the_adder_can_change_it_and_ask_again_or_withdraw(folks, family_group):
    debt = lend(folks, family_group)
    with pytest.raises(ValidationPlatformError):
        d.answer(actor=folks["kofi"], family_group=family_group, debt_id=debt.id, accept=False)
    d.answer(actor=folks["kofi"], family_group=family_group, debt_id=debt.id, accept=False, reason="It was 80")
    debt.refresh_from_db()
    assert debt.status == S.DECLINED and debt.decline_reason == "It was 80"
    with pytest.raises(ValidationPlatformError):
        d.change_before_yes(actor=folks["kofi"], family_group=family_group, debt_id=debt.id, amount="80")  # not theirs to edit
    d.change_before_yes(actor=folks["ama"], family_group=family_group, debt_id=debt.id, amount="80")
    debt.refresh_from_db()
    assert debt.status == S.WAITING and debt.amount == Decimal("80.00") and debt.decline_reason == ""
    d.withdraw(actor=folks["ama"], family_group=family_group, debt_id=debt.id)
    debt.refresh_from_db()
    assert debt.status == S.WITHDRAWN
    with pytest.raises(ValidationPlatformError):
        d.answer(actor=folks["kofi"], family_group=family_group, debt_id=debt.id, accept=True)


@pytest.mark.django_db
def test_the_borrowers_payment_waits_for_the_lender_and_never_exceeds_what_is_left(folks, family_group):
    debt = agreed(folks, family_group, "100")
    a = money.repay(actor=folks["kofi"], family_group=family_group, debt_id=debt.id, amount="60")
    assert a.status == R.WAITING and d.left(debt) == Decimal("100.00") and d.room(debt) == Decimal("40.00")
    with pytest.raises(ValidationPlatformError):  # a second waiting one can't push it past what is left
        money.repay(actor=folks["kofi"], family_group=family_group, debt_id=debt.id, amount="50")
    money.repay(actor=folks["kofi"], family_group=family_group, debt_id=debt.id, amount="40")
    with pytest.raises(ValidationPlatformError):
        money.answer_repayment(actor=folks["ama"], family_group=family_group, debt_id=debt.id, repayment_id=a.id, accept=False)  # a reason
    with pytest.raises(ValidationPlatformError):  # the borrower can't confirm their own
        money.answer_repayment(actor=folks["kofi"], family_group=family_group, debt_id=debt.id, repayment_id=a.id, accept=True)
    money.answer_repayment(actor=folks["ama"], family_group=family_group, debt_id=debt.id, repayment_id=a.id, accept=True)
    assert d.left(debt) == Decimal("40.00")
    last = debt.repayments.get(amount=Decimal("40.00"))
    money.answer_repayment(actor=folks["ama"], family_group=family_group, debt_id=debt.id, repayment_id=last.id, accept=False,
                           reason="Not received")
    assert d.left(debt) == Decimal("40.00") and d.room(debt) == Decimal("40.00")  # a refused one frees the room again
    money.repay(actor=folks["ama"], family_group=family_group, debt_id=debt.id, amount="40")  # the lender's own counts at once
    debt.refresh_from_db()
    assert d.left(debt) == 0 and debt.status == S.SETTLED
    assert Notification.objects.filter(recipient=folks["kofi"], source_object_id=str(debt.id), title__contains="recorded").exists()
    with pytest.raises(ValidationPlatformError):
        money.repay(actor=folks["ama"], family_group=family_group, debt_id=debt.id, amount="1")


@pytest.mark.django_db
def test_forgiving_part_or_all(folks, family_group):
    debt = agreed(folks, family_group, "100")
    with pytest.raises(ValidationPlatformError):
        money.forgive(actor=folks["kofi"], family_group=family_group, debt_id=debt.id, amount="10")  # only the lender
    money.forgive(actor=folks["ama"], family_group=family_group, debt_id=debt.id, amount="30")
    assert d.left(debt) == Decimal("70.00")
    money.repay(actor=folks["kofi"], family_group=family_group, debt_id=debt.id, amount="20")
    with pytest.raises(ValidationPlatformError):  # 20 is waiting, so only 50 can still be let go
        money.forgive(actor=folks["ama"], family_group=family_group, debt_id=debt.id, amount="60")
    money.forgive(actor=folks["ama"], family_group=family_group, debt_id=debt.id, amount="50")
    row = debt.repayments.get(status=R.WAITING)
    money.answer_repayment(actor=folks["ama"], family_group=family_group, debt_id=debt.id, repayment_id=row.id, accept=True)
    debt.refresh_from_db()
    assert debt.status == S.SETTLED
    again = agreed(folks, family_group, "10", client_key="k2")
    money.forgive(actor=folks["ama"], family_group=family_group, debt_id=again.id)
    again.refresh_from_db()
    assert again.status == S.FORGIVEN and d.left(again) == 0


@pytest.mark.django_db
def test_changes_need_the_other_persons_yes_and_never_go_below_what_is_paid(folks, family_group):
    debt = agreed(folks, family_group, "100")
    money.repay(actor=folks["ama"], family_group=family_group, debt_id=debt.id, amount="30")
    with pytest.raises(ValidationPlatformError):
        d.propose_change(actor=folks["ama"], family_group=family_group, debt_id=debt.id, amount="20")
    d.propose_change(actor=folks["ama"], family_group=family_group, debt_id=debt.id, amount="90", why="Miscounted")
    debt.refresh_from_db()
    assert debt.amount == Decimal("100.00")  # nothing changes until they say yes
    change = debt.changes.get()
    with pytest.raises(ValidationPlatformError):  # no second one meanwhile
        d.propose_change(actor=folks["ama"], family_group=family_group, debt_id=debt.id, amount="95")
    with pytest.raises(ValidationPlatformError):  # the asker can't say yes to their own
        d.answer_change(actor=folks["ama"], family_group=family_group, debt_id=debt.id, change_id=change.id, accept=True)
    d.answer_change(actor=folks["kofi"], family_group=family_group, debt_id=debt.id, change_id=change.id, accept=True)
    debt.refresh_from_db()
    assert debt.amount == Decimal("90.00") and d.left(debt) == Decimal("60.00")


@pytest.mark.django_db
def test_a_dispute_stays_in_the_totals_until_both_close_it(folks, family_group):
    debt = agreed(folks, family_group, "100")
    d.dispute(actor=folks["kofi"], family_group=family_group, debt_id=debt.id, reason="I paid part in cash")
    assert totals(folks, family_group, "ama")[1] == {"GHS": Decimal("100")}
    shown = [x for x in debts_view.overview(folks["ama"], family_group)["debts"] if x["id"] == str(debt.id)][0]
    assert shown["dispute"]["reason"] == "I paid part in cash"
    d.close_dispute(actor=folks["ama"], family_group=family_group, debt_id=debt.id)
    debt.refresh_from_db()
    assert debt.disputed_at is not None
    d.close_dispute(actor=folks["kofi"], family_group=family_group, debt_id=debt.id)
    debt.refresh_from_db()
    assert debt.disputed_at is None


@pytest.mark.django_db
def test_repeated_clicks_do_nothing_twice(folks, family_group):
    one = lend(folks, family_group, client_key="same")
    two = lend(folks, family_group, client_key="same")
    assert one.id == two.id and PersonDebt.objects.count() == 1
    assert Notification.objects.filter(recipient=folks["kofi"], source_object_id=str(one.id)).count() == 1
    d.answer(actor=folks["kofi"], family_group=family_group, debt_id=one.id, accept=True)
    r1 = money.repay(actor=folks["ama"], family_group=family_group, debt_id=one.id, amount="70", client_key="pay-1")
    r2 = money.repay(actor=folks["ama"], family_group=family_group, debt_id=one.id, amount="70", client_key="pay-1")
    assert r1.id == r2.id and d.left(one) == Decimal("30.00")
    with pytest.raises(ValidationPlatformError):  # without a key a second 70 is simply too much
        money.repay(actor=folks["ama"], family_group=family_group, debt_id=one.id, amount="70")
    with pytest.raises(ValidationPlatformError):  # answering twice
        d.answer(actor=folks["kofi"], family_group=family_group, debt_id=one.id, accept=True)


@pytest.mark.django_db
def test_children_and_circle_people_cannot_add_or_be_named(folks, family_group):
    with pytest.raises(ValidationPlatformError):
        lend(folks, family_group, who="abena")
    with pytest.raises(ValidationPlatformError):
        lend(folks, family_group, to="abena")
    with pytest.raises(ValidationPlatformError):
        lend(folks, family_group, who="zed")
    with pytest.raises(ValidationPlatformError):
        lend(folks, family_group, to="zed")
    with pytest.raises(ValidationPlatformError):
        lend(folks, family_group, to="ama")  # yourself
    assert debts_view.overview(folks["abena"], family_group) == {"allowed": False, "owe": [], "owed": [], "people": [], "debts": []}


@pytest.mark.django_db
def test_a_debt_with_someone_outside_the_family_is_private_and_needs_no_answer(folks, family_group):
    debt = d.add_debt(actor=folks["ama"], family_group=family_group, direction="borrowed", outside_name="Uncle Joe", amount="50",
                      currency="GHS", reason="Bus fare")
    assert debt.status == S.AGREED and not Notification.objects.exists()
    assert totals(folks, family_group, "ama") == ({"GHS": Decimal("50")}, {})
    r = money.repay(actor=folks["ama"], family_group=family_group, debt_id=debt.id, amount="50")
    assert r.status == R.CONFIRMED
    debt.refresh_from_db()
    assert debt.status == S.SETTLED and not Notification.objects.exists()
    other = d.add_debt(actor=folks["ama"], family_group=family_group, direction="lent", outside_name="Joe", amount="5", currency="GHS", reason="x")
    d.propose_change(actor=folks["ama"], family_group=family_group, debt_id=other.id, amount="6")  # nobody to ask: it applies
    other.refresh_from_db()
    assert other.amount == Decimal("6.00")


@pytest.mark.django_db
def test_totals_are_per_currency_and_net_per_person(folks, family_group):
    agreed(folks, family_group, "100")
    usd = d.add_debt(actor=folks["kofi"], family_group=family_group, direction="lent", person_id=str(folks["ama"].person_id), amount="30",
                     currency="USD", reason="Ticket")
    d.answer(actor=folks["ama"], family_group=family_group, debt_id=usd.id, accept=True)
    back = d.add_debt(actor=folks["kofi"], family_group=family_group, direction="lent", person_id=str(folks["ama"].person_id), amount="25",
                      currency="GHS", reason="Lunch")
    d.answer(actor=folks["ama"], family_group=family_group, debt_id=back.id, accept=True)
    o = debts_view.overview(folks["ama"], family_group)
    assert {t["currency"]: t["total"] for t in o["owed"]} == {"GHS": "100.00"}
    assert {t["currency"]: t["total"] for t in o["owe"]} == {"GHS": "25.00", "USD": "30.00"}
    net = {n["currency"]: n["amount"] for n in o["people"][0]["net"]}
    assert net == {"GHS": "75.00", "USD": "-30.00"}


@pytest.mark.django_db
def test_reminders_go_to_the_borrower_three_days_before_on_the_day_and_weekly_never_twice_a_day(folks, family_group):
    due = TODAY + datetime.timedelta(days=3)
    debt = agreed(folks, family_group, "100", pay_back_by=str(due))
    assert debts_remind.send_reminders(TODAY) == 1
    assert debts_remind.send_reminders(TODAY) == 0  # not twice in a day
    assert debts_remind.send_reminders(TODAY + DAY) == 0
    assert debts_remind.send_reminders(due) == 1
    assert debts_remind.send_reminders(due + datetime.timedelta(days=3)) == 0
    assert debts_remind.send_reminders(due + datetime.timedelta(days=7)) == 1
    mine = Notification.objects.filter(recipient=folks["kofi"], source_object_id=str(debt.id), title__contains="debt to")
    assert mine.count() == 3 and not Notification.objects.filter(recipient=folks["ama"], title__contains="debt to").exists()
    money.repay(actor=folks["ama"], family_group=family_group, debt_id=debt.id, amount="100")
    assert debts_remind.send_reminders(due + datetime.timedelta(days=14)) == 0  # paid
    again = agreed(folks, family_group, "10", client_key="x")
    d.nudge(actor=folks["ama"], family_group=family_group, debt_id=again.id)
    with pytest.raises(ValidationPlatformError):
        d.nudge(actor=folks["ama"], family_group=family_group, debt_id=again.id)
    with pytest.raises(ValidationPlatformError):
        d.nudge(actor=folks["kofi"], family_group=family_group, debt_id=again.id)  # only the lender


@pytest.mark.django_db
def test_someone_who_is_not_on_it_gets_not_found_even_for_a_real_id(folks, family_group):
    debt = agreed(folks, family_group)
    for who in ("esi", "boss", "yaw"):
        with pytest.raises(PermissionDeniedError) as real:
            d.get_debt(folks[who], family_group, debt.id)
        with pytest.raises(PermissionDeniedError) as missing:
            d.get_debt(folks[who], family_group, "00000000-0000-0000-0000-000000000000")
        assert str(real.value) == str(missing.value)
