"""Investments: problems found in review, kept fixed."""

import datetime
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.departments.finance import investments as inv_s
from apps.departments.finance import ledger
from apps.departments.finance import services as fin
from apps.departments.finance.models import ExchangeRate, Investment
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

from .test_finance_phase2 import _assert_books_balance
from .test_finance_requests import fund  # noqa: F401
from .test_investments import _investment_balance, _tbill

TODAY = timezone.localdate()
D = datetime.timedelta


@pytest.mark.django_db
def test_records_are_reversed_newest_first(fund):
    p, e, bank, _ = fund
    inv = _tbill(p, e, bank)
    out = inv_s.record(actor=p["kofi"], inv=inv, kind="withdrawal", data={"amount": "400", "account_id": str(bank.id), "date": str(TODAY - D(days=1))})
    matured = inv_s.record(actor=p["kofi"], inv=inv, kind="matured", data={"amount": "700", "account_id": str(bank.id), "date": str(TODAY)})
    with pytest.raises(ValidationPlatformError, match="newest first"):
        inv_s.record(actor=p["kofi"], inv=inv, kind="reversal", data={"activity_id": str(out.id), "note": "Wrong amount"})
    inv_s.record(actor=p["kofi"], inv=inv, kind="reversal", data={"activity_id": str(matured.id), "note": "Not matured yet"})
    inv_s.record(actor=p["kofi"], inv=inv, kind="reversal", data={"activity_id": str(out.id), "note": "Wrong amount"})
    inv.refresh_from_db()
    assert inv.status == "active" and inv.capital == Decimal("1000") and inv.capital_base == Decimal("1000")
    assert _investment_balance(e) == Decimal("1000")
    _assert_books_balance(e)


@pytest.mark.django_db
def test_foreign_currency_capital_leaves_at_the_rate_it_came_in(fund, family_group):
    p, e, bank, _ = fund
    usd = fin.add_account(actor=p["admin"], entity=e, name="Dollar account", currency="USD", keeper=p["kofi"])
    ExchangeRate.objects.create(family_group=family_group, from_currency="USD", to_currency="GHS", rate=Decimal("10"), as_of=TODAY - D(days=30))
    fin.set_opening_balance(actor=p["admin"], fin_account=usd, amount="500", date=TODAY - D(days=30))
    inv = _tbill(p, e, usd, invested_on=str(TODAY - D(days=20)), amount="100")
    assert inv.capital_base == Decimal("1000.00")
    ExchangeRate.objects.create(family_group=family_group, from_currency="USD", to_currency="GHS", rate=Decimal("12"), as_of=TODAY - D(days=1))
    inv_s.record(actor=p["kofi"], inv=inv, kind="matured", data={"amount": "100", "account_id": str(usd.id), "date": str(TODAY)})
    assert _investment_balance(e) == Decimal("0")  # the whole 1000 base cost is released
    income = ledger.balances(e, as_of=TODAY).get(ledger.system_account(e, "investment_income").id)
    assert income == Decimal("200.00")  # exchange gain: 100 USD came back worth 1200
    _assert_books_balance(e)


@pytest.mark.django_db
def test_under_18s_are_told_without_amounts(fund):
    p, e, bank, cash = fund
    inv = _tbill(p, e, bank, investors=("abena",), maturity_on=str(TODAY + D(days=7)))
    kid = list(Notification.objects.filter(recipient=p["abena"]).values_list("title", "body"))
    assert kid and not any("1000" in (t + b) or "GHS" in (t + b) for t, b in kid)
    inv_s.record(actor=p["kofi"], inv=inv, kind="payout", data={"amount": "40", "account_id": str(cash.id)})
    inv_s.send_alerts(TODAY)
    kid = list(Notification.objects.filter(recipient=p["abena"]).values_list("title", "body"))
    assert not any("GHS" in (t + b) or "40" in (t + b) for t, b in kid)
    assert Notification.objects.filter(recipient=p["kofi"], title__contains="matures").exists()


@pytest.mark.django_db
def test_completing_details_keeps_investors_amounts(fund):
    p, e, bank, _ = fund
    inv = _tbill(p, e, bank, investors=("nana", "esi"))
    inv_s.update_investment(actor=p["kofi"], inv=inv, data={"investors": [{"person_id": str(p["nana"].person_id), "amount": "600"},
                                                                          {"person_id": str(p["esi"].person_id), "amount": "400"}]})
    inv_s.update_investment(actor=p["kofi"], inv=inv, data={"notes": "Agreement signed",
                                                            "investors": [{"person_id": str(p["nana"].person_id)}, {"person_id": str(p["esi"].person_id)}]})
    assert sorted(inv.investors.values_list("amount", flat=True)) == [Decimal("400"), Decimal("600")]


@pytest.mark.django_db
def test_roll_over_with_any_new_details(fund):
    p, e, bank, _ = fund
    inv = _tbill(p, e, bank, network="Bitcoin")
    with pytest.raises(ValidationPlatformError):
        inv_s.record(actor=p["kofi"], inv=inv, kind="rolled_over", data={"amount": "1100", "date": str(TODAY), "new": "oops"})
    act = inv_s.record(actor=p["kofi"], inv=inv, kind="rolled_over", data={
        "amount": "1100", "date": str(TODAY), "new": {"network": "Tron", "maturity_on": str(TODAY + D(days=91))}})
    assert act.rolled_into.network == "Tron" and act.rolled_into.capital_base == Decimal("1100.00")
    _assert_books_balance(e)


@pytest.mark.django_db
def test_a_closed_investment_is_worth_nothing_more(fund):
    p, e, bank, _ = fund
    inv = _tbill(p, e, bank)
    inv_s.record(actor=p["kofi"], inv=inv, kind="valuation", data={"amount": "1100"})
    inv_s.record(actor=p["kofi"], inv=inv, kind="matured", data={"amount": "1100", "account_id": str(bank.id)})
    inv.refresh_from_db()
    assert inv_s.standing(inv)["worth"] == 0
    with pytest.raises(ValidationPlatformError, match="closed"):
        inv_s.record(actor=p["kofi"], inv=inv, kind="valuation", data={"amount": "1"})
    a = inv_s.analysis(p["kofi"], e.family_group, [inv])
    assert a["performance"]["gained"] == "100.00"


@pytest.mark.django_db
def test_write_offs_are_an_approvers_both_ways(fund):
    p, e, bank, _ = fund
    inv = _tbill(p, e, bank)
    act = inv_s.record(actor=p["yaw"], inv=inv, kind="written_off", data={"note": "The platform collapsed"})  # approver, not a keeper
    with pytest.raises(PermissionDeniedError):
        inv_s.record(actor=p["kofi"], inv=inv, kind="reversal", data={"activity_id": str(act.id), "note": "It came back"})
    inv_s.record(actor=p["yaw"], inv=inv, kind="reversal", data={"activity_id": str(act.id), "note": "It came back"})
    inv.refresh_from_db()
    assert inv.status == "active" and inv.capital == Decimal("1000")
    _assert_books_balance(e)


@pytest.mark.django_db
def test_a_tagged_investor_doesnt_see_the_funds_account_names(fund):
    p, e, bank, _ = fund
    inv = _tbill(p, e, bank)
    d = inv_s.detail(inv, inv_s.rights(p["nana"], inv), p["nana"])
    assert d["paid_from"] is None and all(a["account"] is None for a in d["activity"])
    assert inv_s.detail(inv, inv_s.rights(p["kofi"], inv), p["kofi"])["paid_from"] == "Bank"
