"""Business and property money (3.2.0, Part C): who may link, see and act, rent, deposits and repairs in Finance, sums, and
doing things twice."""

import datetime
from decimal import Decimal

import pytest
from django.db import connection
from django.utils import timezone

from apps.departments.businesses import services as bs
from apps.departments.finance import area_money as am
from apps.departments.finance import area_money_records as rec
from apps.departments.finance import keepers, ledger
from apps.departments.finance import services as fin
from apps.departments.finance.models import FinancialAccessGrant, FinancialEntity, Transaction
from apps.departments.properties import services as ps
from apps.departments.properties.models import MaintenanceRequest, RentPayment
from apps.departments.properties.tests.test_property_stage1 import _client, _grant, _member
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .test_finance_phase2 import _assert_books_balance

G = FinancialAccessGrant.AccessLevel
TODAY = timezone.localdate()


@pytest.fixture
def urls():
    """The real routes now include these (kept as a fixture so the tests read the same)."""
    return None


@pytest.fixture
def w(family_group):
    """admin runs everything; esi works on the house's money; kofi only sees the house exists; yaw manages a book; nana reads it."""
    p = {n: _member(n, family_group) for n in ("admin", "kofi", "esi", "yaw", "nana")}
    _grant(p["admin"], family_group, ps.PERM_ADMIN, bs.PERM_ADMIN, bs.PERM_VERIFY, fin.PERM_CREATE_COLLECTIVE)
    house = ps.propose_property(account=p["kofi"], family_group=family_group, name="East Legon House", city="Accra")
    ps.review_registration(account=p["admin"], prop=house, decision="approve")
    ps.grant_access(account=p["admin"], prop=house, grantee=p["esi"], actions=["finance", "view"], purpose="Rent")
    return p, house


def _book(p, family_group, house, name="House book"):
    book = am.set_book(actor=p["admin"], family=family_group, kind="property", area_id=house.id, create=True, name=name)
    bank = fin.add_account(actor=p["admin"], entity=book, name="Bank", currency="GHS", opening_balance="1000", keeper=p["admin"])
    return book, bank


def _rent(p, house, kind="rent", amount="1500", deposit="3000"):
    t = house.tenancies.first() or ps.create_tenancy(account=p["admin"], prop=house, tenant_name="Mr Boateng", rent_amount="1500",
                                                    frequency="monthly", starts_on=TODAY - datetime.timedelta(days=70), deposit_amount=deposit)
    if t.status == "draft":
        ps.change_tenancy(account=p["admin"], tenancy=t, action="activate")
    pay = ps.record_payment(account=p["admin"], tenancy=t, amount=amount, paid_on=TODAY, kind=kind)
    ps.verify_payment(account=p["esi"], payment=pay, accept=True)
    pay.refresh_from_db()
    return t, pay


def _repair(p, house, cost="400"):
    r = ps.report_maintenance(account=p["admin"], prop=house, category="plumbing", description="Leaking tank")
    r.status, r.approved_cost, r.actual_cost = "completed", Decimal(cost), Decimal(cost)
    r.save()
    return r


# --- groups -----------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_books_are_grouped_and_a_fund_used_by_a_house_sits_with_the_houses(family_group, w):
    p, house = w
    fund = fin.create_financial_entity(account=p["admin"], family_group=family_group, name="Family fund", entity_type="family_fund")
    mine = fin.create_financial_entity(account=p["admin"], family_group=family_group, name="Mine", entity_type="person")
    shop = fin.create_financial_entity(account=p["admin"], family_group=family_group, name="Shop", entity_type="business")
    assert am.group_of(fund) == "funds" and am.group_of(mine) == "personal" and am.group_of(shop) == "businesses"
    am.set_book(actor=p["admin"], family=family_group, kind="property", area_id=house.id, entity_id=fund.id)
    assert am.groups_of([fund, mine, shop]) == {fund.id: "properties", mine.id: "personal", shop.id: "businesses"}
    with pytest.raises(ValidationPlatformError):
        am.group_filter([(fund, None)], "gardens")


# --- linking -----------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_linking_needs_manage_on_both_sides_the_same_family_and_a_shared_book(family_group, other_family, w):
    p, house = w
    fund = fin.create_financial_entity(account=p["admin"], family_group=family_group, name="Family fund", entity_type="family_fund")
    # yaw manages the book but not the house; esi works on the house's money but doesn't manage it
    fin.grant_access(account=p["admin"], entity=fund, grantee=p["yaw"], level=G.MANAGE)
    fin.grant_access(account=p["admin"], entity=fund, grantee=p["esi"], level=G.VIEW)
    for who in ("yaw", "esi", "kofi"):
        with pytest.raises(PermissionDeniedError):
            am.set_book(actor=p[who], family=family_group, kind="property", area_id=house.id, entity_id=fund.id)
    # a personal book is never used
    mine = fin.create_financial_entity(account=p["admin"], family_group=family_group, name="Mine", entity_type="person")
    with pytest.raises(ValidationPlatformError, match="personal"):
        am.set_book(actor=p["admin"], family=family_group, kind="property", area_id=house.id, entity_id=mine.id)
    # a book from another family reads as one that isn't there
    from apps.departments.finance.models import FinancialEntity as FE
    alien = FE.objects.create(family_group=other_family, name="Alien", entity_type="family_fund", primary_currency="GHS")
    with pytest.raises(PermissionDeniedError):
        am.set_book(actor=p["admin"], family=family_group, kind="property", area_id=house.id, entity_id=alien.id)
    # and so does a missing id
    with pytest.raises(PermissionDeniedError):
        am.set_book(actor=p["admin"], family=family_group, kind="property", area_id=house.id, entity_id="not-an-id")


@pytest.mark.django_db
def test_a_book_belongs_to_one_place_and_changing_or_removing_needs_a_reason(family_group, w):
    p, house = w
    shop = bs.propose_business(account=p["kofi"], family_group=family_group, name="Shop", structure="llc")
    bs.review_registration(account=p["admin"], business=shop, decision="approve")
    bs.add_member(account=p["kofi"], business=shop, member=p["admin"], role="administrator")
    fund = fin.create_financial_entity(account=p["admin"], family_group=family_group, name="Family fund", entity_type="family_fund")
    am.set_book(actor=p["admin"], family=family_group, kind="property", area_id=house.id, entity_id=fund.id)
    # stage 3: several places may share one book (the old "already used" refusal is gone); the list says how many use it
    am.set_book(actor=p["admin"], family=family_group, kind="business", area_id=shop.id, entity_id=fund.id)
    assert {b["id"]: b["used_by_places"] for b in am.books_to_use(p["admin"], family_group)}[str(fund.id)] == 2
    am.remove_book(actor=p["admin"], family=family_group, kind="business", area_id=shop.id, reason="Not its book")
    second = fin.create_financial_entity(account=p["admin"], family_group=family_group, name="Second", entity_type="family_fund")
    with pytest.raises(ValidationPlatformError, match="why"):
        am.set_book(actor=p["admin"], family=family_group, kind="property", area_id=house.id, entity_id=second.id)
    am.set_book(actor=p["admin"], family=family_group, kind="property", area_id=house.id, entity_id=second.id, reason="Moved banks")
    house.refresh_from_db()
    assert house.finance_entity_id == second.id
    assert {b["id"]: b["used_by_places"] for b in am.books_to_use(p["admin"], family_group)}[str(fund.id)] == 0  # freed, records and all
    with pytest.raises(ValidationPlatformError, match="why"):
        am.remove_book(actor=p["admin"], family=family_group, kind="property", area_id=house.id, reason=" ")
    am.remove_book(actor=p["admin"], family=family_group, kind="property", area_id=house.id, reason="Sold")
    house.refresh_from_db()
    assert house.finance_entity_id is None and FinancialEntity.objects.filter(id=second.id).exists()
    # the house's history never names the book
    assert not any("Second" in e.note or "Family fund" in e.note for e in house.events.all())


@pytest.mark.django_db
def test_the_business_link_follows_the_same_rules(family_group, w):
    p, _ = w
    shop = bs.propose_business(account=p["kofi"], family_group=family_group, name="Kofi Hardware", structure="llc")
    bs.review_registration(account=p["admin"], business=shop, decision="approve")
    fund = fin.create_financial_entity(account=p["admin"], family_group=family_group, name="Shop book", entity_type="business")
    fin.grant_access(account=p["admin"], entity=fund, grantee=p["kofi"], level=G.MANAGE)
    bs.link_finance(account=p["kofi"], business=shop, entity_id=fund.id)  # he runs the business and manages the book
    shop.refresh_from_db()
    assert shop.finance_entity_id == fund.id
    with pytest.raises(PermissionDeniedError):
        bs.link_finance(account=p["admin"], business=shop, entity_id=fund.id)  # family administrators have no say in a workspace


# --- who sees what ----------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_seeing_the_house_shows_nothing_of_its_book_and_seeing_the_book_opens_nothing_of_the_house(family_group, w, urls):
    p, house = w
    book, bank = _book(p, family_group, house, name="Secret book name")
    fin.grant_access(account=p["admin"], entity=book, grantee=p["nana"], level=G.VIEW)
    esi, kofi, nana = (_client(n, family_group) for n in ("esi", "kofi", "nana"))
    # esi works on the house's money but has no part in the book: that a book exists, nothing more
    body = esi.get(f"/api/v1/finance/area-money/property/{house.id}/").json()
    assert body["book"] == {"exists": True} and body["figures"] is None and body["recent"] is None
    assert "Secret book name" not in str(body) and str(book.id) not in str(body)
    # kofi sees the house exists only: he couldn't know, so it is as if there were no such page
    assert kofi.get(f"/api/v1/finance/area-money/property/{house.id}/").status_code in (403, 404)
    # nana reads the book; as a family member he may see the house's registry basics (its name), nothing more
    of_book = nana.get(f"/api/v1/finance/area-money/book/{book.id}/").json()
    old_phone_keys = {"linked": True, "kind": "property", "id": str(house.id), "name": "East Legon House"}
    assert old_phone_keys.items() <= of_book.items() and of_book["places"] == [{"kind": "property", "id": str(house.id), "name": "East Legon House"}]  # `places` is new
    assert nana.get(f"/api/v1/finance/area-money/property/{house.id}/").status_code in (403, 404)
    # esi may see the house, so from the book's side she is told which; she can't see the book at all
    assert esi.get(f"/api/v1/finance/area-money/book/{book.id}/").status_code in (403, 404)
    # the business detail never carries a book id to someone who can't see that book
    shop = bs.propose_business(account=p["kofi"], family_group=family_group, name="Shop", structure="llc")
    bs.review_registration(account=p["admin"], business=shop, decision="approve")
    shop.finance_entity_id = book.id
    shop.save()
    assert kofi.get(f"/api/v1/businesses/{shop.id}/").json().get("finance_entity_id") in (None, "")


@pytest.mark.django_db
def test_figures_follow_the_books_own_access_and_other_families_get_nothing(family_group, other_family, w, urls):
    p, house = w
    book, bank = _book(p, family_group, house)
    fin.grant_access(account=p["admin"], entity=book, grantee=p["nana"], level=G.VIEW)
    ps.grant_access(account=p["admin"], prop=house, grantee=p["nana"], actions=["view"], purpose="Looks after it")
    body = _client("nana", family_group).get(f"/api/v1/finance/area-money/property/{house.id}/").json()
    assert body["book"]["name"] == "House book" and body["book"]["can_record"] is False
    cur = body["figures"]["currencies"][0]
    assert cur["currency"] == "GHS" and Decimal(cur["ended_with"]) == Decimal("1000.00")
    assert [r["description"] for r in body["recent"]] == ["Opening balance"] or body["recent"] == []
    _member("outsider", other_family)
    out = _client("outsider", other_family)
    assert out.get(f"/api/v1/finance/area-money/property/{house.id}/").status_code in (403, 404)
    assert out.get(f"/api/v1/finance/area-money/book/{book.id}/").status_code in (403, 404)
    assert out.post(f"/api/v1/finance/area-money/property/{house.id}/book/", {"action": "remove", "reason": "x"}, format="json").status_code in (403, 404)


# --- rent -------------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_verified_rent_is_recorded_once_as_rental_income_and_undoing_it_frees_it(family_group, w):
    p, house = w
    t, pay = _rent(p, house)
    # before any book, and before anyone chooses: nothing was recorded for it
    assert Transaction.objects.filter(source_type="rent").count() == 0
    book, bank = _book(p, family_group, house)
    assert Transaction.objects.filter(source_type="rent").count() == 0  # old money is never recorded by itself
    items = rec.items_for(house, book)
    assert [(x["state"], x["kind"]) for x in items["payments"]] == [("not_yet", "rent")]
    tx = rec.record_payment(actor=p["admin"], prop=house, payment_id=pay.id, account_id=bank.id)
    assert tx.category.name == "Rental income" and tx.amount == Decimal("1500.00") and tx.status == "settled"
    assert ledger.income_statement(book, TODAY.replace(day=1), TODAY)["total_income"] == "1500.00"
    with pytest.raises(ValidationPlatformError, match="already in Finance"):
        rec.record_payment(actor=p["admin"], prop=house, payment_id=pay.id, account_id=bank.id)  # the second click
    assert Transaction.objects.filter(source_type="rent").count() == 1
    assert rec.items_for(house, book)["payments"][0]["state"] == "recorded"
    # rent that is in Finance can't be decided again
    pay.refresh_from_db()
    with pytest.raises(ValidationPlatformError):
        ps.verify_payment(account=p["esi"], payment=pay, accept=False, note="no")
    fin.change_transaction(actor=p["admin"], tx=tx, action="reverse", reason="Typed wrong day")
    assert rec.items_for(house, book)["payments"][0]["state"] == "not_yet"
    again = rec.record_payment(actor=p["admin"], prop=house, payment_id=pay.id, account_id=bank.id)
    assert again.id != tx.id
    _assert_books_balance(book)


@pytest.mark.django_db
def test_recording_needs_the_property_finance_access_the_book_and_the_account(family_group, w):
    p, house = w
    t, pay = _rent(p, house)
    book, bank = _book(p, family_group, house)
    fin.grant_access(account=p["admin"], entity=book, grantee=p["yaw"], level=G.MANAGE)
    # yaw manages the book but has no say in the house's money; esi has the house's money but no part in the book
    with pytest.raises(PermissionDeniedError):
        rec.record_payment(actor=p["yaw"], prop=house, payment_id=pay.id, account_id=bank.id)
    with pytest.raises(PermissionDeniedError):
        rec.record_payment(actor=p["esi"], prop=house, payment_id=pay.id, account_id=bank.id)
    # someone else keeps the account: the record waits for their yes (it counts for nothing until then)
    keeper_account = fin.add_account(actor=p["admin"], entity=book, name="Cash box", account_type="cash", currency="GHS", keeper=p["yaw"])
    waits = rec.record_payment(actor=p["admin"], prop=house, payment_id=pay.id, account_id=keeper_account.id)
    assert waits.status == "awaiting"
    fin.refuse_waiting(actor=p["admin"], tx=waits, reason="")
    # the wrong currency, a rent still waiting to be verified, an account of another book
    usd = fin.add_account(actor=p["admin"], entity=book, name="Dollars", currency="USD")
    with pytest.raises(ValidationPlatformError, match="GHS"):
        rec.record_payment(actor=p["admin"], prop=house, payment_id=pay.id, account_id=usd.id)
    waiting = ps.record_payment(account=p["admin"], tenancy=t, amount="1500", paid_on=TODAY, kind="rent")
    with pytest.raises(ValidationPlatformError, match="verified"):
        rec.record_payment(actor=p["admin"], prop=house, payment_id=waiting.id, account_id=bank.id)
    elsewhere = fin.create_financial_entity(account=p["admin"], family_group=family_group, name="Elsewhere", entity_type="family_fund")
    foreign = fin.add_account(actor=p["admin"], entity=elsewhere, name="Bank", currency="GHS")
    with pytest.raises(ValidationPlatformError):
        rec.record_payment(actor=p["admin"], prop=house, payment_id=pay.id, account_id=foreign.id)
    assert Transaction.objects.filter(source_type="rent").exclude(status="cancelled").count() == 0


@pytest.mark.django_db
def test_without_a_book_nothing_is_recorded(family_group, w):
    p, house = w
    _, pay = _rent(p, house)
    fund = fin.create_financial_entity(account=p["admin"], family_group=family_group, name="F", entity_type="family_fund")
    acct = fin.add_account(actor=p["admin"], entity=fund, name="Bank", currency="GHS")
    with pytest.raises(ValidationPlatformError, match="no Finance book"):
        rec.record_payment(actor=p["admin"], prop=house, payment_id=pay.id, account_id=acct.id)


# --- deposits ---------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_deposit_is_a_liability_and_paying_it_back_never_exceeds_what_is_held(family_group, w):
    p, house = w
    t, dep = _rent(p, house, kind="deposit", amount="3000")
    book, bank = _book(p, family_group, house)
    tx = rec.record_payment(actor=p["admin"], prop=house, payment_id=dep.id, account_id=bank.id)
    assert tx.category.name == "Deposits held" and tx.category.kind == "liability"
    stmt = ledger.income_statement(book, TODAY.replace(day=1), TODAY)
    assert Decimal(stmt["total_income"]) == 0  # never income
    assert am.deposits_held(book) == "3000.00"
    sheet = ledger.balance_sheet(book, TODAY)
    assert sheet["balanced"]
    with pytest.raises(ValidationPlatformError, match="held"):
        rec.return_deposit(actor=p["admin"], prop=house, tenancy_id=t.id, account_id=bank.id, returned="2800", kept="300", reason="Wall repaired")
    with pytest.raises(ValidationPlatformError, match="why"):
        rec.return_deposit(actor=p["admin"], prop=house, tenancy_id=t.id, account_id=bank.id, returned="2500", kept="500")
    back = rec.return_deposit(actor=p["admin"], prop=house, tenancy_id=t.id, account_id=bank.id, returned="2500", kept="300",
                              reason="Wall repaired")
    assert back.amount == Decimal("2500.00") and am.deposits_held(book) == "200.00"
    assert Decimal(ledger.income_statement(book, TODAY.replace(day=1), TODAY)["total_income"]) == Decimal("300.00")  # what was kept
    with pytest.raises(ValidationPlatformError, match="held"):
        rec.return_deposit(actor=p["admin"], prop=house, tenancy_id=t.id, account_id=bank.id, returned="250")
    # the book's money: 1000 + 3000 deposit - 2500 paid back
    assert keepers.balance(bank) == Decimal("1500.00")
    _assert_books_balance(book)
    # undoing the payback puts it all back in held, and reopens the room to pay it back again
    fin.change_transaction(actor=p["admin"], tx=back, action="reverse", reason="Paid the wrong person")
    assert am.deposits_held(book) == "3000.00"
    rec.return_deposit(actor=p["admin"], prop=house, tenancy_id=t.id, account_id=bank.id, returned="3000")
    assert am.deposits_held(book) == "0.00"
    _assert_books_balance(book)


@pytest.mark.django_db
def test_a_whole_deposit_can_be_kept_with_no_cash_moving_and_undone_with_a_reason(family_group, w):
    p, house = w
    t, dep = _rent(p, house, kind="deposit", amount="3000")
    book, bank = _book(p, family_group, house)
    rec.record_payment(actor=p["admin"], prop=house, payment_id=dep.id, account_id=bank.id)
    cash = keepers.balance(bank)
    with pytest.raises(ValidationPlatformError, match="why"):
        rec.return_deposit(actor=p["admin"], prop=house, tenancy_id=t.id, account_id=None, returned="0", kept="3000")
    with pytest.raises(ValidationPlatformError, match="held"):
        rec.return_deposit(actor=p["admin"], prop=house, tenancy_id=t.id, account_id=None, returned="0", kept="3500", reason="Damage")
    before = Transaction.objects.filter(entity=book).count()
    rec.return_deposit(actor=p["admin"], prop=house, tenancy_id=t.id, account_id=None, returned="0", kept="3000", reason="Broke the door")
    assert Transaction.objects.filter(entity=book).count() == before and keepers.balance(bank) == cash  # no cash moved
    assert am.deposits_held(book) == "0.00"
    assert Decimal(ledger.income_statement(book, TODAY.replace(day=1), TODAY)["total_income"]) == Decimal("3000.00")
    _assert_books_balance(book)
    with pytest.raises(ValidationPlatformError, match="held"):
        rec.return_deposit(actor=p["admin"], prop=house, tenancy_id=t.id, account_id=bank.id, returned="1")
    keep = house.tenancies.first().deposit_returns.get()
    with pytest.raises(PermissionDeniedError):
        rec.undo_keep(actor=p["kofi"], prop=house, return_id=keep.id, reason="Mistake")
    with pytest.raises(ValidationPlatformError, match="why"):
        rec.undo_keep(actor=p["admin"], prop=house, return_id=keep.id, reason="")
    rec.undo_keep(actor=p["admin"], prop=house, return_id=keep.id, reason="Tenant paid for the door")
    assert am.deposits_held(book) == "3000.00"
    with pytest.raises(ValidationPlatformError, match="already"):
        rec.undo_keep(actor=p["admin"], prop=house, return_id=keep.id, reason="Again")
    _assert_books_balance(book)


@pytest.mark.django_db
def test_a_deposit_receipt_cannot_be_undone_after_part_of_it_went_back(family_group, w):
    p, house = w
    t, dep = _rent(p, house, kind="deposit", amount="3000")
    book, bank = _book(p, family_group, house)
    tx = rec.record_payment(actor=p["admin"], prop=house, payment_id=dep.id, account_id=bank.id)
    rec.check_undo(tx)  # nothing paid back yet: fine
    back = rec.return_deposit(actor=p["admin"], prop=house, tenancy_id=t.id, account_id=bank.id, returned="1000")
    with pytest.raises(ValidationPlatformError, match="Part of this deposit was already paid back"):
        rec.check_undo(tx)
    rec.return_deposit(actor=p["admin"], prop=house, tenancy_id=t.id, account_id=None, returned="0", kept="500", reason="Cleaning")
    fin.change_transaction(actor=p["admin"], tx=back, action="reverse", reason="Wrong")
    with pytest.raises(ValidationPlatformError, match="paid back"):
        rec.check_undo(tx)  # the kept part still stands
    rec.check_undo(back)  # undoing a payback is always fine


@pytest.mark.django_db
def test_a_book_holding_a_deposit_cannot_be_left_and_old_books_never_count(family_group, w):
    p, house = w
    t, dep = _rent(p, house, kind="deposit", amount="1000")
    old, bank = _book(p, family_group, house)
    first = rec.record_payment(actor=p["admin"], prop=house, payment_id=dep.id, account_id=bank.id)
    move = lambda: am.set_book(actor=p["admin"], family=family_group, kind="property", area_id=house.id, create=True, name="New", reason="Tidier")  # noqa: E731
    with pytest.raises(ValidationPlatformError, match="holds a tenant's deposit"):
        move()
    with pytest.raises(ValidationPlatformError, match="holds a tenant's deposit"):
        am.remove_book(actor=p["admin"], family=family_group, kind="property", area_id=house.id, reason="Not needed")
    back = rec.return_deposit(actor=p["admin"], prop=house, tenancy_id=t.id, account_id=bank.id, returned="1000")
    new = move()
    bank2 = fin.add_account(actor=p["admin"], entity=new, name="Bank", currency="GHS", opening_balance="0", keeper=p["admin"])
    _, dep2 = _rent(p, house, kind="deposit", amount="1000")
    second = rec.record_payment(actor=p["admin"], prop=house, payment_id=dep2.id, account_id=bank2.id)
    assert [h["held"] for h in rec.items_for(house, new)["deposits_held"]] == ["1000.00"]  # what went back from the old book isn't taken off
    rec.check_undo(second)
    with pytest.raises(ValidationPlatformError, match="paid back"):
        rec.check_undo(first)
    with pytest.raises(ValidationPlatformError, match="no longer uses this book"):
        fin.change_transaction(actor=p["admin"], tx=back, action="reverse", reason="Wrong")
    _assert_books_balance(old)
    _assert_books_balance(new)


@pytest.mark.django_db
def test_a_business_cannot_leave_the_book_that_holds_its_propertys_deposit(family_group, w):
    p, house = w
    shop, book, bank = _shop_with_house(p, family_group, house)
    t, dep = _rent(p, house, kind="deposit", amount="1000")
    rec.record_payment(actor=p["admin"], prop=house, payment_id=dep.id, account_id=bank.id)
    assert rec.own_figures(house, book, {})["deposits_held"] == [{"currency": "GHS", "amount": "1000.00"}]
    with pytest.raises(ValidationPlatformError, match="holds a tenant's deposit"):
        am.remove_book(actor=p["kofi"], family=family_group, kind="business", area_id=shop.id, reason="Closing")
    with pytest.raises(ValidationPlatformError, match="holds a tenant's deposit"):  # a book of its own would leave it behind too
        am.set_book(actor=p["admin"], family=family_group, kind="property", area_id=house.id, create=True, name="Own")
    rec.return_deposit(actor=p["admin"], prop=house, tenancy_id=t.id, account_id=None, returned="0", kept="1000", reason="Damage")
    am.remove_book(actor=p["kofi"], family=family_group, kind="business", area_id=shop.id, reason="Closing")


@pytest.mark.django_db
def test_the_same_payback_sent_twice_is_recorded_once(family_group, w):
    p, house = w
    t, dep = _rent(p, house, kind="deposit", amount="1000")
    book, bank = _book(p, family_group, house)
    rec.record_payment(actor=p["admin"], prop=house, payment_id=dep.id, account_id=bank.id)
    pay = lambda: rec.return_deposit(actor=p["admin"], prop=house, tenancy_id=t.id, account_id=bank.id, returned="200")  # noqa: E731
    keep = lambda: rec.return_deposit(actor=p["admin"], prop=house, tenancy_id=t.id, account_id=None, returned="0", kept="100", reason="Paint")  # noqa: E731
    pay(), keep()
    for again in (pay, keep):
        with pytest.raises(ValidationPlatformError, match="just recorded"):
            again()
    assert am.deposits_held(book) == "700.00"


@pytest.mark.django_db
def test_records_made_from_the_house_cannot_be_corrected_in_finance(family_group, w):
    from apps.departments.finance import changes_correct as cc

    p, house = w
    t, pay = _rent(p, house)
    _, dep = _rent(p, house, kind="deposit", amount="3000")
    book, bank = _book(p, family_group, house)
    fix = _repair(p, house)
    txs = [rec.record_payment(actor=p["admin"], prop=house, payment_id=pay.id, account_id=bank.id),
           rec.record_payment(actor=p["admin"], prop=house, payment_id=dep.id, account_id=bank.id),
           rec.record_repair(actor=p["admin"], prop=house, request_id=fix.id, account_id=bank.id),
           rec.return_deposit(actor=p["admin"], prop=house, tenancy_id=t.id, account_id=bank.id, returned="100")]
    assert {x.source_type for x in txs} == {"rent", "deposit", "repair", "deposit_return"}
    for x in txs:
        with pytest.raises(ValidationPlatformError, match="Correct it there|came from"):
            cc.plan(p["admin"], "transaction", x, book, {"amount": "1"})


# --- a property that a business owns uses the business's book ---------------------------------------------------------------


def _shop_with_house(p, family_group, house):
    shop = bs.propose_business(account=p["kofi"], family_group=family_group, name="Shop", structure="llc")
    bs.review_registration(account=p["admin"], business=shop, decision="approve")
    book = fin.create_financial_entity(account=p["admin"], family_group=family_group, name="Shop secret book", entity_type="business")
    fin.grant_access(account=p["admin"], entity=book, grantee=p["kofi"], level=G.MANAGE)
    am.set_book(actor=p["kofi"], family=family_group, kind="business", area_id=shop.id, entity_id=book.id)  # kofi runs the shop
    bank = fin.add_account(actor=p["admin"], entity=book, name="Shop bank", currency="GHS", opening_balance="1000", keeper=p["admin"])
    type(house).objects.filter(pk=house.pk).update(ownership="business", business_id=shop.id)
    house.refresh_from_db()
    return shop, book, bank


@pytest.mark.django_db
def test_a_business_owned_house_shows_only_its_own_money_in_the_businesss_book(family_group, w, urls):
    p, house = w
    shop, book, bank = _shop_with_house(p, family_group, house)
    _, pay = _rent(p, house)
    fix = _repair(p, house, "400")
    ledger.ensure_chart(book)
    sales = book.ledger_accounts.filter(code="4200").first()
    fin.record_transaction(actor=p["admin"], entity=book, kind="income", amount="9999", date=TODAY, description="Shop sales", account_id=bank.id,
                           category_id=sales.id)
    rec.record_payment(actor=p["admin"], prop=house, payment_id=pay.id, account_id=bank.id)
    rec.record_repair(actor=p["admin"], prop=house, request_id=fix.id, account_id=bank.id)
    assert house.finance_entity_id is None  # nothing was written for it
    admin, esi = _client("admin", family_group), _client("esi", family_group)
    body = admin.get(f"/api/v1/finance/area-money/property/{house.id}/").json()
    assert body["shared"] is True and body["book"]["name"] == "Shop secret book"
    cur = body["figures"]["currencies"][0]
    assert Decimal(cur["in"]) == Decimal("1500") and Decimal(cur["out"]) == Decimal("400")  # not the shop's 9999
    assert body["figures"]["own"] is True
    assert {r["source"] for r in body["recent"]} == {"rent", "repair"} and "Shop sales" not in str(body)
    # esi sees the house but has no part in the shop's book: nothing of the book, not even its name
    seen = esi.get(f"/api/v1/finance/area-money/property/{house.id}/").json()
    assert seen["shared"] is True and seen["book"] == {"exists": True} and seen["figures"] is None and seen["recent"] is None
    assert "Shop secret book" not in str(seen) and str(book.id) not in str(seen)
    # giving the house its own book ends the sharing
    mine = am.set_book(actor=p["admin"], family=family_group, kind="property", area_id=house.id, create=True, name="Own")
    assert admin.get(f"/api/v1/finance/area-money/property/{house.id}/").json()["shared"] is False
    assert mine.id != book.id


@pytest.mark.django_db
def test_a_book_used_by_one_place_is_grouped_with_it_and_by_several_it_is_a_fund(family_group, w):
    p, house = w
    shop, book, _ = _shop_with_house(p, family_group, house)
    assert am.group_of(book) == "businesses"  # the property only follows its business's book: one place uses it
    type(house).objects.filter(pk=house.pk).update(finance_entity_id=book.id)  # now the property names the same book: stage 3, two places
    assert am.group_of(book) == "funds"


@pytest.mark.django_db
def test_create_a_book_is_offered_only_to_those_who_may_create_one(family_group, w, urls):
    p, house = w
    ps.grant_access(account=p["admin"], prop=house, grantee=p["yaw"], actions=["finance", "view"], purpose="Look after it")
    assert _client("yaw", family_group).get(f"/api/v1/finance/area-money/property/{house.id}/").json()["can_create"] is False
    assert _client("admin", family_group).get(f"/api/v1/finance/area-money/property/{house.id}/").json()["can_create"] is True


# --- repairs ----------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_finished_repair_is_recorded_once_as_property_and_maintenance(family_group, w):
    p, house = w
    book, bank = _book(p, family_group, house)
    fix = _repair(p, house, "400")
    open_job = ps.report_maintenance(account=p["admin"], prop=house, category="roofing", description="Roof")
    with pytest.raises(ValidationPlatformError, match="finished"):
        rec.record_repair(actor=p["admin"], prop=house, request_id=open_job.id, account_id=bank.id)
    tx = rec.record_repair(actor=p["admin"], prop=house, request_id=fix.id, account_id=bank.id)
    assert tx.category.name == "Property and maintenance" and tx.kind == "expense" and tx.amount == Decimal("400.00")
    with pytest.raises(ValidationPlatformError, match="already in Finance"):
        rec.record_repair(actor=p["admin"], prop=house, request_id=fix.id, account_id=bank.id)
    assert Transaction.objects.filter(source_type="repair").count() == 1
    with pytest.raises(PermissionDeniedError):
        rec.record_repair(actor=p["kofi"], prop=house, request_id=fix.id, account_id=bank.id)
    fin.change_transaction(actor=p["admin"], tx=tx, action="reverse", reason="Paid from the other account")
    assert [r["state"] for r in rec.items_for(house, book)["repairs"]] == ["not_yet"]
    rec.record_repair(actor=p["admin"], prop=house, request_id=fix.id, account_id=bank.id)
    _assert_books_balance(book)


@pytest.mark.django_db
def test_a_record_that_came_from_the_house_is_corrected_there_not_in_finance(family_group, w):
    p, house = w
    _, pay = _rent(p, house)
    book, bank = _book(p, family_group, house)
    tx = rec.record_payment(actor=p["admin"], prop=house, payment_id=pay.id, account_id=bank.id)
    # The correction rules refuse any record with a source of its own ("came from a payment, loan or investment").
    assert tx.source_type == "rent" and tx.source_type not in ("", "correction")


# --- two clicks at once (Postgres only: SQLite has no row locks) -----------------------------------------------------


@pytest.mark.skipif(connection.vendor != "postgresql", reason="Row locks only exist on Postgres.")
@pytest.mark.django_db(transaction=True)
def test_two_simultaneous_clicks_record_the_rent_once(family_group, w):
    import threading

    p, house = w
    _, pay = _rent(p, house)
    book, bank = _book(p, family_group, house)
    results = []

    def click():
        try:
            rec.record_payment(actor=p["admin"], prop=house, payment_id=pay.id, account_id=bank.id)
            results.append("ok")
        except ValidationPlatformError:
            results.append("refused")
        finally:
            connection.close()

    threads = [threading.Thread(target=click) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == ["ok", "refused"] and Transaction.objects.filter(source_type="rent").count() == 1


# --- the endpoints ----------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_the_endpoints_carry_the_same_rules(family_group, w, urls):
    p, house = w
    admin, esi = _client("admin", family_group), _client("esi", family_group)
    created = admin.post(f"/api/v1/finance/area-money/property/{house.id}/book/", {"action": "create", "name": "Book"}, format="json")
    assert created.status_code == 200 and created.json()["book"]["name"] == "Book"
    book = FinancialEntity.objects.get(name="Book")
    bank = fin.add_account(actor=p["admin"], entity=book, name="Bank", currency="GHS", opening_balance="100", keeper=p["admin"])
    assert esi.post(f"/api/v1/finance/area-money/property/{house.id}/book/", {"action": "remove", "reason": "x"}, format="json").status_code == 403
    _, pay = _rent(p, house)
    sec = admin.get(f"/api/v1/finance/area-money/property/{house.id}/").json()
    assert sec["rent"]["payments"][0]["state"] == "not_yet" and sec["book"]["can_record"] is True
    url = f"/api/v1/finance/area-money/property/{house.id}/payments/{pay.id}/record/"
    assert esi.post(url, {"account_id": str(bank.id)}, format="json").status_code == 403
    assert admin.post(url, {"account_id": str(bank.id)}, format="json").status_code == 201
    assert admin.post(url, {"account_id": str(bank.id)}, format="json").status_code == 400
    listed = admin.get("/api/v1/finance/area-money/books-to-use/").json()["books"]  # a book in use may now be shared, so it is still offered
    assert [(b["id"], b["used_by_places"]) for b in listed] == [(str(book.id), 1)]
    sec = admin.get(f"/api/v1/finance/area-money/property/{house.id}/").json()
    assert sec["figures"]["currencies"][0]["in"] == "1500.00" and sec["recent"][0]["source"] == "rent"
    history = admin.get("/api/v1/finance/history/?group=properties&period=all").json()
    rows = history["results"] if isinstance(history, dict) and "results" in history else history
    assert rows and all(r["fund_id"] == str(book.id) for r in rows)
    assert admin.get("/api/v1/finance/history/?group=funds&period=all").json() in ([], {"results": []}) or \
        all(r["fund_id"] != str(book.id) for r in (admin.get("/api/v1/finance/history/?group=funds&period=all").json() or []))
    assert admin.get("/api/v1/finance/history/?group=gardens").status_code == 400
