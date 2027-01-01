"""The data migration that marks records made before marks existed: counts, repeatable, never a whole family fund, and every book's and
place's totals the same before and after."""

from decimal import Decimal

import pytest

from apps.departments.finance import area_money as am
from apps.departments.finance import area_money_records as rec
from apps.departments.finance import ledger, marks_existing
from apps.departments.finance import services as fin
from apps.departments.finance.models_marks import MoneyMark

from .test_area_money import TODAY, _book, _rent, _repair, _shop_with_house, w  # noqa: F401


def _income(p, book, bank, amount, code="4200"):
    ledger.ensure_chart(book)
    cat = book.ledger_accounts.filter(code=code).first()
    return fin.record_transaction(actor=p["admin"], entity=book, kind="income", amount=amount, date=TODAY, description="Sales",
                                  account_id=bank.id, category_id=cat.id, allow_duplicate=True)


def _spend(p, book, bank, amount):
    cat = book.ledger_accounts.filter(code="5990").first()
    return fin.record_transaction(actor=p["admin"], entity=book, kind="expense", amount=amount, date=TODAY, description="Cost",
                                  account_id=bank.id, category_id=cat.id, allow_duplicate=True)


@pytest.mark.django_db
def test_every_books_and_places_totals_are_the_same_before_and_after(family_group, w):
    p, house = w
    book, bank = _book(p, family_group, house)  # the house's own book
    _income(p, book, bank, "200")
    _, pay = _rent(p, house)
    rec.record_payment(actor=p["admin"], prop=house, payment_id=pay.id, account_id=bank.id)
    fix = _repair(p, house, "400")
    rec.record_repair(actor=p["admin"], prop=house, request_id=fix.id, account_id=bank.id)
    # a second property that keeps its money in a business's book, and the business's own sales
    house2 = type(house).objects.create(family_group=family_group, name="Second house", city="Accra", ownership="business")
    shop, shop_book, shop_bank = _shop_with_house(p, family_group, house2)
    _income(p, shop_book, shop_bank, "9999")
    _spend(p, shop_book, shop_bank, "120.50")
    MoneyMark.objects.all().delete()  # as the data was before marks existed
    before = marks_existing.snapshot(legacy=True)
    counts = marks_existing.mark_existing()
    assert counts["books_made_for_one_place"] >= 2 and counts["transactions_marked"] == 3 and counts["rent"] == 1 and counts["repairs"] == 1
    after = marks_existing.snapshot(legacy=False)
    assert before.keys() == after.keys() and before == after
    # repeatable: nothing changes the second time
    again = marks_existing.mark_existing()
    assert again["transactions_marked"] == 0 and again["rent"] == 0 and again["repairs"] == 0
    assert marks_existing.snapshot(legacy=False) == after
    assert marks_existing.rehearse()["differences"] == []
    # no mark is ever above its record, and the dry run leaves nothing behind
    from apps.departments.finance.models import Transaction

    for m in MoneyMark.objects.all():
        assert m.amount <= Transaction.objects.get(id=m.carrier_id).amount
    n = MoneyMark.objects.count()
    MoneyMark.objects.all().delete()
    marks_existing.mark_existing(dry_run=True)
    assert MoneyMark.objects.count() == 0 and n > 0


@pytest.mark.django_db
def test_a_whole_family_fund_is_never_marked_only_rent_and_repairs_are(family_group, w):
    p, house = w
    fund = fin.create_financial_entity(account=p["admin"], family_group=family_group, name="Family fund", entity_type="family_fund")
    bank = fin.add_account(actor=p["admin"], entity=fund, name="Bank", currency="GHS", opening_balance="1000")
    am.set_book(actor=p["admin"], family=family_group, kind="property", area_id=house.id, entity_id=fund.id)
    stray = _income(p, fund, bank, "777")
    _, pay = _rent(p, house)
    rec.record_payment(actor=p["admin"], prop=house, payment_id=pay.id, account_id=bank.id)
    MoneyMark.objects.all().delete()
    counts = marks_existing.mark_existing()
    assert counts["places_on_a_family_fund"] == 1 and counts["rent"] == 1 and counts["transactions_marked"] == 0
    assert not MoneyMark.objects.filter(carrier_id=stray.id).exists()


@pytest.mark.django_db
def test_the_migration_function_runs_on_the_models_a_migration_gives_it(family_group, w):
    from django.apps import apps

    p, house = w
    book, bank = _book(p, family_group, house)
    _income(p, book, bank, "50")
    MoneyMark.objects.all().delete()
    counts = marks_existing.mark_existing(models=marks_existing.historical_models(apps))
    assert counts["transactions_marked"] == 1
    assert MoneyMark.objects.get().amount == Decimal("50.00")
