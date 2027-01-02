"""Marks: which place each piece of money belongs to. Exact sums, posted records only, currencies never mixed, and nothing
private shown to someone who may not see it."""

import datetime
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.departments.businesses import services as bs
from apps.departments.finance import area_money as am
from apps.departments.finance import ledger, marks
from apps.departments.finance import services as fin
from apps.departments.finance.models import ExchangeRate, FinancialAccessGrant, Transaction
from apps.departments.finance.models_marks import MoneyMark
from apps.departments.properties import services as ps
from apps.departments.properties.tests.test_property_stage1 import _grant, _member
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

G = FinancialAccessGrant.AccessLevel
TODAY = timezone.localdate()
D = Decimal


@pytest.fixture
def w(family_group):
    """admin runs the places and the fund; yaw manages the fund only; kofi has no roles at all; ada owns a private shop."""
    p = {n: _member(n, family_group) for n in ("admin", "yaw", "kofi", "ada", "nana")}
    _grant(p["admin"], family_group, ps.PERM_ADMIN, bs.PERM_ADMIN, bs.PERM_VERIFY, fin.PERM_CREATE_COLLECTIVE)
    shop = bs.propose_business(account=p["nana"], family_group=family_group, name="Corner Shop", structure="llc")
    bs.review_registration(account=p["admin"], business=shop, decision="approve")
    house = ps.propose_property(account=p["nana"], family_group=family_group, name="East Legon House", city="Accra")
    ps.review_registration(account=p["admin"], prop=house, decision="approve")
    fund = fin.create_financial_entity(account=p["admin"], family_group=family_group, name="Family fund", entity_type="family_fund")
    bank = fin.add_account(actor=p["admin"], entity=fund, name="Bank", currency="GHS", opening_balance="10000", keeper=p["admin"])
    fin.grant_access(account=p["admin"], entity=fund, grantee=p["yaw"], level=G.MANAGE)
    fin.grant_access(account=p["admin"], entity=fund, grantee=p["nana"], level=G.MANAGE)
    am.set_book(actor=p["nana"], family=family_group, kind="business", area_id=shop.id, entity_id=fund.id)
    am.set_book(actor=p["admin"], family=family_group, kind="property", area_id=house.id, entity_id=fund.id)
    ExchangeRate.objects.create(family_group=family_group, from_currency="USD", to_currency="GHS", rate=D("12"), as_of=TODAY - datetime.timedelta(days=500))
    return {"p": p, "shop": shop, "house": house, "fund": fund, "bank": bank, "family": family_group}


def _tx(w, kind="expense", amount="100", marks_rows=None, actor="admin", description="Cement"):
    book = w["fund"]
    cat = book.ledger_accounts.filter(kind="expense" if kind == "expense" else "income", is_archived=False).first()
    tx = fin.record_transaction(actor=w["p"][actor], entity=book, kind=kind, amount=amount, date=TODAY, description=description,
                                account_id=w["bank"].id, category_id=cat.id, allow_duplicate=True)
    if marks_rows is not None:
        marks.set_marks(actor=w["p"][actor], carrier=tx, rows=marks_rows)
    return tx


def _row(kind, obj, amount=None):
    return {"target_type": kind, "target_id": obj.id, "amount": amount}


# --- exact sums ---------------------------------------------------------------------------------------------------------------


def test_a_part_payment_takes_its_proportion_and_the_pennies_settle_on_the_last_row():
    out = marks.split_amounts([D("33.33"), D("33.33"), D("33.34")], D("100.00"), D("50.00"))
    assert sum(out) == D("50.00") and out == [D("16.66"), D("16.66"), D("16.68")]
    assert marks.split_amounts([D("10.00")], D("30.00"), D("10.00")) == [D("3.33")]
    assert marks.split_amounts([D("10.00"), D("5.00")], D("15.00"), D("15.00")) == [D("10.00"), D("5.00")]  # all of it moves on: as it is
    # never above what moved, whatever the pennies
    for amount in ("0.01", "0.02", "7.77", "33.33", "99.99"):
        parts = [D("0.34"), D("0.33"), D("0.33"), D("1.00")]
        assert sum(marks.split_amounts(parts, D("2.00"), D(amount))) <= D(amount)


@pytest.mark.django_db
def test_a_split_never_adds_up_to_more_than_the_record(w):
    tx = _tx(w, amount="100.00")
    shop, house = w["shop"], w["house"]
    rows = marks.set_marks(actor=w["p"]["admin"], carrier=tx, rows=[_row("business", shop, "60.50"), _row("property", house, "39.50")])
    assert sum(m.amount for m in rows) == D("100.00")
    with pytest.raises(ValidationPlatformError, match="more than"):
        marks.set_marks(actor=w["p"]["admin"], carrier=tx, rows=[_row("business", shop, "60.50"), _row("property", house, "39.51")])
    assert sum(m.amount for m in marks.marks_of(tx)) == D("100.00")  # the refused change left it as it was
    with pytest.raises(ValidationPlatformError):
        marks.set_marks(actor=w["p"]["admin"], carrier=tx, rows=[_row("business", shop, "10"), _row("business", shop, "10")])
    with pytest.raises(ValidationPlatformError):
        marks.set_marks(actor=w["p"]["admin"], carrier=tx, rows=[_row("business", shop, "0")])
    with pytest.raises(ValidationPlatformError):
        marks.set_marks(actor=w["p"]["admin"], carrier=tx, rows=[_row("business", shop), _row("property", house)])  # an amount for each


@pytest.mark.django_db
def test_no_amount_on_the_only_row_means_all_of_it_and_an_empty_list_clears(w):
    tx = _tx(w, amount="80.25", marks_rows=[_row("business", w["shop"])])
    assert [m.amount for m in marks.marks_of(tx)] == [D("80.25")]
    assert marks.set_marks(actor=w["p"]["admin"], carrier=tx, rows=[]) == []


# --- who may mark, and where --------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_only_someone_who_runs_the_place_or_records_in_its_book_may_mark_it(w):
    shop = w["shop"]
    assert marks.may_mark(w["p"]["admin"], "business", shop.id)
    assert marks.may_mark(w["p"]["yaw"], "business", shop.id)  # manages its book
    assert not marks.may_mark(w["p"]["kofi"], "business", shop.id)  # a member with no roles
    assert not marks.may_mark(w["p"]["admin"], "business", "not-an-id") and not marks.may_mark(w["p"]["admin"], "deal", shop.id)
    tx = _tx(w, amount="10")
    with pytest.raises(PermissionDeniedError):
        marks.set_marks(actor=w["p"]["kofi"], carrier=tx, rows=[_row("business", shop)])
    assert marks.marks_of(tx) == []


@pytest.mark.django_db
def test_a_place_is_marked_only_in_the_book_it_chose(w):
    other = fin.create_financial_entity(account=w["p"]["admin"], family_group=w["family"], name="Other fund", entity_type="family_fund")
    acct = fin.add_account(actor=w["p"]["admin"], entity=other, name="Bank", currency="GHS", opening_balance="500", keeper=w["p"]["admin"])
    cat = other.ledger_accounts.filter(kind="expense").first()
    tx = fin.record_transaction(actor=w["p"]["admin"], entity=other, kind="expense", amount="5", date=TODAY, description="x", account_id=acct.id, category_id=cat.id)
    with pytest.raises(ValidationPlatformError, match="another book"):
        marks.set_marks(actor=w["p"]["admin"], carrier=tx, rows=[_row("business", w["shop"])])


@pytest.mark.django_db
def test_a_family_place_never_sits_in_a_personal_book_and_a_private_one_only_in_its_owners(w, family_group):
    p = w["p"]
    mine = fin.create_financial_entity(account=p["nana"], family_group=family_group, name="Mine", entity_type="person")
    with pytest.raises(ValidationPlatformError, match="personal"):
        am.set_book(actor=p["nana"], family=family_group, kind="business", area_id=w["shop"].id, entity_id=mine.id)
    private = bs.propose_business(account=p["ada"], family_group=family_group, name="Ada Secret Shop", ownership_choice="private")
    ada_book = fin.create_financial_entity(account=p["ada"], family_group=family_group, name="Ada", entity_type="person")
    am.set_book(actor=p["ada"], family=family_group, kind="business", area_id=private.id, entity_id=ada_book.id)  # her own personal book: allowed
    private.refresh_from_db()
    assert private.finance_entity_id == ada_book.id
    with pytest.raises(PermissionDeniedError):  # someone else's personal book never
        am.set_book(actor=p["ada"], family=family_group, kind="business", area_id=private.id, entity_id=mine.id)


@pytest.mark.django_db
def test_a_private_place_reads_a_private_business_to_anyone_who_cannot_see_it(w, family_group):
    p = w["p"]
    private = bs.propose_business(account=p["ada"], family_group=family_group, name="Ada Secret Shop", ownership_choice="private")
    ada_book = fin.create_financial_entity(account=p["ada"], family_group=family_group, name="Ada", entity_type="person")
    am.set_book(actor=p["ada"], family=family_group, kind="business", area_id=private.id, entity_id=ada_book.id)
    acct = fin.add_account(actor=p["ada"], entity=ada_book, name="Cash", account_type="cash", currency="GHS", opening_balance="100")
    cat = ada_book.ledger_accounts.filter(kind="expense").first()
    tx = fin.record_transaction(actor=p["ada"], entity=ada_book, kind="expense", amount="30", date=TODAY, description="Stock", account_id=acct.id, category_id=cat.id)
    marks.set_marks(actor=p["ada"], carrier=tx, rows=[_row("business", private)])
    assert marks.rows_for(tx, p["ada"])[0]["name"] == "Ada Secret Shop" and marks.rows_for(tx, p["ada"])[0]["target_id"] == str(private.id)
    for who in ("kofi", "admin", "yaw"):
        seen = marks.rows_for(tx, p[who])[0]
        assert seen["name"] == "a private business" and seen["target_id"] is None and "Secret" not in str(seen)
    with pytest.raises(PermissionDeniedError):
        marks.figures("business", private.id, p["kofi"], {"period": "all"})
    # and a book viewer who cannot see the place cannot take marks off it
    fin.grant_access(account=p["ada"], entity=ada_book, grantee=p["yaw"], level=G.MANAGE)
    before = marks.marks_of(tx)
    marks.set_marks(actor=p["yaw"], carrier=tx, rows=[])
    assert marks.marks_of(tx) == before


# --- what counts --------------------------------------------------------------------------------------------------------------


def _fig(w, kind, obj, who="admin"):
    return marks.figures(kind, obj.id, w["p"][who], {"period": "all"})


@pytest.mark.django_db
def test_figures_count_only_posted_income_and_costs_of_the_place(w):
    shop, house = w["shop"], w["house"]
    _tx(w, "income", "500.00", [_row("business", shop)], description="Sales")
    _tx(w, "expense", "120.00", [_row("business", shop, "70.00"), _row("property", house, "50.00")], description="Mixed bill")
    got = _fig(w, "business", shop)["currencies"]
    assert got == [{"currency": "GHS", "in": "500.00", "out": "70.00", "ended_with": "430.00"}]
    assert _fig(w, "property", house)["currencies"][0]["out"] == "50.00"
    assert marks.figures("business", shop.id, w["p"]["kofi"], {"period": "all"})["currencies"]  # a member sees what a place shows them


@pytest.mark.django_db
def test_transfers_deposits_and_waiting_or_reversed_records_never_count(w):
    shop = w["shop"]
    second = fin.add_account(actor=w["p"]["admin"], entity=w["fund"], name="Cash", account_type="cash", currency="GHS", opening_balance="0", keeper=w["p"]["admin"])
    xfer = fin.record_transaction(actor=w["p"]["admin"], entity=w["fund"], kind="transfer", amount="50", date=TODAY, description="Move",
                                  account_id=w["bank"].id, to_account_id=second.id)
    marks.set_marks(actor=w["p"]["admin"], carrier=xfer, rows=[_row("business", shop)])
    opening = Transaction.objects.filter(entity=w["fund"], kind="opening_balance").first()
    MoneyMark.objects.create(entity=w["fund"], carrier_type="transaction", carrier_id=opening.id, target_type="business", target_id=shop.id, amount="10")
    deposit_cat = ledger.system_account(w["fund"], "deposits_held")
    dep = Transaction.objects.create(entity=w["fund"], kind="income", status="settled", date=TODAY, amount=D("300"), currency="GHS", description="Deposit",
                                     account=w["bank"], category=deposit_cat, created_by=w["p"]["admin"])
    MoneyMark.objects.create(entity=w["fund"], carrier_type="transaction", carrier_id=dep.id, target_type="business", target_id=shop.id, amount="300")
    waiting = _tx(w, "expense", "40", [_row("business", shop)])
    Transaction.objects.filter(pk=waiting.pk).update(status="awaiting")
    sold = _tx(w, "income", "60", [_row("business", shop)])
    assert _fig(w, "business", shop)["currencies"] == [{"currency": "GHS", "in": "60.00", "out": "0.00", "ended_with": "60.00"}]
    Transaction.objects.filter(pk=sold.pk).update(status="reversed")  # a reversed record stops counting by itself
    assert _fig(w, "business", shop)["currencies"] == []


@pytest.mark.django_db
def test_a_part_counts_in_its_property_once(w):
    from apps.departments.properties.models import PropertyComponent

    house = w["house"]
    flat = PropertyComponent.objects.create(property=house, name="Flat 2", component_type="unit")
    tx = _tx(w, "expense", "100", [_row("property", house, "40"), _row("part", flat, "60")])
    assert _fig(w, "property", house)["currencies"][0]["out"] == "100.00"
    assert _fig(w, "part", flat)["currencies"][0]["out"] == "60.00"
    assert marks.rows_for(tx, w["p"]["admin"])[1]["name"] == "Flat 2, East Legon House"


@pytest.mark.django_db
def test_figures_are_per_currency_and_only_this_period(w):
    shop = w["shop"]
    usd = fin.add_account(actor=w["p"]["admin"], entity=w["fund"], name="Dollars", currency="USD", opening_balance="1000", keeper=w["p"]["admin"])
    cat = w["fund"].ledger_accounts.filter(kind="expense").first()
    t = fin.record_transaction(actor=w["p"]["admin"], entity=w["fund"], kind="expense", amount="10", date=TODAY, description="Import", account_id=usd.id, category_id=cat.id)
    marks.set_marks(actor=w["p"]["admin"], carrier=t, rows=[_row("business", shop)])
    old = _tx(w, "expense", "7", [_row("business", shop)])
    Transaction.objects.filter(pk=old.pk).update(date=TODAY - datetime.timedelta(days=400))
    rows = {r["currency"]: r for r in _fig(w, "business", shop)["currencies"]}
    assert rows["USD"]["out"] == "10.00" and rows["GHS"]["out"] == "7.00"
    this_month = marks.figures("business", shop.id, w["p"]["admin"], {"period": "this_year"})["currencies"]
    assert {r["currency"]: r["out"] for r in this_month} == {"USD": "10.00"} or {r["currency"]: r["out"] for r in this_month}.get("GHS") != "7.00"


# --- a record becoming another ------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_carry_copies_marks_in_proportion_and_never_across_currencies_or_twice(w):
    shop, house = w["shop"], w["house"]
    old = _tx(w, "expense", "100.00", [_row("business", shop, "33.33"), _row("property", house, "66.67")])
    new = _tx(w, "expense", "50.00")
    marks.carry(old, new, amount=D("50.00"))
    got = marks.marks_of(new)
    assert sum(m.amount for m in got) == D("50.00") and all(m.amount > 0 for m in got)
    marks.carry(old, new)  # again: the new one already has marks
    assert len(marks.marks_of(new)) == 2
    usd = fin.add_account(actor=w["p"]["admin"], entity=w["fund"], name="Dollars", currency="USD", opening_balance="1000", keeper=w["p"]["admin"])
    cat = w["fund"].ledger_accounts.filter(kind="expense").first()
    dollars = fin.record_transaction(actor=w["p"]["admin"], entity=w["fund"], kind="expense", amount="10", date=TODAY, description="Imp", account_id=usd.id, category_id=cat.id)
    marks.carry(old, dollars)
    assert marks.marks_of(dollars) == []


@pytest.mark.django_db
def test_marks_follow_a_payment_into_its_transaction_and_a_refused_mark_makes_no_payment(w):
    p, shop, house = w["p"], w["shop"], w["house"]
    fin.grant_access(account=p["admin"], entity=w["fund"], grantee=p["yaw"], level=G.APPROVE)
    cat = w["fund"].ledger_accounts.filter(kind="expense").first()
    pay = fin.prepare_payment(actor=p["admin"], entity=w["fund"], kind="vendor", amount="200", from_account_id=w["bank"].id, payee="Builder",
                              description="Roof", category_id=cat.id, marks_rows=[_row("business", shop, "120.00"), _row("property", house, "80.00")])
    assert sorted(m.amount for m in marks.marks_of(pay)) == [D("80.00"), D("120.00")]
    fin.decide_payment(actor=p["yaw"], payment=pay, decision="approved")
    fin.change_payment(actor=p["admin"], payment=pay, action="settle")
    tx = Transaction.objects.get(source_type="payment", source_id=str(pay.id))
    assert sorted(m.amount for m in marks.marks_of(tx)) == [D("80.00"), D("120.00")]
    assert _fig(w, "business", shop)["currencies"][0]["out"] == "120.00"
    # a mark the person may not make refuses the whole payment: nothing half made
    before = type(pay).objects.count()
    with pytest.raises(PermissionDeniedError):
        fin.prepare_payment(actor=p["admin"], entity=w["fund"], kind="vendor", amount="5", from_account_id=w["bank"].id, payee="x",
                            description="y", category_id=cat.id, marks_rows=[{"target_type": "business", "target_id": "00000000-0000-0000-0000-000000000000", "amount": None}])
    assert type(pay).objects.count() == before


@pytest.mark.django_db
def test_marks_follow_an_expense_claim_into_its_reimbursement(w):
    p, shop = w["p"], w["shop"]
    fin.grant_access(account=p["admin"], entity=w["fund"], grantee=p["yaw"], level=G.APPROVE)
    cat = w["fund"].ledger_accounts.filter(kind="expense").first()
    claim = fin.submit_claim(actor=p["kofi"], entity=w["fund"], category_id=cat.id, amount="100", spent_on=TODAY, description="Paint",
                             marks_rows=None)
    marks.set_marks(actor=p["admin"], carrier=claim, rows=[_row("business", shop)])
    fin.review_claim(actor=p["yaw"], claim=claim, decision="partial", reason="Only some", approved_amount="40.00", pay_from_account_id=w["bank"].id)
    claim.refresh_from_db()
    # the reimbursement takes its proportion: 40 of 100
    assert [m.amount for m in marks.marks_of(claim.payment)] == [D("40.00")]


@pytest.mark.django_db
def test_marks_follow_a_regular_payment_into_each_date_paid_and_a_part_payment_takes_its_part(w):
    from apps.departments.finance import recurring

    p, shop, house = w["p"], w["shop"], w["house"]
    cat = w["fund"].ledger_accounts.filter(kind="expense").first()
    plan = recurring.create(actor=p["admin"], entity=w["fund"], name="Guard", payee="G", amount="100.00", frequency="monthly", starts_on=TODAY,
                            account_id=w["bank"].id, category_id=cat.id,
                            marks_rows=[_row("business", shop, "60.00"), _row("property", house, "40.00")])
    due = plan.dues.first()
    recurring.mark_paid(actor=p["admin"], due=due, amount="50.00", reason="Half now")
    tx = Transaction.objects.get(source_type="payment_due", source_id=str(due.id))
    got = marks.marks_of(tx)
    assert sum(m.amount for m in got) == D("50.00") and sorted(m.amount for m in got) == [D("20.00"), D("30.00")]
    recurring.change(actor=p["admin"], plan=plan, changes={"amount": "50.00"}, reason="Smaller")
    assert sum(m.amount for m in marks.marks_of(plan)) == D("50.00")


# --- review findings: private books, hidden names, erasing -------------------------------------------------------------------


@pytest.mark.django_db
def test_only_the_owner_chooses_a_private_places_book_not_an_administrator_the_owner_added(w, family_group):
    p = w["p"]
    private = bs.propose_business(account=p["ada"], family_group=family_group, name="Ada Secret Shop", ownership_choice="private")
    bs.add_member(account=p["ada"], business=private, member=p["admin"], role="administrator")
    ada_book = am.set_book(actor=p["ada"], family=family_group, kind="business", area_id=private.id, create=True, name="Shop")
    for act in (lambda: am.set_book(actor=p["admin"], family=family_group, kind="business", area_id=private.id, create=True, name="Mine now"),
                lambda: am.set_book(actor=p["admin"], family=family_group, kind="business", area_id=private.id, entity_id=w["fund"].id, reason="x"),
                lambda: am.remove_book(actor=p["admin"], family=family_group, kind="business", area_id=private.id, reason="x")):
        with pytest.raises(PermissionDeniedError):
            act()
    private.refresh_from_db()
    assert private.finance_entity_id == ada_book.id
    for who, allowed in (("ada", True), ("admin", False)):
        sec = am.section(actor=p[who], family=family_group, kind="business", area_id=private.id, params={})
        assert sec["can_link"] is allowed and sec["can_create"] is allowed
    assert am.books_to_use(p["admin"], family_group, "business", private.id) == []
    assert {b["id"] for b in am.books_to_use(p["ada"], family_group, "business", private.id)} == {str(ada_book.id)}


@pytest.mark.django_db
def test_a_hidden_places_name_is_scrubbed_from_counterparty_and_payee_and_never_found_by_search(w, family_group):
    from apps.departments.finance import views as fv
    from apps.departments.finance.private_names import search_filter

    p = w["p"]
    private = bs.propose_business(account=p["ada"], family_group=family_group, name="Ada Secret Shop", ownership_choice="private")
    fin.grant_access(account=p["admin"], entity=w["fund"], grantee=p["kofi"], level=G.VIEW)
    cat = w["fund"].ledger_accounts.filter(kind="expense").first()
    tx = fin.record_transaction(actor=p["admin"], entity=w["fund"], kind="expense", amount="5", date=TODAY, description="Stock for Ada Secret Shop",
                                account_id=w["bank"].id, category_id=cat.id, counterparty="Ada Secret Shop Ltd")
    mine = fv.tx_dict(Transaction.objects.get(pk=tx.pk), p["ada"])
    assert "Ada Secret Shop" in mine["counterparty"] and "Ada Secret Shop" in mine["description"]
    seen = fv.tx_dict(Transaction.objects.get(pk=tx.pk), p["kofi"])
    assert "Secret" not in str(seen) and "a private business" in seen["counterparty"]
    fin.grant_access(account=p["admin"], entity=w["fund"], grantee=p["yaw"], level=G.APPROVE)
    pay = fin.prepare_payment(actor=p["admin"], entity=w["fund"], kind="vendor", amount="9", from_account_id=w["bank"].id, payee="Ada Secret Shop",
                              description="Roof", category_id=cat.id)
    assert "Secret" not in str(fv.payment_dict(pay, p["kofi"])) and fv.payment_dict(pay, p["ada"])["payee"] == "Ada Secret Shop"
    # searching for the hidden name finds nothing for someone who can't see it, and finds it for its owner
    qs = Transaction.objects.filter(entity=w["fund"])
    assert search_filter(qs, "secret shop", p["kofi"], family_group).count() == 0
    assert search_filter(qs, "Ada", p["kofi"], family_group).count() == 0
    assert search_filter(qs, "secret shop", p["ada"], family_group).count() == 1
    assert search_filter(qs, "stock", p["kofi"], family_group).count() == 1  # an ordinary word still matches


@pytest.mark.django_db
def test_the_csv_and_the_history_do_not_name_a_hidden_place(w, family_group):
    from apps.departments.finance.views import TransactionExportView
    from rest_framework.test import APIRequestFactory, force_authenticate

    p = w["p"]
    bs.propose_business(account=p["ada"], family_group=family_group, name="Ada Secret Shop", ownership_choice="private")
    fin.grant_access(account=p["admin"], entity=w["fund"], grantee=p["kofi"], level=G.VIEW)
    cat = w["fund"].ledger_accounts.filter(kind="expense").first()
    fin.record_transaction(actor=p["admin"], entity=w["fund"], kind="expense", amount="5", date=TODAY, description="Ada Secret Shop stock",
                           account_id=w["bank"].id, category_id=cat.id, counterparty="Ada Secret Shop")
    req = APIRequestFactory().get("/x", HTTP_X_FAMILY_GROUP_ID=str(family_group.id))
    force_authenticate(req, user=p["kofi"])
    body = TransactionExportView.as_view()(req, entity_id=w["fund"].id).content.decode()
    assert "Secret" not in body and "a private business" in body
    from apps.departments.properties.tests.test_property_stage1 import _client

    hist = _client("kofi", family_group).get("/api/v1/finance/history/")
    assert hist.status_code == 200 and "Secret" not in hist.content.decode()


@pytest.mark.django_db
def test_a_place_with_a_mark_is_never_erased(w):
    from apps.departments.places.history import _has_marks as has_records  # the other related tables are the places' own business

    shop, house = w["shop"], w["house"]
    assert not has_records(shop) and not has_records(house)
    _tx(w, "income", "10", [_row("business", shop)])
    assert has_records(shop) and not has_records(house)
    from apps.departments.properties.models import PropertyComponent

    flat = PropertyComponent.objects.create(property=house, name="Flat", component_type="unit")
    _tx(w, "expense", "10", [_row("part", flat)])
    assert has_records(house)


@pytest.mark.django_db
def test_every_book_gets_the_two_deal_accounts_with_unused_codes(w):
    book = w["fund"]
    a, b = ledger.system_account(book, "deals_in_progress"), ledger.system_account(book, "held_for_partners")
    assert (a.kind, a.code) == ("asset", "1500") and (b.kind, b.code) == ("liability", "2160")
    codes = [c for c, *_ in ledger.DEFAULT_CHART]
    assert len(codes) == len(set(codes)) and not any(c.startswith(("49", "59")) for c in ("1500", "2160"))


@pytest.mark.django_db
def test_a_private_deals_name_reads_a_private_deal_to_someone_let_into_the_owners_book(family_group):
    from apps.departments.deals.tests.helpers import new_deal, personal_book
    from apps.departments.finance import views as fv
    from apps.departments.finance.private_names import scrub

    owner, other, deal_partner = (_member(n, family_group) for n in ("dora", "eli", "fay"))
    book, bank = personal_book(owner, family_group)
    fin.grant_access(account=owner, entity=book, grantee=other, level=G.VIEW)  # an adult let into the owner's book
    deal = new_deal(owner, family_group, ownership="private", name="Quiet Land Deal", entity_id=str(book.id), account_id=str(bank.id))
    cat = book.ledger_accounts.filter(kind="expense").first()
    tx = fin.record_transaction(actor=owner, entity=book, kind="expense", amount="5", date=TODAY, description="Put into a deal: Quiet Land Deal",
                                account_id=bank.id, category_id=cat.id, counterparty="Quiet Land Deal")
    tx = Transaction.objects.get(pk=tx.pk)
    assert "Quiet Land Deal" in fv.tx_dict(tx, owner)["description"]
    seen = fv.tx_dict(tx, other)
    assert "Quiet" not in str(seen) and "a private deal" in seen["description"] and "a private deal" in seen["counterparty"]
    assert scrub("Quiet Land Deal", other, family_group) == "a private deal"
    from apps.departments.finance.private_names import search_filter

    assert search_filter(Transaction.objects.filter(entity=book), "quiet land", other, family_group).count() == 0
    assert search_filter(Transaction.objects.filter(entity=book), "quiet land", owner, family_group).count() == 1
    assert deal.name == "Quiet Land Deal"
