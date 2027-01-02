"""Paying against agreed building costs: never more than is left, never twice, keepers, closed months, undo, and the book balancing."""

from decimal import Decimal

import pytest

from apps.departments.finance import services as fin
from apps.departments.finance.models import Transaction
from apps.departments.places.models import PlaceRequest
from apps.departments.properties import building as b
from apps.departments.properties import building_money as bm
from apps.departments.properties.models_building import BuildPayment
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

from .building_setup import (TODAY, agreed_cost, balanced, build_family, close_month, cost, family_house, give, house_book, last_month, manage,
                             pay, project, stage)

pytestmark = pytest.mark.django_db


@pytest.fixture
def w(family_group):
    p = build_family(family_group)
    prop = family_house(p, family_group)
    give(p, prop, "kofi", ["edit", "view"])
    give(p, prop, "esi", ["finance", "view"])
    book, bank = house_book(p, family_group, prop, keeper=p["esi"])
    manage(book, p["esi"], p["boss"])
    proj = project(p, prop)
    st = stage(p, prop, proj)
    return {"p": p, "prop": prop, "book": book, "bank": bank, "proj": proj, "st": st, "fg": family_group, "c": agreed_cost(p, prop, st, amount="800")}


def _cash(bank):
    from apps.departments.finance import keepers

    return keepers.balance(type(bank).objects.get(pk=bank.pk))


def _asset(book):
    from apps.departments.finance import ledger

    return ledger.balances(book).get(ledger.system_account(book, "property_building").id, Decimal("0.00"))


def test_paying_makes_a_finance_record_out_to_the_building_asset_and_never_a_running_cost(w):
    p, prop, book, bank, c = w["p"], w["prop"], w["book"], w["bank"], w["c"]
    one = pay(p, prop, c, "esi", "300", bank)
    tx = Transaction.objects.get(id=one.finance_transaction_id)
    assert (tx.source_type, tx.source_id, tx.kind, tx.status) == ("building", str(one.id), "expense", "settled")
    assert tx.category.system_role == "property_building" and tx.category.kind == "asset"
    assert _cash(bank) == 100000 - 300 and _asset(book) == 300
    balanced(book)
    # not a running cost: the month's "spent" and the property's own costs do not hold it
    assert fin.month_summary(book)["spent"] == "0.00"
    from apps.departments.finance import marks

    figures = marks.figures("property", prop.id, p["boss"], {"period": "all"})
    assert all(Decimal(r["out"]) == 0 for r in figures["currencies"])
    assert bm.spent(prop) == [{"currency": "GHS", "amount": "300.00"}]


def test_never_more_than_is_left_of_the_cost(w):
    p, prop, bank, c = w["p"], w["prop"], w["bank"], w["c"]
    pay(p, prop, c, "esi", "500", bank)
    with pytest.raises(ValidationPlatformError, match="Only GHS 300.00 is left"):
        pay(p, prop, c, "esi", "300.01", bank)
    pay(p, prop, c, "esi", "300", bank, day=TODAY.replace(day=1))
    with pytest.raises(ValidationPlatformError, match="Nothing is left"):
        pay(p, prop, c, "esi", "1", bank)
    assert _asset(w["book"]) == 800
    balanced(w["book"])


def test_a_double_tap_pays_once(w):
    p, prop, bank, c = w["p"], w["prop"], w["bank"], w["c"]
    pay(p, prop, c, "esi", "300", bank)
    with pytest.raises(ValidationPlatformError, match="just recorded"):
        pay(p, prop, c, "esi", "300", bank)
    assert BuildPayment.objects.count() == 1 and _asset(w["book"]) == 300


def test_two_payments_at_the_same_moment_cannot_pass_the_cost(w):
    p, prop, bank, c = w["p"], w["prop"], w["bank"], w["c"]
    pay(p, prop, c, "esi", "500", bank)
    with pytest.raises(ValidationPlatformError):
        pay(p, prop, c, "boss", "500", bank, day=TODAY.replace(day=1))  # another person, another day: still only 300 left
    assert bm.left_of(c) == Decimal("300.00")


def test_only_an_agreed_cost_is_paid(w):
    p, prop, st, bank = w["p"], w["prop"], w["st"], w["bank"]
    c = agreed_cost(p, prop, st, amount="100", contractor_name="Third")
    over = cost(p, prop, st, amount="5000", contractor_name="Other")
    assert over.status == "waiting"
    with pytest.raises(ValidationPlatformError, match="waiting for a yes"):
        pay(p, prop, over, "esi", "10", bank)
    b.close_cost(account=p["kofi"], prop=prop, cost=c)
    with pytest.raises(ValidationPlatformError, match="closed"):
        pay(p, prop, c, "esi", "10", bank)


def test_someone_without_money_access_only_asks_and_the_keeper_of_the_money_is_told(w):
    p, prop, bank, c = w["p"], w["prop"], w["bank"], w["c"]
    asked = pay(p, prop, c, "kofi", "200")  # an editor: no access to the money
    assert asked.status == "asked" and asked.finance_transaction_id is None
    assert Notification.objects.filter(recipient=p["esi"], title__icontains="asked for").exists()
    assert not Notification.objects.filter(recipient=p["kofi"], title__icontains="asked for").exists()
    assert not Transaction.objects.filter(source_type="building").exists()
    assert bm.left_of(c) == Decimal("600.00")  # what is asked is spoken for
    paid = bm.pay_asked(account=p["esi"], prop=prop, payment=asked, d={"account_id": str(bank.id)})
    assert paid.status == "paid" and _asset(w["book"]) == 200
    balanced(w["book"])


def test_an_asked_payment_is_turned_down_with_a_reason_or_taken_back(w):
    p, prop, bank, c = w["p"], w["prop"], w["bank"], w["c"]
    asked = pay(p, prop, c, "kofi", "200")
    with pytest.raises(ValidationPlatformError):
        bm.decline_payment(account=p["esi"], prop=prop, payment=asked, reason="")
    with pytest.raises(PermissionDeniedError):
        bm.decline_payment(account=p["kofi"], prop=prop, payment=asked, reason="because")  # the asker has no money access
    bm.decline_payment(account=p["esi"], prop=prop, payment=asked, reason="Not this month")
    asked.refresh_from_db()
    assert asked.status == "declined" and bm.left_of(c) == Decimal("800.00")
    again = pay(p, prop, c, "kofi", "250")
    with pytest.raises(PermissionDeniedError):
        bm.withdraw_payment(account=p["ama"], prop=prop, payment=again)
    bm.withdraw_payment(account=p["kofi"], prop=prop, payment=again)
    assert bm.left_of(c) == Decimal("800.00")


def test_the_console_never_pays(w, family_group):
    from .building_setup import console

    p, prop, bank, c = w["p"], w["prop"], w["bank"], w["c"]
    con = console(p["boss"])
    p["con"] = con
    out = pay(p, prop, c, "con", "100", bank)
    assert out.status == "asked"  # it can ask for the money, it can't move it


def test_a_payment_waiting_for_its_keeper_counts_as_spoken_for_and_is_free_again_when_refused(w, family_group):
    p, prop = w["p"], w["prop"]
    book, bank = w["book"], fin.add_account(actor=p["boss"], entity=w["book"], name="Yaws cash", currency="GHS", opening_balance="5000", keeper=p["yaw"])
    c = w["c"]
    waiting = pay(p, prop, c, "esi", "600", bank)  # esi manages the book, yaw keeps this account
    tx = Transaction.objects.get(id=waiting.finance_transaction_id)
    assert tx.status == "awaiting" and bm.state_of(waiting, tx) == "waiting"
    assert bm.left_of(c) == Decimal("200.00") and _asset(book) == 0  # nothing counts yet
    with pytest.raises(ValidationPlatformError, match="Only GHS 200.00"):
        pay(p, prop, c, "boss", "300", bank, day=TODAY.replace(day=1))
    fin.change_transaction(actor=p["yaw"], tx=tx, action="decline", reason="No cash given")
    tx.refresh_from_db()
    assert tx.status == "cancelled"
    assert bm.state_of(waiting, tx) == "not_confirmed" and bm.left_of(c) == Decimal("800.00")
    assert bm.spent(prop) == []
    pay(p, prop, c, "esi", "800", w["bank"])  # the whole cost can be paid now
    balanced(book)


def test_a_payment_the_keeper_confirms_counts_and_the_book_balances(w):
    p, prop, book, c = w["p"], w["prop"], w["book"], w["c"]
    bank = fin.add_account(actor=p["boss"], entity=book, name="Yaws cash", currency="GHS", opening_balance="5000", keeper=p["yaw"])
    waiting = pay(p, prop, c, "esi", "600", bank)
    tx = Transaction.objects.get(id=waiting.finance_transaction_id)
    fin.change_transaction(actor=p["yaw"], tx=tx, action="confirm")
    tx.refresh_from_db()
    assert tx.status == "settled" and tx.category.system_role == "property_building"
    assert _asset(book) == 600 and bm.spent(prop) == [{"currency": "GHS", "amount": "600.00"}]
    balanced(book)


def test_a_closed_month_refuses_the_payment_and_records_nothing(w):
    p, prop, bank, c = w["p"], w["prop"], w["bank"], w["c"]
    close_month(w["book"], last_month())
    with pytest.raises(ValidationPlatformError, match="closed"):
        pay(p, prop, c, "esi", "100", bank, day=last_month())
    assert not BuildPayment.objects.exists() and not Transaction.objects.filter(source_type="building").exists()
    keeper_account = fin.add_account(actor=p["boss"], entity=w["book"], name="Kept", currency="GHS", opening_balance="100", keeper=p["yaw"])
    with pytest.raises(ValidationPlatformError, match="closed"):  # a payment that would only wait for a keeper is refused now too
        pay(p, prop, c, "esi", "100", keeper_account, day=last_month())
    assert not BuildPayment.objects.exists()


def test_undo_posts_the_opposite_journal_and_the_money_is_left_again(w):
    p, prop, book, bank, c = w["p"], w["prop"], w["book"], w["bank"], w["c"]
    one = pay(p, prop, c, "esi", "300", bank)
    tx = Transaction.objects.get(id=one.finance_transaction_id)
    with pytest.raises(ValidationPlatformError, match="building project"):  # Finance itself refuses, and says where
        fin.change_transaction(actor=p["esi"], tx=tx, action="reverse", reason="mistake")
    with pytest.raises(ValidationPlatformError):
        bm.undo_payment(account=p["esi"], prop=prop, payment=one, reason="")
    with pytest.raises(PermissionDeniedError):
        bm.undo_payment(account=p["kofi"], prop=prop, payment=one, reason="oops")
    bm.undo_payment(account=p["esi"], prop=prop, payment=one, reason="Wrong day")
    tx.refresh_from_db()
    assert tx.status == "reversed" and tx.reversal_journal_id and _asset(book) == 0 and _cash(bank) == 100000
    assert bm.state_of(one, tx) == "undone" and bm.left_of(c) == Decimal("800.00") and bm.spent(prop) == []
    with pytest.raises(ValidationPlatformError, match="nothing to undo"):
        bm.undo_payment(account=p["esi"], prop=prop, payment=one, reason="again")
    balanced(book)
    pay(p, prop, c, "esi", "800", bank, day=TODAY.replace(day=1))  # paid in full after the undo
    balanced(book)


def test_a_payment_waiting_for_its_keeper_is_undone_by_taking_it_back(w):
    p, prop, book, c = w["p"], w["prop"], w["book"], w["c"]
    bank = fin.add_account(actor=p["boss"], entity=book, name="Yaws cash", currency="GHS", opening_balance="5000", keeper=p["yaw"])
    waiting = pay(p, prop, c, "esi", "600", bank)
    bm.undo_payment(account=p["esi"], prop=prop, payment=waiting, reason="Changed my mind")
    tx = Transaction.objects.get(id=waiting.finance_transaction_id)
    assert tx.status == "cancelled" and bm.left_of(c) == Decimal("800.00")


def test_the_asset_category_cannot_be_chosen_by_hand_anywhere_in_finance(w):
    from apps.departments.finance import ledger
    from apps.departments.finance.models import LedgerAccount

    p, book, bank = w["p"], w["book"], w["bank"]
    asset = ledger.system_account(book, "property_building")
    K = LedgerAccount.Kind
    with pytest.raises(ValidationPlatformError):
        fin._category(book, asset.id, [K.EXPENSE])
    with pytest.raises(ValidationPlatformError):
        fin._category(book, asset.id, [K.INCOME, K.EXPENSE])
    with pytest.raises(ValidationPlatformError):
        fin.record_transaction(actor=p["boss"], entity=book, kind="expense", amount="10", date=TODAY, description="Bricks", account_id=bank.id,
                               category_id=asset.id)
    with pytest.raises(ValidationPlatformError):
        fin.add_category(actor=p["boss"], entity=book, name="Property and building 2", kind="asset")
    from apps.departments.places.tests.helpers import client

    c = client("boss", w["fg"])
    r = c.post(f"/api/v1/finance/entities/{book.id}/transactions/", {"kind": "expense", "amount": "10", "date": str(TODAY), "description": "Bricks",
                                                                     "account_id": str(bank.id), "category_id": str(asset.id)}, format="json")
    assert r.status_code == 400
    assert not Transaction.objects.filter(category=asset).exists()


def test_a_building_record_cannot_be_corrected_marked_or_reversed_in_finance(w):
    from apps.departments.finance import marks_api  # noqa: F401
    from apps.departments.places.tests.helpers import client

    p, prop, book, bank, c = w["p"], w["prop"], w["book"], w["bank"], w["c"]
    one = pay(p, prop, c, "esi", "300", bank)
    tx = Transaction.objects.get(id=one.finance_transaction_id)
    assert "building" in fin.WORKFLOW_SOURCES and "operator_rent" in fin.WORKFLOW_SOURCES
    assert fin.tx_actions(p["boss"], tx)["reverse"] is False
    r = client("boss", w["fg"]).post(f"/api/v1/finance/entities/{book.id}/transactions/{tx.id}/marks/", {"marks": []}, format="json")
    assert r.status_code == 400


def test_rent_paid_by_an_operator_is_undone_from_the_property_not_from_finance(w):
    p, book, bank = w["p"], w["book"], w["bank"]
    from apps.departments.finance import ledger

    tx = fin.record_transaction(actor=p["esi"], entity=book, kind="expense", amount="50", date=TODAY, description="Rent", account_id=bank.id,
                                category_id=book.ledger_accounts.filter(code="5400").first().id)
    tx.source_type = "operator_rent"
    tx.save()
    with pytest.raises(ValidationPlatformError, match="property"):
        fin.change_transaction(actor=p["esi"], tx=tx, action="reverse", reason="oops")
    assert ledger.balances(book)


def test_the_property_book_balances_after_every_step(w):
    p, prop, book, bank, c = w["p"], w["prop"], w["book"], w["bank"], w["c"]
    balanced(book)
    one = pay(p, prop, c, "esi", "300", bank)
    balanced(book)
    two = pay(p, prop, c, "esi", "500", bank, day=TODAY.replace(day=1))
    balanced(book)
    bm.undo_payment(account=p["esi"], prop=prop, payment=two, reason="Wrong supplier")
    balanced(book)
    bm.undo_payment(account=p["esi"], prop=prop, payment=one, reason="Wrong supplier")
    balanced(book)
    assert _asset(book) == 0 and _cash(bank) == 100000
    assert PlaceRequest.objects.filter(kind="build_cost").count() == 0


def test_totals_carry_a_building_line_apart_from_the_funds_and_leave_out_a_linked_project(w):
    from apps.departments.finance.totals import totals_for

    p, prop, book, bank, c, proj = w["p"], w["prop"], w["book"], w["bank"], w["c"], w["proj"]
    pay(p, prop, c, "esi", "300", bank)
    t = totals_for(p["boss"], w["fg"])
    assert t["building"] == [{"currency": "GHS", "amount": "300.00"}]
    assert t["funds"]["currencies"][0]["held"] == "99700.00"  # the cash is what the funds hold; the building money is not added to it
    proj.investment_id = proj.id  # linked: counted there, not here
    proj.save()
    assert totals_for(p["boss"], w["fg"])["building"] == []
    assert totals_for(p["ama"], w["fg"])["building"] == []  # someone with no access to the book counts nothing
