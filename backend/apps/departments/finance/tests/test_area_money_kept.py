"""Rent, deposits and repairs recorded into an account someone else keeps wait for that keeper's yes, like any record."""

import pytest

from apps.departments.finance import area_money_records as rec
from apps.departments.finance import keepers, ledger
from apps.departments.finance import services as fin
from apps.departments.finance.models import FinancialAccessGrant, Transaction
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .test_area_money import TODAY, _rent, _repair, w  # noqa: F401
from .test_area_money import _book as _own_book
from .test_finance_phase2 import _assert_books_balance

G = FinancialAccessGrant.AccessLevel
S = Transaction.Status


@pytest.fixture
def kept_house(family_group, w):  # noqa: F811
    """The house's book has a bank account that kofi keeps; esi (finance on the house) manages the book."""
    p, house = w
    book, _ = _own_book(p, family_group, house)
    bank = fin.add_account(actor=p["admin"], entity=book, name="Kofi's bank", currency="GHS", opening_balance="500", keeper=p["kofi"])
    fin.grant_access(account=p["admin"], entity=book, grantee=p["esi"], level=G.MANAGE)
    return p, house, book, bank


def _bal(fa):
    return keepers.balance(type(fa).objects.get(pk=fa.pk))


@pytest.mark.django_db
def test_rent_into_an_account_someone_keeps_waits_for_the_keeper(kept_house):
    p, house, book, bank = kept_house
    _, pay = _rent(p, house)
    items = rec.items_for(house, book)["payments"][0]
    assert items["state"] == "not_yet"
    tx = rec.record_payment(actor=p["esi"], prop=house, payment_id=pay.id, account_id=bank.id)
    assert tx.status == S.AWAITING and tx.journal_id is None and _bal(bank) == 500
    row = rec.items_for(house, book)["payments"][0]
    assert row["state"] == "waiting" and row["waiting_for"] == "Kofi"
    with pytest.raises(ValidationPlatformError):  # not twice
        rec.record_payment(actor=p["esi"], prop=house, payment_id=pay.id, account_id=bank.id)
    assert rec.own_figures(house, book, {})["currencies"] == []
    fin.confirm_waiting(actor=p["kofi"], tx=tx)
    assert _bal(bank) == 2000 and rec.items_for(house, book)["payments"][0]["state"] == "recorded"
    assert rec.own_figures(house, book, {})["currencies"][0]["in"] == "1500.00"
    _assert_books_balance(book)


@pytest.mark.django_db
def test_declining_or_withdrawing_frees_the_rent_to_be_recorded_again(kept_house):
    p, house, book, bank = kept_house
    _, pay = _rent(p, house)
    tx = rec.record_payment(actor=p["esi"], prop=house, payment_id=pay.id, account_id=bank.id)
    fin.refuse_waiting(actor=p["kofi"], tx=tx, reason="Not in my account")
    assert rec.items_for(house, book)["payments"][0]["state"] == "not_yet"
    tx2 = rec.record_payment(actor=p["esi"], prop=house, payment_id=pay.id, account_id=bank.id)
    fin.refuse_waiting(actor=p["esi"], tx=tx2, reason="")  # whoever recorded it takes it back
    assert rec.items_for(house, book)["payments"][0]["state"] == "not_yet"
    tx3 = rec.record_payment(actor=p["esi"], prop=house, payment_id=pay.id, account_id=bank.id)
    fin.confirm_waiting(actor=p["kofi"], tx=tx3)
    assert _bal(bank) == 2000
    _assert_books_balance(book)


@pytest.mark.django_db
def test_a_repair_waits_and_counts_once_confirmed(kept_house):
    p, house, book, bank = kept_house
    fix = _repair(p, house)
    tx = rec.record_repair(actor=p["esi"], prop=house, request_id=fix.id, account_id=bank.id)
    assert tx.status == S.AWAITING and _bal(bank) == 500
    assert rec.items_for(house, book)["repairs"][0]["state"] == "waiting"
    fin.confirm_waiting(actor=p["kofi"], tx=tx)
    assert _bal(bank) == 100 and rec.items_for(house, book)["repairs"][0]["state"] == "recorded"
    _assert_books_balance(book)


@pytest.mark.django_db
def test_a_deposit_waits_and_stays_a_liability_with_its_payback(kept_house):
    p, house, book, bank = kept_house
    t, dep = _rent(p, house, kind="deposit", amount="3000")
    tx = rec.record_payment(actor=p["esi"], prop=house, payment_id=dep.id, account_id=bank.id)
    assert tx.status == S.AWAITING and rec.items_for(house, book)["deposits_held"] == []
    fin.confirm_waiting(actor=p["kofi"], tx=tx)
    assert rec.items_for(house, book)["deposits_held"][0]["held"] == "3000.00"
    assert ledger.system_account(book, "deposits_held").kind == "liability"
    back = rec.return_deposit(actor=p["esi"], prop=house, tenancy_id=t.id, account_id=bank.id, returned="2000", kept="500", reason="Damage to the door")
    assert back.status == S.AWAITING
    with pytest.raises(ValidationPlatformError):  # the same money can't be paid back again while it waits
        rec.return_deposit(actor=p["esi"], prop=house, tenancy_id=t.id, account_id=bank.id, returned="1000", kept="0")
    assert rec.items_for(house, book)["deposits_held"][0]["held"] == "3000.00" and _bal(bank) == 3500
    fin.confirm_waiting(actor=p["kofi"], tx=back)
    assert _bal(bank) == 1500 and rec.items_for(house, book)["deposits_held"][0]["held"] == "500.00"
    _assert_books_balance(book)
    assert rec.own_figures(house, book, {})["currencies"][0]["in"] == "500.00"  # the part kept is income


@pytest.mark.django_db
def test_without_manage_access_to_the_book_an_account_someone_keeps_is_refused(family_group, w):  # noqa: F811
    p, house = w
    book, _ = _own_book(p, family_group, house)
    bank = fin.add_account(actor=p["admin"], entity=book, name="Kofi's bank", currency="GHS", opening_balance="500", keeper=p["kofi"])
    _, pay = _rent(p, house)
    with pytest.raises(PermissionDeniedError):
        rec.record_payment(actor=p["esi"], prop=house, payment_id=pay.id, account_id=bank.id)


@pytest.mark.django_db
def test_a_waiting_payback_in_another_currency_balances_to_the_pesewa(kept_house):
    from decimal import Decimal

    p, house, book, bank = kept_house
    t, dep = _rent(p, house, kind="deposit", amount="3000")
    fin.confirm_waiting(actor=p["kofi"], tx=rec.record_payment(actor=p["esi"], prop=house, payment_id=dep.id, account_id=bank.id))
    back = rec.return_deposit(actor=p["esi"], prop=house, tenancy_id=t.id, account_id=bank.id, returned="10.01", kept="10.01", reason="Damage")
    back.exchange_rate = Decimal("1.5")
    lines = rec.deposit_return_lines(back)
    assert sum(x.debit for x in lines) == sum(x.credit for x in lines)


@pytest.mark.django_db
def test_a_repair_reopened_after_it_was_recorded_keeps_its_cost(kept_house):
    from apps.departments.properties import services as ps

    p, house, book, bank = kept_house
    fix = _repair(p, house)
    cost = fix.actual_cost
    rec.record_repair(actor=p["esi"], prop=house, request_id=fix.id, account_id=bank.id)
    fix.refresh_from_db()
    ps.progress_maintenance(account=fix.reported_by, request=fix, action="not_fixed", note="Still broken")
    with pytest.raises(ValidationPlatformError, match="already in Finance"):
        ps.progress_maintenance(account=p["admin"], request=fix, action="complete", actual_cost="900", note="Done again")
    ps.progress_maintenance(account=p["admin"], request=fix, action="complete", note="Done again")
    assert fix.actual_cost == cost


@pytest.mark.django_db
def test_a_deposit_is_not_undone_while_its_payback_waits_for_a_keeper(kept_house):
    p, house, book, bank = kept_house
    t, dep = _rent(p, house, kind="deposit", amount="1000")
    tx = rec.record_payment(actor=p["esi"], prop=house, payment_id=dep.id, account_id=bank.id)
    fin.confirm_waiting(actor=p["kofi"], tx=tx)
    back = rec.return_deposit(actor=p["esi"], prop=house, tenancy_id=t.id, account_id=bank.id, returned="1000", kept="0")
    tx.refresh_from_db()
    with pytest.raises(ValidationPlatformError):
        rec.check_undo(tx)
    fin.refuse_waiting(actor=p["kofi"], tx=back, reason="Not yet")
    rec.check_undo(tx)  # nothing is waiting any more
