"""Started with + money in - money out + other changes = ended with, per currency:
opening balances are not income, yet All time must not read "money in 0.00" while the fund holds money."""

import datetime
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.departments.finance import ledger, periods
from apps.departments.finance import services as fin
from apps.departments.finance.models import FinancialAccount

from .test_finance_phase2 import _cat, _client
from .test_finance_requests import fund  # noqa: F401

D = Decimal


def _lines(client, entity, query=""):
    return {r["currency"]: r for r in client.get(f"/api/v1/finance/entities/{entity.id}/summary/?{query}").json()["balances"]}


def _adds_up(row):
    return D(row["started_with"]) + D(row["in"]) - D(row["out"]) + D(row["other"]) == D(row["ended_with"])


def _true_balance(accounts, currency="GHS"):
    total = D("0")
    for a in accounts:
        native = ledger.native_balance(a)
        total += -native if a.account_type in FinancialAccount.LIABILITY_TYPES else native
    return total


@pytest.mark.django_db
def test_all_time_shows_what_the_fund_started_with_and_money_in_is_not_inflated(fund, family_group):
    p, e, bank, cash = fund
    kofi = _client("kofi", family_group)
    body = kofi.get(f"/api/v1/finance/entities/{e.id}/summary/?period=all").json()
    row = next(r for r in body["balances"] if r["currency"] == "GHS")
    assert row["started_with"] == "5300.00" and row["in"] == "0" and row["out"] == "0" and row["other"] == "0.00"
    assert row["ended_with"] == "5300.00" and row["opening_recorded"] == "5300.00"
    assert body["period"]["current"] is True
    assert body["totals"] == []  # the old figures are untouched: opening balances are still not money in


@pytest.mark.django_db
def test_it_adds_up_after_money_moves_and_matches_the_real_balance(fund, family_group):
    p, e, bank, cash = fund
    req = fin.request_money(actor=p["nana"], entity=e, amount="200", description="School fees")
    fin.decide_request(actor=p["yaw"], req=req, decision="approve")
    fin.release_request(actor=p["kofi"], req=req, reference="MoMo 1234")
    fin.record_transaction(actor=p["kofi"], entity=e, kind="income", amount="50", date=timezone.localdate(), description="Gift", account_id=str(cash.id),
                           category_id=str(_cat(e, "Contributions received").id))
    kofi = _client("kofi", family_group)
    for query in ("period=all", "period=this_month", "period=this_year"):
        row = _lines(kofi, e, query)["GHS"]
        assert _adds_up(row), (query, row)
        assert row["out"] == "200.00" and row["in"] == "50.00" and row["other"] == "0.00"
        assert D(row["ended_with"]) == _true_balance([bank, cash]) == D("5150")
    # One account at a time.
    only_bank = _lines(kofi, e, f"period=all&accounts={bank.id}")["GHS"]
    assert only_bank["started_with"] == "5000.00" and only_bank["out"] == "200.00" and only_bank["ended_with"] == "4800.00" and _adds_up(only_bank)
    only_cash = _lines(kofi, e, f"period=all&accounts={cash.id}")["GHS"]
    assert only_cash["started_with"] == "300.00" and only_cash["in"] == "50.00" and only_cash["ended_with"] == "350.00" and _adds_up(only_cash)


@pytest.mark.django_db
def test_money_held_before_the_period_is_started_with_and_other_periods_are_empty(fund, family_group):
    p, e, bank, cash = fund
    today = timezone.localdate()
    old = fin.add_account(actor=p["admin"], entity=e, name="Old savings", account_type="savings", currency="GHS", opening_balance="1000",
                          opened_on=today - datetime.timedelta(days=800), keeper=p["kofi"])
    kofi = _client("kofi", family_group)
    this_month = _lines(kofi, e, f"period=this_month&accounts={old.id}")["GHS"]
    assert this_month["started_with"] == "1000.00" and this_month["opening_recorded"] == "0" and this_month["ended_with"] == "1000.00"
    assert _adds_up(this_month)
    # A period that ends before the account existed shows nothing for it.
    early = today - datetime.timedelta(days=1000)
    assert _lines(kofi, e, f"from={early}&to={early + datetime.timedelta(days=30)}&accounts={old.id}") == {}
    # The whole book this month: the older account's money is started with, the new ones' openings are too.
    book = _lines(kofi, e, "period=this_month")["GHS"]
    assert book["started_with"] == "6300.00" and _adds_up(book)


@pytest.mark.django_db
def test_a_card_or_loan_counts_as_money_owed(fund, family_group):
    p, e, bank, cash = fund
    card = fin.add_account(actor=p["admin"], entity=e, name="Visa", account_type="credit", currency="GHS", opening_balance="500", keeper=p["kofi"])
    kofi = _client("kofi", family_group)
    row = _lines(kofi, e, f"period=all&accounts={card.id}")["GHS"]
    assert row["started_with"] == "-500.00" and row["ended_with"] == "-500.00" and _adds_up(row)
    whole = _lines(kofi, e, "period=all")["GHS"]
    assert whole["started_with"] == "4800.00" and _adds_up(whole)
    assert D(whole["ended_with"]) == _true_balance([bank, cash, card])


@pytest.mark.django_db
def test_a_move_out_of_the_chosen_accounts_is_money_out_and_both_sides_add_up(fund, family_group):
    p, e, bank, cash = fund
    fin.record_transaction(actor=p["kofi"], entity=e, kind="transfer", amount="100", date=timezone.localdate(), description="Top up the box",
                           account_id=str(bank.id), to_account_id=str(cash.id))
    kofi = _client("kofi", family_group)
    from_bank = _lines(kofi, e, f"period=all&accounts={bank.id}")["GHS"]
    assert from_bank["out"] == "100.00" and from_bank["ended_with"] == "4900.00" and _adds_up(from_bank)
    to_cash = _lines(kofi, e, f"period=all&accounts={cash.id}")["GHS"]
    assert to_cash["in"] == "100.00" and to_cash["ended_with"] == "400.00" and _adds_up(to_cash)
    whole = _lines(kofi, e, "period=all")["GHS"]
    assert whole["in"] == "0" and whole["out"] == "0" and whole["ended_with"] == "5300.00" and _adds_up(whole)


@pytest.mark.django_db
def test_what_in_and_out_do_not_explain_is_shown_as_other_changes(fund, family_group):
    p, e, bank, cash = fund
    equity = ledger.system_account(e, "opening_equity")
    ledger.post(entity=e, date=timezone.localdate(), description="Correction", actor=p["admin"], lines=[
        ledger.Line(ledger.ledger_for(cash), debit=D("10"), currency="GHS", original_amount=D("10")), ledger.Line(equity, credit=D("10"))])
    kofi = _client("kofi", family_group)
    row = _lines(kofi, e, "period=all")["GHS"]
    assert row["other"] == "10.00" and row["ended_with"] == "5310.00" and _adds_up(row)


@pytest.mark.django_db
def test_expected_and_reversed_records_stay_out_and_a_child_sees_nothing(fund, family_group):
    p, e, bank, cash = fund
    fin.record_transaction(actor=p["kofi"], entity=e, kind="income", amount="900", date=timezone.localdate(), description="Promised",
                           account_id=str(bank.id), status="expected",
                           category_id=str(_cat(e, "Contributions received").id))
    kofi = _client("kofi", family_group)
    row = _lines(kofi, e, "period=all")["GHS"]
    assert row["in"] == "0" and row["ended_with"] == "5300.00" and _adds_up(row)
    assert _client("abena", family_group).get(f"/api/v1/finance/entities/{e.id}/summary/").status_code in (403, 404)
    assert _client("abena", family_group).get("/api/v1/finance/summary/?period=all").json()["balances"] == []


@pytest.mark.django_db
def test_the_history_list_has_the_opening_balance_records(fund, family_group):
    p, e, bank, cash = fund
    kofi = _client("kofi", family_group)
    rows = kofi.get(f"/api/v1/finance/entities/{e.id}/transactions/?kind=opening_balance&from={timezone.localdate()}").json()
    rows = rows if isinstance(rows, list) else rows.get("results", [])
    assert {r["description"] for r in rows} == {"Opening balance of Bank", "Opening balance of Cash box"}


def test_an_amount_with_commas_is_refused_not_misread():
    from apps.platform.common.exceptions import ValidationPlatformError

    with pytest.raises(ValidationPlatformError):
        ledger.money("1,234.50")
    assert ledger.money("1234.5") == D("1234.50")
    assert periods.ids({"accounts": "a,b"}, "accounts") == ["a", "b"]
