"""Finance phase 3: expected money is money due in; Pending is gone."""

import datetime
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.departments.finance import ledger
from apps.departments.finance import services as fin
from apps.departments.finance.models import FinancialAccessGrant, Transaction
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .test_finance_phase2 import _cat, _client
from .test_finance_requests import fund  # noqa: F401  (kofi keeps, esi second-keeps, yaw and ama approve)

G = FinancialAccessGrant.AccessLevel
T = Transaction.Status
TODAY = timezone.localdate()


def _expect(p, e, bank, amount="500", who="kofi"):
    return fin.record_transaction(actor=p[who], entity=e, kind="income", amount=amount, date=TODAY + datetime.timedelta(days=7),
                                  description="Uncle's pledge for the reunion", account_id=bank.id,
                                  category_id=_cat(e, "Gifts and remittances received").id, counterparty="Uncle Kojo", status="expected")


@pytest.mark.django_db
def test_expected_is_money_coming_in_only(fund):
    p, e, bank, _ = fund
    with pytest.raises(ValidationPlatformError):
        fin.record_transaction(actor=p["kofi"], entity=e, kind="expense", amount="50", date=TODAY, description="x",
                               account_id=bank.id, category_id=_cat(e, "Food and groceries").id, status="expected")
    tx = _expect(p, e, bank)
    assert tx.status == T.EXPECTED and ledger.native_balance(bank) == Decimal("5000.00")


@pytest.mark.django_db
def test_editing_needs_a_reason_and_every_change_is_kept(fund):
    p, e, bank, cash = fund
    tx = _expect(p, e, bank)
    with pytest.raises(ValidationPlatformError):
        fin.edit_expected(actor=p["kofi"], tx=tx, changes={"amount": "400"}, reason="")
    with pytest.raises(PermissionDeniedError):
        fin.edit_expected(actor=p["nana"], tx=tx, changes={"amount": "400"}, reason="x")  # a linked member only looks
    fin.edit_expected(actor=p["yaw"], tx=tx, changes={"amount": "400", "account_id": str(cash.id)}, reason="He'll bring cash")
    tx.refresh_from_db()
    assert tx.amount == 400 and tx.account == cash
    rev = tx.revisions.get()
    assert rev.actor == p["yaw"] and rev.reason == "He'll bring cash"
    assert rev.changes == {"amount": ["500.00", "400"], "account": ["Bank", "Cash box"]} or rev.changes["amount"][0] == "500.00"


@pytest.mark.django_db
def test_review_fixes_currency_and_future_dates(fund):
    p, e, bank, _ = fund
    usd = fin.add_account(actor=p["kofi"], entity=e, name="Dollar account", currency="USD")
    tx = _expect(p, e, bank)
    with pytest.raises(ValidationPlatformError):
        fin.edit_expected(actor=p["kofi"], tx=tx, changes={"account_id": str(usd.id)}, reason="x")
    with pytest.raises(ValidationPlatformError):
        fin.arrive_expected(actor=p["kofi"], tx=tx, date=str(TODAY + datetime.timedelta(days=1)))


@pytest.mark.django_db
def test_only_the_keeper_marks_it_arrived(fund):
    p, e, bank, _ = fund
    tx = _expect(p, e, bank)
    assert not fin.tx_actions(p["yaw"], tx)["arrive"] and fin.tx_actions(p["yaw"], tx)["edit"]
    with pytest.raises(PermissionDeniedError):
        fin.arrive_expected(actor=p["yaw"], tx=tx)  # approvers don't hold the money
    with pytest.raises(PermissionDeniedError):
        fin.arrive_expected(actor=p["admin"], tx=tx, date=str(TODAY))  # nor does a manager
    fin.arrive_expected(actor=p["kofi"], tx=tx, date=str(TODAY))
    tx.refresh_from_db()
    assert tx.status == T.SETTLED and ledger.native_balance(bank) == Decimal("5500.00")


@pytest.mark.django_db
def test_less_arrived_keep_the_rest_or_close_it(fund):
    p, e, bank, _ = fund
    tx = _expect(p, e, bank)
    came = fin.arrive_expected(actor=p["kofi"], tx=tx, date=str(TODAY), amount="200", rest="keep")
    tx.refresh_from_db()
    assert came.status == T.SETTLED and came.amount == 200
    assert tx.status == T.EXPECTED and tx.amount == 300
    with pytest.raises(ValidationPlatformError):
        fin.arrive_expected(actor=p["kofi"], tx=tx, amount="100", rest="close", reason="")
    fin.arrive_expected(actor=p["kofi"], tx=tx, amount="100", rest="close", reason="He could only manage part")
    tx.refresh_from_db()
    assert tx.status == T.CANCELLED and tx.amount == 200 and "only manage part" in tx.status_reason
    assert ledger.native_balance(bank) == Decimal("5300.00")
    assert tx.revisions.count() == 2


@pytest.mark.django_db
def test_cancel_needs_a_reason_and_approvers_may_do_it(fund):
    p, e, bank, _ = fund
    tx = _expect(p, e, bank)
    with pytest.raises(ValidationPlatformError):
        fin.change_transaction(actor=p["ama"], tx=tx, action="cancel", reason="")
    fin.change_transaction(actor=p["ama"], tx=tx, action="cancel", reason="Uncle withdrew the pledge")
    tx.refresh_from_db()
    assert tx.status == T.CANCELLED and tx.revisions.get().action == "cancelled"


@pytest.mark.django_db
def test_pending_entries_are_converted(fund):
    p, e, bank, _ = fund
    cat_in, cat_out = _cat(e, "Gifts and remittances received"), _cat(e, "Food and groceries")

    def old(kind, days, cat):
        return Transaction.objects.create(entity=e, kind=kind, status=T.PENDING, date=TODAY + datetime.timedelta(days=days),
                                          amount=Decimal("10"), currency="GHS", description="old", account=bank, category=cat,
                                          created_by=p["kofi"])

    past, future_in, future_out = old("income", -3, cat_in), old("income", 5, cat_in), old("expense", 5, cat_out)
    assert fin.convert_pending() == 3
    for t in (past, future_in, future_out):
        t.refresh_from_db()
        assert "Converted from Pending" in t.status_reason and t.revisions.get().action == "converted"
    assert (past.status, future_in.status, future_out.status) == (T.SETTLED, T.EXPECTED, T.CANCELLED)
    assert past.journal_id and ledger.native_balance(bank) == Decimal("5010.00")


@pytest.mark.django_db
def test_the_api_offers_and_runs_the_actions(family_group, fund):
    p, e, bank, _ = fund
    tx = _expect(p, e, bank)
    base = f"/api/v1/finance/entities/{e.id}/"
    rows = _client("yaw", family_group).get(base + "transactions/?status=expected").json()
    assert {k for k, v in rows[0]["actions"].items() if v} == {"edit", "cancel"}
    kofi = _client("kofi", family_group)
    r = kofi.post(base + f"transactions/{tx.id}/", {"action": "edit", "amount": "450", "reason": "Pledge reduced"}, format="json")
    assert r.status_code == 200 and r.json()["revisions"][0]["reason"] == "Pledge reduced"
    r = kofi.post(base + f"transactions/{tx.id}/", {"action": "arrive", "amount": "450", "date": str(TODAY)}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "settled"
