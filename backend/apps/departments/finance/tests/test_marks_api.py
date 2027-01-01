"""Marks on the existing endpoints, changing the marks of a record, the places a person may mark, and the private/family book rules."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.businesses import services as bs
from apps.departments.finance import marks, place_books
from apps.departments.finance import services as fin
from apps.departments.finance.models import FinancialAccessGrant, FinancialEntity, FinanceEvent, Transaction
from apps.departments.finance.tests.shop_with_book import BODY, w  # noqa: F401
from apps.departments.places.tests.helpers import client

TODAY = timezone.localdate()
FIN = "/api/v1/finance"


def _cat(w, kind="income"):
    return str(w["book"].ledger_accounts.filter(kind=kind, is_archived=False).first().id)


def _tx_body(w, **extra):
    return {"kind": "income", "amount": "100.00", "date": str(TODAY), "description": "Sale", "account_id": str(w["till"].id),
            "category_id": _cat(w), **extra}


def _mark(w, amount=None):
    return {"target_type": "business", "target_id": str(w["shop"].id), "amount": amount}


@pytest.mark.django_db
def test_record_transaction_takes_marks_and_an_old_client_that_sends_none_gets_todays_behaviour(w):
    kofi = client("kofi", w["family"])
    old = kofi.post(f"{FIN}/entities/{w['book'].id}/transactions/", _tx_body(w), format="json")
    assert old.status_code == 201 and old.json()["marks"] == [] and old.json()["amount"] == "100.00"
    new = kofi.post(f"{FIN}/entities/{w['book'].id}/transactions/", _tx_body(w, amount="55.50", marks=[_mark(w)]), format="json")
    assert new.status_code == 201
    assert new.json()["marks"] == [{"target_type": "business", "target_id": str(w["shop"].id), "name": "Corner Shop", "amount": "55.50"}]
    listed = client("nana", w["family"]).get(f"{FIN}/entities/{w['book'].id}/transactions/").json()
    assert {r["id"]: r["marks"] for r in listed}[new.json()["id"]][0]["amount"] == "55.50"
    bad = kofi.post(f"{FIN}/entities/{w['book'].id}/transactions/", _tx_body(w, amount="7.00", marks=[_mark(w, "9.00")]), format="json")
    assert bad.status_code == 400 and not Transaction.objects.filter(amount="7.00").exists()  # refused marks record nothing
    assert kofi.post(f"{FIN}/entities/{w['book'].id}/transactions/", _tx_body(w, marks="x"), format="json").status_code == 400


@pytest.mark.django_db
def test_payments_claims_and_regular_payments_take_marks_and_show_them(w):
    book, nana = w["book"], client("nana", w["family"])
    FinancialAccessGrant.objects.create(entity=book, account=w["p"]["lee"], access_level="approve", granted_by=w["p"]["nana"])
    expense = _cat(w, "expense")
    pay = nana.post(f"{FIN}/entities/{book.id}/payments/", {"kind": "vendor", "amount": "80.00", "from_account_id": str(w["till"].id), "payee": "Supplier",
                                                           "description": "Stock", "category_id": expense, "marks": [_mark(w)]}, format="json")
    assert pay.status_code == 201 and pay.json()["marks"][0]["amount"] == "80.00"
    claim = nana.post(f"{FIN}/entities/{book.id}/claims/", {"category_id": expense, "amount": "30.00", "spent_on": str(TODAY), "description": "Taxi",
                                                           "marks": [_mark(w)]}, format="json")
    assert claim.status_code == 201 and claim.json()["marks"][0]["amount"] == "30.00"
    plan = nana.post(f"{FIN}/entities/{book.id}/regular-payments/", {"name": "Rent", "payee": "Landlord", "amount": "200.00", "frequency": "monthly",
                                                                      "starts_on": str(TODAY), "account_id": str(w["till"].id), "category_id": expense,
                                                                      "marks": [_mark(w)]}, format="json")
    assert plan.status_code == 201 and plan.json()["marks"][0]["amount"] == "200.00"
    assert nana.get(f"{FIN}/entities/{book.id}/payments/").json()[0]["marks"][0]["amount"] == "80.00"
    assert nana.get(f"{FIN}/entities/{book.id}/claims/").json()[0]["marks"][0]["amount"] == "30.00"
    assert nana.get(f"{FIN}/entities/{book.id}/regular-payments/").json()["plans"][0]["marks"][0]["amount"] == "200.00"
    plain = nana.post(f"{FIN}/entities/{book.id}/claims/", {"category_id": expense, "amount": "3.00", "spent_on": str(TODAY), "description": "Bus"}, format="json")
    assert plain.status_code == 201 and plain.json()["marks"] == []


@pytest.mark.django_db
def test_marks_of_an_existing_record_are_changed_with_an_audit_line_without_amounts(w):
    kofi, nana = client("kofi", w["family"]), client("nana", w["family"])
    tx_id = kofi.post(f"{FIN}/entities/{w['book'].id}/transactions/", _tx_body(w), format="json").json()["id"]
    url = f"{FIN}/entities/{w['book'].id}/transactions/{tx_id}/marks/"
    assert nana.get(url).json() == {"marks": [], "can_change": True}
    r = nana.post(url, {"marks": [_mark(w, "60.00")]}, format="json")
    assert r.status_code == 200 and r.json()["marks"][0]["amount"] == "60.00" and r.json()["id"] == tx_id
    assert marks.figures("business", w["shop"].id, w["p"]["nana"], {"period": "all"})["currencies"][0]["in"] == "60.00"
    event = FinanceEvent.objects.filter(entity=w["book"], action="marks_changed").get()
    assert "60.00" not in event.summary and "100.00" not in event.summary
    assert nana.post(url, {"marks": []}, format="json").json()["marks"] == []
    assert client("lee", w["family"]).post(url, {"marks": []}, format="json").status_code == 403  # no access to the book at all
    assert client("sam", w["family"]).post(url, {"marks": [_mark(w)]}, format="json").status_code == 403


@pytest.mark.django_db
def test_marks_of_an_undone_or_closed_month_record_are_refused(w):
    nana = client("nana", w["family"])
    cat = w["book"].ledger_accounts.filter(kind="income").first()
    tx = fin.record_transaction(actor=w["p"]["kofi"], entity=w["book"], kind="income", amount="10", date=TODAY, description="x", account_id=w["till"].id,
                                category_id=cat.id)
    fin.change_transaction(actor=w["p"]["kofi"], tx=tx, action="reverse", reason="mistake")
    r = nana.post(f"{FIN}/entities/{w['book'].id}/transactions/{tx.id}/marks/", {"marks": [_mark(w)]}, format="json")
    assert r.status_code == 400
    old = TODAY.replace(day=1) - datetime.timedelta(days=40)
    tx2 = fin.record_transaction(actor=w["p"]["kofi"], entity=w["book"], kind="income", amount="11", date=old, description="y", account_id=w["till"].id,
                                 category_id=cat.id)
    fin.close_period(actor=w["p"]["nana"], entity=w["book"], year=old.year, month=old.month)
    assert nana.post(f"{FIN}/entities/{w['book'].id}/transactions/{tx2.id}/marks/", {"marks": [_mark(w)]}, format="json").status_code == 400


@pytest.mark.django_db
def test_the_places_a_person_may_mark_for_a_book(w):
    nana, sam, lee = client("nana", w["family"]), client("sam", w["family"]), client("lee", w["family"])
    assert nana.get(f"{FIN}/entities/{w['book'].id}/places-to-mark/").json() == {"places": [{"id": str(w["shop"].id), "kind": "business", "name": "Corner Shop"}]}
    assert lee.get(f"{FIN}/entities/{w['book'].id}/places-to-mark/").status_code == 403  # no access to the book
    assert client("ada", w["family"]).get(f"{FIN}/entities/{w['ada_book'].id}/places-to-mark/").json()["places"][0]["name"] == "Ada Secret Shop"
    assert nana.get(f"{FIN}/entities/{w['ada_book'].id}/places-to-mark/").status_code == 403


# --- making a private place family, and the other way round ----------------------------------------------------------------------


@pytest.mark.django_db
def test_a_private_place_that_uses_its_owners_personal_book_cannot_become_family_until_it_has_its_own(w, family_group):
    from apps.departments.finance import place_ownership
    from apps.departments.places import asking

    ada = w["p"]["ada"]
    mine = fin.create_financial_entity(account=ada, family_group=family_group, name="Ada personal", entity_type="person")
    w["secret"].finance_entity_id = mine.id
    w["secret"].save()
    assert place_ownership.stops_family(w["secret"]) and "own book" in place_ownership.stops_family(w["secret"])[0]
    opts = asking.options(actor=ada, family_group=family_group, kind="to_family", target_type="business", target_id=w["secret"].id)
    assert opts["allowed"] is False and "own book" in opts["why_not"]
    with pytest.raises(Exception, match="own book"):
        asking.ask(actor=ada, family_group=family_group, kind="to_family", target_type="business", target_id=w["secret"].id, reason="Share it")
    # its marks never show in family figures: nobody else may read them
    cat = mine.ledger_accounts.filter(kind="income").first()
    acct = fin.add_account(actor=ada, entity=mine, name="Mine", currency="GHS", opening_balance="10")
    tx = fin.record_transaction(actor=ada, entity=mine, kind="income", amount="5", date=TODAY, description="Sale", account_id=acct.id, category_id=cat.id,
                                marks_rows=[{"target_type": "business", "target_id": w["secret"].id, "amount": None}])
    assert marks.marks_of(tx)
    with pytest.raises(Exception):
        marks.figures("business", w["secret"].id, w["p"]["nana"], {"period": "all"})
    w["secret"].finance_entity_id = w["ada_book"].id  # its own book: it may go
    w["secret"].save()
    assert place_ownership.stops_family(w["secret"]) == []


@pytest.mark.django_db
def test_a_family_book_that_other_places_use_cannot_become_private(w, family_group):
    from apps.departments.finance import place_ownership

    house = __import__("apps.departments.properties.services", fromlist=["x"])
    prop = house.propose_property(account=w["p"]["nana"], family_group=family_group, name="Rental", city="Accra")
    house.review_registration(account=w["p"]["admin"], prop=prop, decision="approve")
    prop.finance_entity_id = w["book"].id  # a second place on the same family book
    prop.save()
    w["shop"].refresh_from_db()
    stops = place_ownership.stops_private(w["shop"], w["p"]["nana"].person)
    assert any("same book" in s for s in stops)
    assert place_ownership.stops_private(w["shop"], w["p"]["nana"].person) != []


@pytest.mark.django_db
def test_the_new_actions_ask_for_signing_on_the_web(w):
    from apps.platform.family_web import actions

    for path in (f"/api/v1/finance/places/business/{w['shop'].id}/set-up/", f"/api/v1/finance/submissions/{w['shop'].id}/confirm/",
                 f"/api/v1/finance/submissions/{w['shop'].id}/decline/", f"/api/v1/finance/submissions/",
                 f"/api/v1/finance/entities/{w['book'].id}/transactions/{w['shop'].id}/marks/"):
        assert actions.exact_words("POST", path) == "Change money records", path
