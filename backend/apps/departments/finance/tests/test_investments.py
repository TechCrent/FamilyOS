"""Investments of every kind."""

import datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.departments.finance import investment_math as im
from apps.departments.finance import investments as inv_s
from apps.departments.finance import ledger
from apps.departments.finance import services as fin
from apps.departments.finance.models import Investment, InvestmentActivity, Transaction
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount
from apps.platform.notifications.models import Notification

from .test_finance_phase2 import _assert_books_balance, _client, _member
from .test_finance_requests import fund  # noqa: F401  (kofi keeps, esi second-keeps, yaw and ama approve, nana linked, abena 12)

TODAY = timezone.localdate()
D = datetime.timedelta


def _tbill(p, e, bank, who="kofi", investors=("nana",), **kw):
    data = {"name": "182-day T-bill", "kind": "tbill", "platform": "Databank", "amount": "1000", "invested_on": str(TODAY - D(days=30)),
            "paid_from_id": str(bank.id), "return_kind": "percent_year", "return_value": "26", "access": "maturity",
            "maturity_on": str(TODAY + D(days=152)), "investors": [{"person_id": str(p[n].person_id)} for n in investors]}
    data.update(kw)
    return inv_s.create_investment(actor=p[who], entity=e, data=data)


def _investment_balance(e):
    return ledger.balances(e, as_of=TODAY + D(days=1)).get(ledger.system_account(e, "investments").id, Decimal("0"))


# --- the pure rules ---------------------------------------------------------------------------


def test_payout_dates_follow_the_schedule_and_stop_at_maturity():
    first = datetime.date(2026, 1, 31)
    assert im.payout_dates(first, "monthly", until=datetime.date(2026, 4, 30)) == [
        datetime.date(2026, 1, 31), datetime.date(2026, 2, 28), datetime.date(2026, 3, 31), datetime.date(2026, 4, 30)]
    assert im.payout_dates(first, "quarterly", until=datetime.date(2027, 1, 1), end=datetime.date(2026, 8, 1)) == [
        datetime.date(2026, 1, 31), datetime.date(2026, 4, 30), datetime.date(2026, 7, 31)]
    assert im.payout_dates(first, "once", until=datetime.date(2027, 1, 1)) == [first]


def test_a_payout_settles_the_earliest_due_date_it_can():
    dues = [im.Due(datetime.date(2026, m, 1), "payout", Decimal("50")) for m in (1, 2, 3)]
    late = im.late_payouts(dues, [datetime.date(2026, 1, 3), datetime.date(2026, 2, 25)], datetime.date(2026, 3, 10))
    assert [d.date.month for d in late] == [3]
    assert im.late_payouts(dues, [], datetime.date(2026, 1, 1))[0].date == datetime.date(2026, 1, 1)


def test_first_in_first_out_cost():
    lots = [im.Lot("BTC", Decimal("1"), Decimal("100"), datetime.date(2026, 1, 1)),
            im.Lot("BTC", Decimal("1"), Decimal("300"), datetime.date(2026, 2, 1))]
    assert im.take_fifo(lots, "BTC", Decimal("1.5")) == Decimal("250.00")
    assert im.holdings(lots)["BTC"] == {"quantity": Decimal("0.5"), "cost": Decimal("150.00")}
    with pytest.raises(ValueError):
        im.take_fifo(lots, "BTC", Decimal("2"))


def test_expected_totals_and_accrual():
    start = datetime.date(2026, 1, 1)
    assert im.expected_total(amount=Decimal("1000"), return_kind="percent_year", return_value=Decimal("20"), start=start,
                             end=datetime.date(2027, 1, 1)) == Decimal("1200.00")
    assert im.expected_total(amount=Decimal("1000"), return_kind="amount", return_value=Decimal("150"), start=start, end=None) == Decimal("1150.00")
    assert im.expected_by(amount=Decimal("1000"), return_kind="percent_year", return_value=Decimal("36.5"), start=start, end=None,
                          today=start + D(days=10), payouts_due=[]) == Decimal("10.00")
    inv = SimpleNamespace(maturity_on=datetime.date(2026, 6, 1), expected_total=None, first_payout_on=None, payout_frequency="",
                          payout_amount=None, lock_in_until=datetime.date(2026, 3, 1))
    assert [d.what for d in im.due_dates(inv, until=datetime.date(2026, 12, 1))] == ["lock_in", "maturity"]
    assert im.short_address("bc1qxy2kgdygjrsqtzq2n0yrf2493p83kkfjhx0wlh") == "bc1q…0wlh"


# --- recording and the books ------------------------------------------------------------------


@pytest.mark.django_db
def test_investing_from_an_account_posts_to_the_books_and_tells_the_investor(fund):
    p, e, bank, _ = fund
    inv = _tbill(p, e, bank)
    assert inv.capital == Decimal("1000") and inv.expected_total is not None
    assert inv.confirmation == "confirmed"
    assert ledger.native_balance(bank) == Decimal("4000")
    assert _investment_balance(e) == Decimal("1000")
    assert Transaction.objects.filter(source_type="investment", kind="invested").count() == 1
    assert Notification.objects.filter(recipient=p["nana"], title__contains="tagged on").exists()
    _assert_books_balance(e)


@pytest.mark.django_db
def test_money_from_outside_the_books_and_maturity_with_a_gain(fund):
    p, e, bank, _ = fund
    inv = _tbill(p, e, bank, paid_from_id="")
    assert ledger.native_balance(bank) == Decimal("5000")
    inv_s.record(actor=p["kofi"], inv=inv, kind="matured", data={"amount": "1120", "account_id": str(bank.id), "date": str(TODAY)})
    inv.refresh_from_db()
    assert inv.status == "closed" and inv.capital == 0
    act = inv.activity.get(kind="matured")
    assert act.gain == Decimal("120") and act.capital == Decimal("1000")
    assert ledger.native_balance(bank) == Decimal("6120")
    income = ledger.balances(e, as_of=TODAY).get(ledger.system_account(e, "investment_income").id)
    assert income == Decimal("120")
    _assert_books_balance(e)


@pytest.mark.django_db
def test_payouts_top_ups_withdrawals_and_reversals(fund):
    p, e, bank, cash = fund
    inv = _tbill(p, e, bank, kind="business_stake", name="Kofi's cold store", platform="Kofi Mensah", access="payouts",
                 maturity_on="", first_payout_on=str(TODAY - D(days=20)), payout_frequency="monthly", payout_amount="50",
                 return_kind="profit_share", return_value="30")
    inv_s.record(actor=p["kofi"], inv=inv, kind="payout", data={"amount": "50", "account_id": str(cash.id), "date": str(TODAY - D(days=18))})
    inv_s.record(actor=p["kofi"], inv=inv, kind="top_up", data={"amount": "500", "account_id": str(bank.id), "date": str(TODAY - D(days=10))})
    inv.refresh_from_db()
    assert inv.amount_invested == Decimal("1500") and inv.capital == Decimal("1500")
    out = inv_s.record(actor=p["kofi"], inv=inv, kind="withdrawal",
                       data={"amount": "700", "capital": "600", "account_id": str(bank.id), "date": str(TODAY)})
    assert out.gain == Decimal("100")
    inv.refresh_from_db()
    assert inv.capital == Decimal("900") and inv.status == "active"
    inv_s.record(actor=p["kofi"], inv=inv, kind="reversal", data={"activity_id": str(out.id), "note": "Typed the wrong amount"})
    inv.refresh_from_db()
    assert inv.capital == Decimal("1500")
    assert Transaction.objects.get(id=out.transaction_id).status == "reversed"
    st = inv_s.standing(inv)
    assert st["received"] == Decimal("50") and st["late"] == []
    _assert_books_balance(e)


@pytest.mark.django_db
def test_coins_bought_and_sold_first_in_first_out(fund):
    p, e, bank, _ = fund
    inv = _tbill(p, e, bank, kind="digital_asset", name="Bitcoin", platform="Binance", access="on_request", maturity_on="",
                 return_kind="not_agreed", return_value="", asset="btc", quantity="0.01", amount="1000", network="Bitcoin",
                 address="bc1qxy2kgdygjrsqtzq2n0yrf2493p83kkfjhx0wlh", keys_kept="Recovery phrase in Ada's vault")
    inv_s.record(actor=p["kofi"], inv=inv, kind="buy", data={"asset": "BTC", "quantity": "0.01", "amount": "2000", "account_id": str(bank.id),
                                                              "date": str(TODAY - D(days=5))})
    sold = inv_s.record(actor=p["kofi"], inv=inv, kind="sell", data={"asset": "BTC", "quantity": "0.015", "amount": "2400",
                                                                     "account_id": str(bank.id), "date": str(TODAY)})
    assert sold.capital == Decimal("2000.00") and sold.gain == Decimal("400.00")  # 0.01 at 1000 + 0.005 at 1000
    with pytest.raises(ValidationPlatformError):
        inv_s.record(actor=p["kofi"], inv=inv, kind="sell", data={"asset": "BTC", "quantity": "1", "amount": "1", "account_id": str(bank.id)})
    d = inv_s.detail(inv, inv_s.rights(p["kofi"], inv), p["kofi"])
    assert d["holdings"] == [{"asset": "BTC", "quantity": "0.005", "cost": "1000.00"}]
    assert d["address"] == "bc1q…0wlh"
    _assert_books_balance(e)


@pytest.mark.django_db
def test_no_keys_or_recovery_phrases_in_finance(fund):
    p, e, bank, _ = fund
    phrase = "abandon ability able about above absent absorb abstract absurd abuse access accident"
    with pytest.raises(ValidationPlatformError, match="Vault"):
        _tbill(p, e, bank, notes=phrase)
    with pytest.raises(ValidationPlatformError, match="Vault"):
        _tbill(p, e, bank, keys_kept="e9873d79c6d87dc0fb6a5778633389f4453213303da61f20bd67fc233aa33262")
    field_names = {f.name for f in Investment._meta.get_fields()} | {f.name for f in InvestmentActivity._meta.get_fields()}
    assert not {"seed", "seed_phrase", "private_key", "password", "mnemonic"} & field_names


@pytest.mark.django_db
def test_rolling_over_closes_one_and_opens_the_next(fund):
    p, e, bank, _ = fund
    inv = _tbill(p, e, bank)
    act = inv_s.record(actor=p["kofi"], inv=inv, kind="rolled_over", data={
        "amount": "1100", "taken_out": "100", "account_id": str(bank.id), "date": str(TODAY),
        "new": {"name": "182-day T-bill (rolled)", "maturity_on": str(TODAY + D(days=182))}})
    inv.refresh_from_db()
    new = act.rolled_into
    assert inv.status == "closed" and new.capital == Decimal("1000") and new.name == "182-day T-bill (rolled)"
    assert set(new.investors.values_list("person_id", flat=True)) == {p["nana"].person_id}
    assert ledger.native_balance(bank) == Decimal("4100")
    assert _investment_balance(e) == Decimal("1000")
    _assert_books_balance(e)


@pytest.mark.django_db
def test_writing_off_a_family_investment_needs_an_approver(fund):
    p, e, bank, _ = fund
    inv = _tbill(p, e, bank)
    with pytest.raises(PermissionDeniedError):
        inv_s.record(actor=p["kofi"], inv=inv, kind="written_off", data={"note": "The platform collapsed"})
    fin.grant_access(account=p["admin"], entity=e, grantee=p["yaw"], level="manage")
    inv_s.record(actor=p["yaw"], inv=inv, kind="written_off", data={"note": "The platform collapsed"})
    inv.refresh_from_db()
    assert inv.status == "written_off" and inv.capital == 0
    _assert_books_balance(e)


# --- who sees what ----------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_tagged_investor_sees_the_investment_but_nothing_else_in_the_fund(fund, family_group):
    p, e, bank, _ = fund
    inv = _tbill(p, e, bank)
    nana = _client("nana", family_group)
    mine = nana.get("/api/v1/finance/investments/mine/", {"page": 1}).json()
    assert [r["name"] for r in mine["results"]] == ["182-day T-bill"] and mine["results"][0]["amount_invested"] == "1000.00"
    d = nana.get(f"/api/v1/finance/investments/{inv.id}/").json()
    assert d["expected_total"] and d["activity"] and d["can"]["record"] is False
    assert nana.get(f"/api/v1/finance/entities/{e.id}/transactions/").status_code == 403
    # Someone not tagged and without view sees nothing.
    other = _member("kwesi", family_group)
    assert inv_s.rights(other, inv)["see"] is False
    assert _client("kwesi", family_group).get(f"/api/v1/finance/investments/{inv.id}/").status_code == 403


@pytest.mark.django_db
def test_under_18s_see_that_it_exists_without_amounts(fund):
    p, e, bank, _ = fund
    inv = _tbill(p, e, bank, investors=("abena",))
    r = inv_s.rights(p["abena"], inv)
    assert r["see"] and not r["amounts"] and not r["confirm"]
    row = inv_s.summary(inv, r)
    assert row["amount_invested"] is None and row["next"] is None and row["return_label"] == "Percentage a year"


@pytest.mark.django_db
def test_personal_investments_stay_private(family_group, fund):
    p, e, bank, _ = fund
    mine = fin.create_financial_entity(account=p["esi"], family_group=family_group, name="Esi's money", entity_type="person",
                                       owner_person=p["esi"].person)
    acct = fin.add_account(actor=p["esi"], entity=mine, name="Esi bank", currency="GHS", opening_balance="900")
    with pytest.raises(ValidationPlatformError):
        _tbill(p, mine, acct, who="esi", investors=("nana",))
    inv = _tbill(p, mine, acct, who="esi", investors=())
    assert set(inv.investors.values_list("person_id", flat=True)) == {p["esi"].person_id}
    assert not inv_s.rights(p["kofi"], inv)["see"]


@pytest.fixture
def console(fund):
    p, *_ = fund
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1980, 1, 1))
    holder = UserAccount.objects.create_user(username="console", password="CorrectHorseBattery1!", person=person, is_staff=True,
                                             is_console_holder=True)
    ConsoleOffice.objects.create(holder=holder, steward=p["ama"].person)
    return holder


@pytest.mark.django_db
def test_the_console_records_for_a_member_who_confirms_or_disputes(fund, console):
    p, e, bank, _ = fund
    inv = _tbill(p, e, bank, who="kofi", investors=("nana",), return_kind="not_agreed", return_value="")
    inv = inv_s.update_investment(actor=console, inv=inv, data={"return_kind": "percent_year", "return_value": "25"})
    assert inv.confirmation == "unconfirmed"
    assert Notification.objects.filter(recipient=p["nana"], title__contains="The console changed", title__endswith=": expected return").exists()
    history = inv_s.history(inv, inv_s.rights(p["nana"], inv))
    assert any("Family affairs manager" in (h["by"] or "") for h in history)
    with pytest.raises(PermissionDeniedError):
        inv_s.confirm(actor=p["kofi"], inv=inv)  # not tagged
    inv = inv_s.dispute(actor=p["nana"], inv=inv, reason="It was 24%, not 25%")
    assert inv.confirmation == "disputed"
    inv = inv_s.confirm(actor=p["nana"], inv=inv)
    assert inv.confirmation == "confirmed"
    made = inv_s.create_investment(actor=console, entity=e, data={
        "name": "Fixed deposit", "kind": "fixed_deposit", "platform": "Fidelity Bank", "amount": "300", "invested_on": str(TODAY),
        "investors": [{"person_id": str(p["nana"].person_id)}]})
    assert made.confirmation == "unconfirmed" and made.recorded_by == console


@pytest.mark.django_db
def test_console_cannot_record_in_personal_books(fund, console, family_group):
    p, *_ = fund
    mine = fin.create_financial_entity(account=p["esi"], family_group=family_group, name="Esi's money", entity_type="person",
                                       owner_person=p["esi"].person)
    with pytest.raises(PermissionDeniedError):
        inv_s.create_investment(actor=console, entity=mine, data={"name": "x", "kind": "other", "kind_other": "x", "platform": "x",
                                                                   "amount": "1", "invested_on": str(TODAY)})


# --- alerts, dates and the summaries ------------------------------------------------------------


@pytest.mark.django_db
def test_alerts_a_week_before_on_the_day_and_every_three_days_while_late(fund):
    p, e, bank, _ = fund
    inv = _tbill(p, e, bank, maturity_on=str(TODAY + D(days=7)))
    titles = lambda who: list(Notification.objects.filter(recipient=p[who], title__contains="matures").values_list("title", flat=True))  # noqa: E731
    assert inv_s.send_alerts(TODAY) == 1 and inv_s.send_alerts(TODAY) == 0
    assert len(titles("nana")) == 1 and len(titles("kofi")) == 1 and len(titles("yaw")) == 1  # investor, keeper, approver
    assert inv_s.send_alerts(TODAY + D(days=7)) == 1
    assert inv_s.send_alerts(TODAY + D(days=8)) == 0
    assert inv_s.send_alerts(TODAY + D(days=10)) == 1  # three days late, nothing recorded
    assert Notification.objects.filter(recipient=p["nana"], title__contains="isn't recorded yet").count() == 1
    assert [x["what"] for x in inv_s.dates_between(p["nana"], e.family_group, TODAY, TODAY + D(days=30))] == ["maturity"]


@pytest.mark.django_db
def test_tax_summary_and_analysis(fund, family_group):
    p, e, bank, cash = fund
    inv = _tbill(p, e, bank, kind="business_stake", access="payouts", maturity_on="", first_payout_on=str(TODAY - D(days=20)),
                 payout_frequency="monthly", payout_amount="40")
    inv_s.record(actor=p["kofi"], inv=inv, kind="payout", data={"amount": "40", "account_id": str(cash.id), "date": str(TODAY - D(days=19))})
    inv_s.record(actor=p["kofi"], inv=inv, kind="withdrawal", data={"amount": "300", "capital": "250", "account_id": str(bank.id), "date": str(TODAY)})
    tax = inv_s.tax_summary(p["kofi"], e, TODAY.year)
    assert tax["totals"]["gain"] == "50.00" and Decimal(tax["net"]) >= Decimal("50")
    csv_text = _client("kofi", family_group).get(f"/api/v1/finance/entities/{e.id}/investments/tax/", {"as": "csv", "year": TODAY.year}).content.decode()
    assert "Investment" in csv_text and "Net" in csv_text
    a = inv_s.analysis(p["kofi"], family_group, list(inv_s.visible_investments(p["kofi"], family_group)))
    assert a["performance"]["money_in"] == "1000.00" and a["spread"]["kind"][0]["label"] == "Business stake"
    assert a["spread"]["investor"][0]["label"] == "Nana"
    reg = _client("kofi", family_group).get("/api/v1/finance/investments/", {"page": 1, "kind": "business_stake"}).json()
    assert reg["count"] == 1
