"""Expected money out: wages and other regular payments."""

import datetime
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.departments.finance import ledger, recurring
from apps.departments.finance import services as fin
from apps.departments.finance.models import PaymentDue, Transaction
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

from .test_finance_phase2 import _cat, _client
from .test_finance_requests import fund  # noqa: F401  (kofi keeps, esi second-keeps, yaw and ama approve)

S = PaymentDue.Status
TODAY = timezone.localdate()


def _wage(p, e, bank, who="kofi", **over):
    data = {"name": "Gardener's wage", "payee": "Mr Mensah", "amount": "800", "frequency": "monthly", "starts_on": str(TODAY),
            "account_id": bank.id, "category_id": _cat(e, "Food and groceries").id, **over}
    return recurring.create(actor=p[who], entity=e, **data)


def _first(plan):
    return plan.dues.order_by("due_on").first()


def _titles(account):
    return list(Notification.objects.filter(recipient=account).values_list("title", flat=True))


@pytest.mark.django_db
def test_setting_one_up_expects_it_without_moving_money(fund):
    p, e, bank, _ = fund
    due = _first(_wage(p, e, bank))
    assert due.status == S.EXPECTED and due.amount_due == 800 and due.due_on == TODAY
    assert ledger.native_balance(bank) == Decimal("5000.00")


@pytest.mark.django_db
@pytest.mark.parametrize("who", ["yaw", "nana"])
def test_only_a_keeper_or_manager_sets_one_up(fund, who):
    p, e, bank, _ = fund
    with pytest.raises(PermissionDeniedError):
        _wage(p, e, bank, who=who)


@pytest.mark.django_db
@pytest.mark.parametrize("bad", [{"name": " "}, {"payee": ""}, {"amount": "0"}, {"amount": "nope"}, {"frequency": "hourly"},
                                 {"starts_on": "soon"}, {"ends_on": str(TODAY - datetime.timedelta(days=1))}])
def test_bad_details_are_refused(fund, bad):
    p, e, bank, _ = fund
    with pytest.raises(ValidationPlatformError):
        _wage(p, e, bank, **bad)


@pytest.mark.django_db
def test_weekly_dates_run_to_the_last_date_and_repeat_runs_add_nothing(fund):
    p, e, bank, _ = fund
    plan = _wage(p, e, bank, frequency="weekly", ends_on=str(TODAY + datetime.timedelta(days=15)))
    assert [d.due_on for d in plan.dues.order_by("due_on")] == [TODAY + datetime.timedelta(days=n) for n in (0, 7, 14)]
    assert recurring.generate(plan) == 0


@pytest.mark.django_db
def test_a_month_end_wage_stays_at_the_month_end(fund):
    p, e, bank, _ = fund
    plan = _wage(p, e, bank, starts_on="2026-01-31", ends_on="2026-04-30")
    assert [str(d.due_on) for d in plan.dues.order_by("due_on")] == ["2026-01-31", "2026-02-28", "2026-03-31", "2026-04-30"]


@pytest.mark.django_db
def test_paid_records_money_out_and_waits_for_an_approver(fund):
    p, e, bank, _ = fund
    due = _first(_wage(p, e, bank))
    recurring.mark_paid(actor=p["kofi"], due=due, reference="MoMo 123")
    due.refresh_from_db()
    assert due.status == S.PAID and due.amount_paid == 800 and due.waiting
    assert ledger.native_balance(bank) == Decimal("4200.00")
    tx = Transaction.objects.get(source_type="payment_due", source_id=str(due.id))
    assert tx.kind == "expense" and tx.counterparty == "Mr Mensah" and tx.external_reference == "MoMo 123"
    assert any("Gardener's wage" in t for t in _titles(p["yaw"]))


@pytest.mark.django_db
def test_only_who_holds_the_money_marks_it(fund):
    p, e, bank, _ = fund
    due = _first(_wage(p, e, bank))
    for who in ("yaw", "nana"):
        with pytest.raises(PermissionDeniedError):
            recurring.mark_paid(actor=p[who], due=due)
        with pytest.raises(PermissionDeniedError):
            recurring.mark_not_paid(actor=p[who], due=due, reason="x")


@pytest.mark.django_db
def test_part_paid_needs_a_reason_and_the_rest_stays_payable(fund):
    p, e, bank, _ = fund
    due = _first(_wage(p, e, bank))
    with pytest.raises(ValidationPlatformError):
        recurring.mark_paid(actor=p["kofi"], due=due, amount="500")
    recurring.mark_paid(actor=p["kofi"], due=due, amount="500", reason="Rest on Friday")
    due.refresh_from_db()
    assert due.status == S.PART_PAID and due.outstanding == 300
    with pytest.raises(ValidationPlatformError):
        recurring.mark_paid(actor=p["kofi"], due=due, amount="301")
    recurring.mark_paid(actor=p["kofi"], due=due)
    due.refresh_from_db()
    assert due.status == S.PAID and ledger.native_balance(bank) == Decimal("4200.00")
    with pytest.raises(ValidationPlatformError):
        recurring.mark_paid(actor=p["kofi"], due=due)


@pytest.mark.django_db
def test_not_paid_needs_a_reason_moves_nothing_and_can_be_paid_later(fund):
    p, e, bank, _ = fund
    due = _first(_wage(p, e, bank))
    with pytest.raises(ValidationPlatformError):
        recurring.mark_not_paid(actor=p["kofi"], due=due, reason=" ")
    recurring.mark_not_paid(actor=p["kofi"], due=due, reason="He was away")
    due.refresh_from_db()
    assert due.status == S.NOT_PAID and due.reason == "He was away" and due.waiting
    assert ledger.native_balance(bank) == Decimal("5000.00")
    recurring.mark_paid(actor=p["kofi"], due=due)
    due.refresh_from_db()
    assert due.status == S.PAID


@pytest.mark.django_db
def test_it_cant_be_paid_on_a_date_that_hasnt_come(fund):
    p, e, bank, _ = fund
    due = _first(_wage(p, e, bank))
    with pytest.raises(ValidationPlatformError):
        recurring.mark_paid(actor=p["kofi"], due=due, date=str(TODAY + datetime.timedelta(days=1)))


@pytest.mark.django_db
def test_an_approver_acknowledges_once(fund):
    p, e, bank, _ = fund
    due = _first(_wage(p, e, bank))
    with pytest.raises(ValidationPlatformError):
        recurring.acknowledge(actor=p["yaw"], due=due)  # nothing has been marked yet
    recurring.mark_paid(actor=p["kofi"], due=due)
    with pytest.raises(PermissionDeniedError):
        recurring.acknowledge(actor=p["esi"], due=due)  # a keeper isn't an approver
    recurring.acknowledge(actor=p["yaw"], due=due)
    due.refresh_from_db()
    assert not due.waiting and due.acknowledged_by == p["yaw"]
    with pytest.raises(ValidationPlatformError):
        recurring.acknowledge(actor=p["ama"], due=due)


@pytest.mark.django_db
def test_nobody_acknowledges_their_own_marking(fund):
    p, e, bank, _ = fund
    due = _first(_wage(p, e, bank))
    recurring.mark_paid(actor=p["kofi"], due=due)
    PaymentDue.objects.filter(pk=due.pk).update(marked_by=p["yaw"])
    due.refresh_from_db()
    assert not recurring.actions(p["yaw"], due)["acknowledge"]
    with pytest.raises(PermissionDeniedError):
        recurring.acknowledge(actor=p["yaw"], due=due)


@pytest.mark.django_db
def test_a_concern_needs_a_reason_tells_the_keeper_and_reverses_nothing(fund):
    p, e, bank, _ = fund
    due = _first(_wage(p, e, bank))
    recurring.mark_paid(actor=p["kofi"], due=due)
    with pytest.raises(ValidationPlatformError):
        recurring.raise_concern(actor=p["yaw"], due=due, reason="")
    recurring.raise_concern(actor=p["yaw"], due=due, reason="He says he got 600")
    due.refresh_from_db()
    assert due.concern == "He says he got 600" and not due.waiting
    assert ledger.native_balance(bank) == Decimal("4200.00")
    assert any("Concern" in t for t in _titles(p["kofi"]))


@pytest.mark.django_db
def test_paying_more_waits_for_a_new_acknowledgement(fund):
    p, e, bank, _ = fund
    due = _first(_wage(p, e, bank))
    recurring.mark_paid(actor=p["kofi"], due=due, amount="500", reason="Rest on Friday")
    recurring.acknowledge(actor=p["yaw"], due=due)
    recurring.mark_paid(actor=p["kofi"], due=due)
    due.refresh_from_db()
    assert due.waiting and due.acknowledged_by is None


@pytest.mark.django_db
def test_reversing_the_entry_reopens_the_payment(fund):
    p, e, bank, _ = fund
    due = _first(_wage(p, e, bank))
    recurring.mark_paid(actor=p["kofi"], due=due)
    tx = Transaction.objects.get(source_type="payment_due", source_id=str(due.id))
    fin.change_transaction(actor=p["kofi"], tx=tx, action="reverse", reason="Wrong account")
    due.refresh_from_db()
    assert due.status == S.EXPECTED and due.amount_paid == 0 and not due.waiting
    assert ledger.native_balance(bank) == Decimal("5000.00")


@pytest.mark.django_db
def test_a_new_amount_changes_only_dates_nobody_marked(fund):
    p, e, bank, _ = fund
    plan = _wage(p, e, bank, frequency="weekly")
    paid = _first(plan)
    recurring.mark_paid(actor=p["kofi"], due=paid)
    with pytest.raises(ValidationPlatformError):
        recurring.change(actor=p["kofi"], plan=plan, changes={"amount": "900"}, reason="")
    recurring.change(actor=p["kofi"], plan=plan, changes={"amount": "900"}, reason="A raise")
    assert set(plan.dues.exclude(pk=paid.pk).values_list("amount_due", flat=True)) == {Decimal("900")}
    paid.refresh_from_db()
    assert paid.amount_due == 800


@pytest.mark.django_db
def test_stopping_keeps_what_was_marked_and_what_is_overdue(fund):
    p, e, bank, _ = fund
    plan = _wage(p, e, bank, frequency="weekly", starts_on=str(TODAY - datetime.timedelta(days=7)))
    recurring.stop(actor=p["kofi"], plan=plan, reason="He has moved away")
    plan.refresh_from_db()
    assert not plan.is_active
    assert all(d.due_on <= TODAY for d in plan.dues.all()) and plan.dues.count() == 2
    assert recurring.generate(plan) == 0


@pytest.mark.django_db
def test_reminders_go_to_the_keepers_once_a_week(fund):
    p, e, bank, _ = fund
    _wage(p, e, bank, frequency="one_time", starts_on=str(TODAY - datetime.timedelta(days=2)))
    recurring.remind()
    assert any(t.startswith("Not marked yet") for t in _titles(p["kofi"])) and not any(
        t.startswith("Not marked yet") for t in _titles(p["yaw"]))
    n = Notification.objects.count()
    recurring.remind()
    assert Notification.objects.count() == n


@pytest.mark.django_db
def test_the_daily_job_adds_dates_and_reminds_approvers_still_waited_for(fund):
    from apps.departments.finance.tasks import finance_daily_task

    p, e, bank, _ = fund
    due = _first(_wage(p, e, bank))
    recurring.mark_paid(actor=p["kofi"], due=due)
    PaymentDue.objects.filter(pk=due.pk).update(marked_at=timezone.now() - datetime.timedelta(days=8))
    assert finance_daily_task()["regular_payments"] >= 1
    assert any(t.startswith("Still to acknowledge") for t in _titles(p["yaw"]))


@pytest.mark.django_db
def test_the_book_shows_what_is_expected_out_this_month(fund):
    p, e, bank, _ = fund
    _wage(p, e, bank, frequency="one_time")
    assert fin.month_summary(e)["expected_out"] == "800.00"


@pytest.mark.django_db
def test_over_the_api_each_person_sees_only_what_they_may_do(fund):
    p, e, bank, _ = fund
    url = f"/api/v1/finance/entities/{e.id}/regular-payments/"
    made = _client("kofi", e.family_group).post(url, {"name": "Security", "payee": "Night guard", "amount": "300", "frequency": "monthly",
                                         "starts_on": str(TODAY), "account_id": str(bank.id),
                                         "category_id": str(_cat(e, "Food and groceries").id)}, format="json")
    assert made.status_code == 201, made.content
    row = _client("kofi", e.family_group).get(url).json()["dues"][0]
    assert row["actions"] == {"pay": True, "not_paid": True, "acknowledge": False}
    act = f"/api/v1/finance/payments-due/{row['id']}/"
    assert _client("yaw", e.family_group).post(act, {"action": "paid"}, format="json").status_code == 403
    assert _client("kofi", e.family_group).post(act, {"action": "paid"}, format="json").status_code == 200
    todo = _client("yaw", e.family_group).get("/api/v1/finance/payments-due/").json()
    assert [r["id"] for r in todo] == [row["id"]] and todo[0]["actions"]["acknowledge"]
    assert _client("yaw", e.family_group).post(act, {"action": "acknowledge"}, format="json").status_code == 200
    assert _client("yaw", e.family_group).get("/api/v1/finance/payments-due/").json() == []


@pytest.mark.django_db
def test_someone_outside_the_fund_sees_nothing(fund):
    p, e, bank, _ = fund
    due = _first(_wage(p, e, bank))
    other = fin.create_financial_entity(account=p["nana"], family_group=e.family_group, name="Nana's own", entity_type="person")
    mine = fin.add_account(actor=p["nana"], entity=other, name="Purse")
    hers = recurring.create(actor=p["nana"], entity=other, name="Rent", payee="Landlord", amount="100", frequency="one_time",
                            starts_on=str(TODAY), account_id=mine.id)
    assert _client("kofi", e.family_group).get(f"/api/v1/finance/entities/{other.id}/regular-payments/").status_code == 403
    assert _client("kofi", e.family_group).post(f"/api/v1/finance/payments-due/{_first(hers).id}/", {"action": "paid"}, format="json").status_code == 403
    recurring.mark_paid(actor=p["nana"], due=_first(hers))
    assert not _first(hers).waiting  # a personal book has no approvers
    assert due.status == S.EXPECTED


@pytest.mark.django_db
def test_its_notifications_open_the_fund_and_name_the_date(fund):
    p, e, bank, _ = fund
    recurring.mark_not_paid(actor=p["kofi"], due=_first(_wage(p, e, bank)), reason="He was away")
    n = Notification.objects.get(recipient=p["yaw"], title="Gardener's wage not paid")
    assert (n.source_object_type, n.source_object_id) == ("FinancialEntity", str(e.id)) and fin._day(TODAY) in n.body


@pytest.mark.django_db
def test_a_part_paid_date_is_listed_once(fund):
    p, e, bank, _ = fund
    recurring.mark_paid(actor=p["kofi"], due=_first(_wage(p, e, bank, frequency="one_time")), amount="300", reason="Rest on Friday")
    got = _client("kofi", e.family_group).get(f"/api/v1/finance/entities/{e.id}/regular-payments/").json()
    assert [len(got["dues"]), len(got["marked"])] == [1, 0]


@pytest.mark.django_db
def test_the_assistant_reads_money_going_out_only_for_people_who_may_see_it(fund):
    from types import SimpleNamespace

    from apps.platform.assistant.tools import Ctx
    from apps.platform.assistant.tools.money import payments_due

    p, e, bank, _ = fund
    _wage(p, e, bank, frequency="one_time")

    def ask(who):
        return payments_due(SimpleNamespace(deps=Ctx(account=p[who], family_group=e.family_group)))

    assert "Mr Mensah" in ask("kofi") and "800" in ask("yaw")
    assert "Mensah" not in ask("nana")


@pytest.mark.django_db
def test_each_date_of_a_regular_payment_is_its_own_source(fund):
    from types import SimpleNamespace

    from apps.platform.assistant.tools import Ctx
    from apps.platform.assistant.tools.money import payments_due

    p, e, bank, _ = fund
    _wage(p, e, bank)  # monthly: this month and next
    deps = Ctx(account=p["kofi"], family_group=e.family_group)
    payments_due(SimpleNamespace(deps=deps))
    titles = [s.title for s in deps.refs if "Gardener" in s.title]
    assert len(titles) >= 2 and len(set(titles)) == len(titles)
