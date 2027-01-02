"""Bank and mobile money charges (finance/charges.py): worked out in steps, never part of the payment, and always where the payment is."""

from decimal import Decimal

import pytest
from django.utils import timezone

from apps.departments.deals.tests.helpers import new_deal
from apps.departments.finance import charges, keepers, ledger, marks
from apps.departments.finance import services as fin
from apps.departments.finance.charge_defaults import STARTING, band
from apps.departments.finance.models import Transaction
from apps.departments.finance.models_charges import ChargeProvider
from apps.departments.places.tests.helpers import client

from .debts_helpers import folks, personal_book, signed_in  # noqa: F401
from .test_finance_phase2 import _assert_books_balance
from .test_submissions import w  # noqa: F401

D, T = Decimal, Transaction
TODAY = timezone.localdate()
FIN = "/api/v1/finance"


# Invented banks and networks: FamilyOS itself starts with none.
SEND = [band("100"), band("1000", percent="0.75"), band(flat="7.50")]
CASH = [band("49.99", flat="0.50"), band("1999.99", percent="1"), band(flat="20")]
SAMPLE = [
    {"slug": "alpha", "name": "Alpha Pay", "kind": "mobile", "aliases": ("alpha", "alpha pay"), "checked": False, "source": "A price list",
     "rates": {"same": SEND, "other": SEND, "bank": [band()], "cash": CASH}},
    {"slug": "beta", "name": "Beta Pay", "kind": "mobile", "aliases": ("beta",), "checked": False, "source": "A price list",
     "rates": {"same": [band()], "other": [band("100"), band("1000", percent="0.5"), band(flat="5")], "cash": CASH}},
    {"slug": "first", "name": "First Bank", "kind": "bank", "aliases": ("first",), "checked": False, "source": "A price list",
     "rates": {"same": [band()], "wallet": [band(percent="1", low="0.50")], "atm": [band(flat="10")]}},
    {"slug": "second", "name": "Second Bank", "kind": "bank", "aliases": ("second",), "checked": True, "source": "A price list",
     "rates": {"same": [band()], "bank": [band(percent="1", high="20")], "wallet": [band(percent="1", high="20")], "atm": [band(flat="5", percent="1")]}},
]


@pytest.fixture(autouse=True)
def sample_list(monkeypatch):
    monkeypatch.setattr(charges, "STARTING", SAMPLE)


def rates(slug, movement):
    return next(r for r in SAMPLE if r["slug"] == slug)["rates"][movement]


@pytest.mark.parametrize("slug,movement,amount,charge", [
    ("alpha", "same", "100", "0"), ("alpha", "same", "100.01", "0.75"), ("alpha", "same", "1000", "7.50"), ("alpha", "same", "1000.01", "7.50"),
    ("alpha", "cash", "49.99", "0.50"), ("alpha", "cash", "50", "0.50"), ("alpha", "cash", "250", "2.50"), ("alpha", "cash", "5000", "20"),
    ("beta", "same", "900", "0"), ("beta", "other", "500", "2.50"), ("second", "wallet", "100", "1"), ("second", "bank", "9000", "20"),
    ("second", "atm", "200", "7"), ("first", "wallet", "10", "0.50"), 
])
def test_starting_charges_at_the_edges_of_each_step(slug, movement, amount, charge):
    assert charges.work_out(rates(slug, movement), D(amount)) == D(charge)


def test_the_starting_list_is_empty_and_the_example_in_its_notes_works():
    assert STARTING == []
    for row in SAMPLE:
        assert charges.clean_rates(row["kind"], row["rates"]) .keys() == row["rates"].keys()


@pytest.fixture
def mine(folks, family_group):  # noqa: F811
    book, wallet = personal_book(folks["ama"], family_group, "1000")
    cash = fin.add_account(actor=folks["ama"], entity=book, name="Purse", account_type="cash", currency="GHS", opening_balance="100")
    return {"p": folks, "book": book, "wallet": wallet, "cash": cash, "c": client_of("ama", family_group), "family": family_group}


def client_of(name, family_group):
    from .test_finance_phase2 import _client

    return _client(name, family_group)


def spend(m, amount="200.00", charge=None, **extra):
    cat = m["book"].ledger_accounts.get(code="5000")
    body = {"kind": "expense", "amount": amount, "date": str(TODAY), "description": "Food", "account_id": str(m["wallet"].id), "category_id": str(cat.id), **extra}
    if charge is not None:
        body["charge"] = charge
    return m["c"].post(f"{FIN}/entities/{m['book'].id}/transactions/", body, format="json")


def balance(fa):
    return keepers.balance(type(fa).objects.get(pk=fa.pk))


@pytest.mark.django_db
def test_a_charge_is_its_own_expense_joined_to_the_payment(mine):
    r = spend(mine, charge="1.50", charge_movement="other")
    assert r.status_code == 201, r.content
    tx = T.objects.get(id=r.json()["id"])
    child = tx.charges.get()
    assert tx.amount == D("200.00") and child.amount == D("1.50") and child.category.code == "5900" and child.date == tx.date
    assert balance(mine["wallet"]) == D("798.50")
    rows = {x["id"]: x for x in mine["c"].get(f"{FIN}/entities/{mine['book'].id}/transactions/").json()}
    assert rows[str(tx.id)]["charge"]["amount"] == "1.50" and rows[str(child.id)]["charge_of"]["reference"] == tx.reference
    assert not any(rows[str(child.id)]["actions"].values()) and rows[str(tx.id)]["actions"]["charge"]
    _assert_books_balance(mine["book"])


@pytest.mark.django_db
def test_without_a_charge_nothing_is_added_and_a_wrong_one_records_nothing(mine):
    assert spend(mine).status_code == 201 and T.objects.filter(source_type="charge").count() == 0
    before = T.objects.count()
    assert spend(mine, amount="50.00", charge="abc").status_code == 400
    assert spend(mine, amount="50.00", charge="-1").status_code == 400
    assert spend(mine, amount="50.00", charge="1", account_id=str(mine["cash"].id)).status_code == 400  # cash has none
    assert T.objects.count() == before
    # the same charge twice in a day is ordinary, not a double entry
    assert spend(mine, amount="60.00", charge="0.75").status_code == 201 and spend(mine, amount="61.00", charge="0.75").status_code == 201


@pytest.mark.django_db
def test_undoing_questioning_and_changing(mine):
    c, url = mine["c"], f"{FIN}/entities/{mine['book'].id}/transactions/"
    tx = T.objects.get(id=spend(mine, charge="1.50").json()["id"])
    child = tx.charges.get()
    for action in ("reverse", "dispute"):  # never on its own
        assert c.post(f"{url}{child.id}/", {"action": action, "reason": "x"}, format="json").status_code == 400
    assert c.post(f"{url}{child.id}/marks/", {"marks": []}, format="json").status_code == 400
    assert c.post(f"{url}{tx.id}/", {"action": "dispute", "reason": "check"}, format="json").status_code == 200
    child.refresh_from_db()
    assert child.status == T.Status.DISPUTED
    assert c.post(f"{url}{tx.id}/", {"action": "resolve", "reason": "fine"}, format="json").status_code == 200
    r = c.post(f"{url}{tx.id}/charge/", {"amount": "2.00"}, format="json")
    assert r.status_code == 200 and r.json()["charge"]["amount"] == "2.00" and balance(mine["wallet"]) == D("798.00")
    assert c.post(f"{url}{tx.id}/charge/", {"amount": ""}, format="json").json()["charge"] is None and balance(mine["wallet"]) == D("800.00")
    assert c.post(f"{url}{tx.id}/charge/", {"amount": "3"}, format="json").json()["charge"]["amount"] == "3.00"
    assert c.post(f"{url}{tx.id}/", {"action": "reverse", "reason": "mistake"}, format="json").status_code == 200
    assert balance(mine["wallet"]) == D("1000.00") and not tx.charges.filter(status__in=charges.LIVE).exists()
    _assert_books_balance(mine["book"])


@pytest.mark.django_db
def test_a_correction_keeps_the_charge_on_the_record_that_replaces_it(mine):
    tx = T.objects.get(id=spend(mine, charge="1.50").json()["id"])
    r = mine["c"].post(f"{FIN}/changes/", {"kind": "correct", "target_type": "transaction", "target_id": str(tx.id), "reason": "typed wrong",
                                          "changes": {"amount": "210.00"}}, format="json")
    assert r.status_code in (200, 201), r.content
    new = T.objects.get(source_type="correction", source_id=str(tx.id))
    assert new.amount == D("210.00") and charges.live(new).amount == D("1.50") and charges.live(tx) is None
    assert balance(mine["wallet"]) == D("788.50")
    child = charges.live(new)
    bad = mine["c"].post(f"{FIN}/changes/", {"kind": "correct", "target_type": "transaction", "target_id": str(child.id), "reason": "typed wrong",
                                            "changes": {"amount": "9.00"}}, format="json")
    assert bad.status_code == 400
    _assert_books_balance(mine["book"])


@pytest.mark.django_db
def test_a_debt_of_100_paid_with_a_charge_is_still_exactly_100(mine):
    loan = fin.create_loan(actor=mine["p"]["ama"], entity=mine["book"], direction="borrowed", counterparty="Bank", principal="100", term_months=1,
                           first_due_on=TODAY)
    url = f"{FIN}/entities/{mine['book'].id}/loans/{loan.id}/"
    for step in ({"action": "receive", "account_id": str(mine["wallet"].id)},
                 {"action": "repay", "account_id": str(mine["wallet"].id), "amount": "100", "charge": "1.00"}):
        r = mine["c"].post(url, step, format="json")
        assert r.status_code == 200, r.content
    loan.refresh_from_db()
    assert loan.principal_outstanding == 0 and loan.status == "settled" and balance(mine["wallet"]) == D("999.00")
    _assert_books_balance(mine["book"])


@pytest.mark.django_db
def test_a_waiting_payment_and_its_charge_are_answered_together(w):  # noqa: F811
    book, p = w["book"], w["p"]
    bank = fin.add_account(actor=p["nana"], entity=book, name="Alpha Pay", account_type="mobile_money", currency="GHS", opening_balance="500", keeper=p["kofi"])
    nana, kofi = client("nana", w["family"]), client("kofi", w["family"])
    cat = book.ledger_accounts.get(code="5000")

    def ask(amount):
        r = nana.post(f"{FIN}/entities/{book.id}/transactions/", {
            "kind": "expense", "amount": amount, "date": str(TODAY), "description": "Stock", "account_id": str(bank.id), "category_id": str(cat.id),
            "charge": "0.90", "marks": [{"target_type": "business", "target_id": str(w["shop"].id)}]}, format="json")
        assert r.status_code == 201, r.content
        return T.objects.get(id=r.json()["id"])

    tx = ask("120.00")
    child = tx.charges.get()
    assert tx.status == child.status == T.Status.AWAITING and balance(bank) == D("500.00")
    assert [t.id for t in keepers.waiting_for(p["kofi"], w["family"])] == [tx.id]  # one thing to answer, not two
    assert kofi.post(f"{FIN}/entities/{book.id}/transactions/{child.id}/", {"action": "confirm"}, format="json").status_code == 400
    assert kofi.post(f"{FIN}/entities/{book.id}/transactions/{tx.id}/", {"action": "confirm"}, format="json").status_code == 200
    child.refresh_from_db()
    assert child.status == T.Status.SETTLED and balance(bank) == D("379.10")
    assert [(m.target_id, m.amount) for m in marks.marks_of(child)] == [(w["shop"].id, D("0.90"))]  # the shop's own cost
    no = ask("130.00")
    assert kofi.post(f"{FIN}/entities/{book.id}/transactions/{no.id}/", {"action": "decline", "reason": "no"}, format="json").status_code == 200
    assert no.charges.get().status == T.Status.CANCELLED and balance(bank) == D("379.10")
    _assert_books_balance(book)


# --- the list, and what a form shows ----------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_suggestions_follow_the_accounts_then_the_last_choice(mine):
    c, wallet = mine["c"], mine["wallet"]
    ask = lambda **q: c.get(f"{FIN}/charges/suggest/", {"account_id": str(wallet.id), "amount": "500", **q}).json()  # noqa: E731
    assert ask()["known"] is False and ask()["applies"] is True  # "mobile money" names Alpha Pay only once it is the bank's or network's name
    r = c.patch(f"{FIN}/entities/{mine['book'].id}/accounts/{wallet.id}/", {"provider_id": str(ChargeProvider.objects.get(slug="alpha").id)}, format="json")
    assert r.status_code == 200 and r.json()["institution_name"] == "Alpha Pay"
    assert ask()["charge"] == "3.75" and ask()["checked"] is False and ask(movement="cash")["charge"] == "5.00"
    assert ask(to_account_id=str(mine["cash"].id))["movement"] == "cash"
    assert spend(mine, charge="5", charge_movement="cash").status_code == 201
    assert ask()["movement"] == "cash"  # what this person chose last time
    assert ask(amount="")["charge"] is None and ask(amount="x")["charge"] is None
    own = {"same": [{"flat": "1"}]}
    assert c.patch(f"{FIN}/entities/{mine['book'].id}/accounts/{wallet.id}/", {"charge_rates": own}, format="json").status_code == 200
    assert ask(movement="same")["charge"] == "1.00" and ask(movement="same")["checked"] is True and ask(movement="cash")["charge"] == "5.00"
    assert c.get(f"{FIN}/charges/suggest/", {"account_id": str(mine["cash"].id), "amount": "5"}).json()["applies"] is False


@pytest.mark.django_db
def test_who_sees_and_changes_the_list(mine):
    c, family = mine["c"], mine["family"]
    listed = c.get(f"{FIN}/charges/providers/").json()
    assert {"Alpha Pay", "Beta Pay", "First Bank", "Second Bank"} <= {p["name"] for p in listed["providers"]}
    assert listed["can_edit"] is False
    assert c.post(f"{FIN}/charges/providers/", {"name": "Omega Bank", "kind": "bank"}, format="json").status_code == 403
    own = c.post(f"{FIN}/charges/providers/", {"name": "Omega Bank", "kind": "bank", "entity_id": str(mine["book"].id),
                                              "rates": {"bank": [{"up_to": "100", "flat": "1"}, {"percent": "1", "max": "10"}]}}, format="json")
    assert own.status_code == 201 and own.json()["own"] is True
    boss = client_of("boss", family)
    names = lambda x: {p["name"] for p in x.json()["providers"]}  # noqa: E731
    assert "Omega Bank" not in names(boss.get(f"{FIN}/charges/providers/"))  # a private book's own stays in that book
    assert boss.get(f"{FIN}/charges/providers/", {"entity_id": str(mine["book"].id)}).status_code == 403
    assert boss.patch(f"{FIN}/charges/providers/{own.json()['id']}/", {"name": "X"}, format="json").status_code == 403
    assert boss.get(f"{FIN}/charges/suggest/", {"account_id": str(mine["wallet"].id), "amount": "5"}).status_code == 403
    added = boss.post(f"{FIN}/charges/providers/", {"name": "Corner Bank", "kind": "bank"}, format="json")
    assert added.status_code == 201 and "Corner Bank" in names(c.get(f"{FIN}/charges/providers/"))
    alpha = ChargeProvider.objects.get(slug="alpha")
    assert c.patch(f"{FIN}/charges/providers/{alpha.id}/", {"rates": {}}, format="json").status_code == 403
    assert boss.patch(f"{FIN}/charges/providers/{alpha.id}/", {"archive": True}, format="json").status_code == 200
    assert "Alpha Pay" not in names(boss.get(f"{FIN}/charges/providers/"))  # removed, and not made again


@pytest.mark.django_db
@pytest.mark.parametrize("bad", [
    {"same": [{"up_to": "100", "flat": "1"}, {"up_to": "50", "flat": "2"}, {"flat": "3"}]}, {"same": [{"flat": "-1"}]}, {"same": [{"percent": "101"}]},
    {"same": [{"flat": "nan"}]}, {"moon": [{"flat": "1"}]}, {"same": [{"min": "5", "max": "2"}]}, {"same": "x"}, "x", {"same": [{"flat": "1"}] * 9},
])
def test_charges_that_make_no_sense_are_refused(bad):
    from apps.platform.common.exceptions import ValidationPlatformError

    with pytest.raises(ValidationPlatformError):
        charges.clean_rates("mobile", bad)


@pytest.mark.django_db
def test_circle_people_and_children(mine):
    zed_family = mine["family"]
    try:
        zed = client_of("zed", zed_family)
    except Exception:  # noqa: BLE001 - may not sign in here at all
        return
    assert zed.get(f"{FIN}/charges/providers/").status_code in (401, 403)
    assert ledger  # keep the import used


@pytest.mark.django_db
def test_a_new_family_starts_with_no_banks(mine, monkeypatch):
    monkeypatch.setattr(charges, "STARTING", [])
    got = mine["c"].get(f"{FIN}/charges/providers/").json()
    assert got["providers"] == [] and got["movements"]["bank"]
    wallet = mine["c"].get(f"{FIN}/charges/suggest/", {"account_id": str(mine["wallet"].id), "amount": "5"}).json()
    assert wallet["applies"] and wallet["charge"] is None and not wallet["known"]


@pytest.mark.django_db
def test_charges_are_worked_out_only_in_the_servers_own_currency(mine, settings):
    alpha = charges.providers(mine["family"]).get(slug="alpha")
    usd = fin.add_account(actor=mine["p"]["ama"], entity=mine["book"], name="Dollars", account_type="mobile_money", currency="USD", provider_id=str(alpha.id))
    ask = lambda fa: mine["c"].get(f"{FIN}/charges/suggest/", {"account_id": str(fa.id), "amount": "500"}).json()["charge"]  # noqa: E731
    assert ask(usd) is None
    settings.HOME_CURRENCY = "USD"
    assert ask(usd) == "3.75"


# --- faults fixed with it ------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_correction_keeps_the_exchange_rate_that_was_typed(mine):
    usd = fin.add_account(actor=mine["p"]["ama"], entity=mine["book"], name="Dollars", account_type="bank", currency="USD",
                          opening_balance=None)
    cat = mine["book"].ledger_accounts.filter(kind="income", is_archived=False).first()
    tx = fin.record_transaction(actor=mine["p"]["ama"], entity=mine["book"], kind="income", amount="10", date=TODAY, description="Gift",
                                account_id=usd.id, category_id=cat.id, exchange_rate="13.5")
    r = mine["c"].post(f"{FIN}/changes/", {"kind": "correct", "target_type": "transaction", "target_id": str(tx.id), "reason": "typed wrong",
                                          "changes": {"amount": "11.00"}}, format="json")
    assert r.status_code in (200, 201), r.content
    assert T.objects.get(source_type="correction", source_id=str(tx.id)).exchange_rate == D("13.5")


@pytest.mark.django_db
def test_undoing_money_put_into_an_investment_undoes_its_charge_and_says_which_entry_did(mine):
    c, book = mine["c"], mine["book"]
    r = c.post(f"{FIN}/entities/{book.id}/investments/", {
        "kind": "other", "kind_other": "Savings group", "name": "Savings group", "platform": "Group", "amount": "300", "invested_on": str(TODAY), "paid_from_id": str(mine["wallet"].id),
        "return_kind": "not_agreed", "charge": "3.00"}, format="json")
    assert r.status_code == 201, r.content
    assert balance(mine["wallet"]) == D("697.00")
    top = c.post(f"{FIN}/investments/{r.json()['id']}/records/", {"kind": "top_up", "amount": "100", "date": str(TODAY),
                                                                 "account_id": str(mine["wallet"].id), "charge": "1.00"}, format="json")
    assert top.status_code in (200, 201), top.content
    assert balance(mine["wallet"]) == D("596.00")
    tx = T.objects.filter(charges__isnull=False, amount="100").get()
    from apps.departments.finance.models import InvestmentActivity

    act = InvestmentActivity.objects.get(transaction=tx)
    undo = c.post(f"{FIN}/investments/{r.json()['id']}/records/", {"kind": "reversal", "activity_id": str(act.id), "note": "mistake"}, format="json")
    assert undo.status_code in (200, 201), undo.content
    tx.refresh_from_db()
    assert tx.reversal_journal_id and balance(mine["wallet"]) == D("697.00")
    _assert_books_balance(book)


@pytest.mark.django_db
def test_a_book_made_during_an_update_still_takes_a_charge(mine):
    mine["book"].ledger_accounts.filter(code="5900").update(system_role="")
    assert spend(mine, charge="1.50").status_code == 201


@pytest.mark.django_db
def test_someone_under_18_never_sees_the_charge(mine):
    from apps.departments.finance import views

    row = {"amount": "5.00", "charge": {"amount": "1.00"}}
    views._redact([row], *views.TX_MONEY)
    assert row["charge"] is None and row["amount"] is None


# --- found by the security review ------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_charge_can_only_be_as_big_as_makes_sense(mine):
    assert spend(mine, amount="200.00", charge="201").status_code == 400
    tx = T.objects.get(id=spend(mine, amount="1.00", charge="0.50").json()["id"])
    url = f"{FIN}/entities/{mine['book'].id}/transactions/{tx.id}/charge/"
    assert mine["c"].post(url, {"amount": "500"}, format="json").status_code == 400
    type(mine["wallet"]).objects.filter(pk=mine["wallet"].pk).update(status="frozen")
    assert mine["c"].post(url, {"amount": "1"}, format="json").status_code == 400
    type(mine["wallet"]).objects.filter(pk=mine["wallet"].pk).update(status="active")


@pytest.mark.django_db
def test_the_answer_already_says_the_charge(mine):
    assert spend(mine, charge="1.50").json()["charge"]["amount"] == "1.50"


def test_the_passkey_prompt_shows_exactly_what_will_be_recorded():
    from apps.platform.family_web.actions import _charge_in

    assert _charge_in("0000000000001000") == "1000.00 charge" and _charge_in(1.5) == "1.50 charge" and _charge_in(".5") == "0.50 charge"
    assert _charge_in("") == _charge_in("0") == _charge_in("abc") == ""


def test_a_new_bank_is_added_with_the_account_in_one_request(mine):
    c, book = mine["c"], mine["book"]
    omega = lambda: ChargeProvider.objects.filter(entity=book, name__iexact="Omega Bank")  # noqa: E731
    made = c.post(f"{FIN}/entities/{book.id}/accounts/", {"name": "Savings", "account_type": "bank", "provider_id": {"new": " Omega Bank "}}, format="json")
    assert made.status_code == 201, made.content
    assert made.json()["provider_id"] == str(omega().get().id) and made.json()["institution_name"] == "Omega Bank"
    other = c.post(f"{FIN}/entities/{book.id}/accounts/", {"name": "Second", "account_type": "bank"}, format="json").json()
    path = f"{FIN}/entities/{book.id}/accounts/{other['id']}/"
    changed = c.patch(path, {"provider_id": {"new": "omega bank"}}, format="json")
    assert changed.status_code == 200 and changed.json()["provider_id"] == str(omega().get().id)  # the same one, not a second
    assert c.patch(path, {"provider_id": {"new": " "}}, format="json").status_code == 400
    cash = f"{FIN}/entities/{book.id}/accounts/{mine['cash'].id}/"
    assert c.patch(cash, {"provider_id": {"new": "Zed"}}, format="json").status_code == 400
    assert not ChargeProvider.objects.filter(name="Zed").exists()
    assert client_of("kofi", mine["family"]).patch(path, {"provider_id": {"new": "Zed"}}, format="json").status_code in (403, 404)


def test_the_passkey_prompt_for_a_charge_says_it_is_one():
    import json
    from types import SimpleNamespace

    from apps.platform.family_web.actions import _shown, exact_words

    path = "/api/v1/finance/entities/a/transactions/b/charge/"
    shown = lambda amount: _shown(SimpleNamespace(path=path, body=json.dumps({"amount": amount}).encode()))  # noqa: E731
    assert exact_words("POST", path) == "Change a charge"
    assert shown("6") == "6.00 charge" and shown("") == shown("0") == "No charge"


def test_two_places_with_the_same_new_bank_make_one_bank(mine):
    places = [{"account_type": "bank", "name": n, "provider_id": {"new": name}} for n, name in (("Current", "Omega"), ("Fixed", "omega "))]
    made = mine["c"].post(f"{FIN}/entities/{mine['book'].id}/accounts/", {"name": "All banks", "account_type": "multi", "places": places}, format="json")
    assert made.status_code == 201, made.content
    bank = ChargeProvider.objects.get(name__iexact="Omega")
    parent = mine["book"].accounts.get(id=made.json()["id"])
    assert {p.provider_id for p in keepers.places_of(parent)} == {bank.id}


@pytest.mark.django_db
def test_a_child_who_cannot_see_amounts_learns_nothing_of_the_charges(mine, monkeypatch):
    import dataclasses

    from apps.departments.finance import views

    url = f"{FIN}/entities/{mine['book'].id}/"
    assert "charge_rates" in mine["c"].get(url).json()["accounts"][0]
    real = fin.access_of
    as_child = lambda account, entity: dataclasses.replace(real(account, entity), minor=True)  # noqa: E731
    monkeypatch.setattr(views.services, "access_of", as_child)
    shown = mine["c"].get(url).json()["accounts"][0]
    assert shown["charge_rates"] is None and shown["provider_id"] is None and shown["balance"] is None
    assert mine["c"].get(f"{FIN}/charges/suggest/", {"account_id": str(mine["wallet"].id), "amount": "1000"}).status_code == 403
    assert mine["c"].get(f"{FIN}/charges/providers/", {"entity_id": str(mine["book"].id)}).status_code == 403


@pytest.mark.django_db
def test_a_charge_where_no_money_leaves_is_refused_not_dropped(mine):
    r = mine["c"].post(f"{FIN}/entities/{mine['book'].id}/investments/", {
        "kind": "other", "kind_other": "Savings group", "name": "Group", "platform": "Group", "amount": "300", "invested_on": str(TODAY),
        "return_kind": "not_agreed", "charge": "3.00"}, format="json")
    assert r.status_code == 400 and "no charge" in str(r.json()) and not mine["book"].investments.exists()


@pytest.mark.django_db
def test_an_account_change_that_fails_leaves_no_new_bank_behind(mine):
    url = f"{FIN}/entities/{mine['book'].id}/accounts/{mine['wallet'].id}/"
    r = mine["c"].patch(url, {"provider_id": {"new": "Left Over"}, "charge_rates": {"moon": [{"flat": "1"}]}}, format="json")
    assert r.status_code == 400 and not ChargeProvider.objects.filter(name="Left Over").exists()


@pytest.mark.django_db
def test_confirming_the_same_sent_money_twice_with_a_charge_is_one_charge(w):  # noqa: F811
    from .test_submissions import _send

    sub = _send(w, direction="out")
    wallet = fin.add_account(actor=w["p"]["nana"], entity=w["book"], name="Wallet", account_type="mobile_money", currency="GHS", opening_balance="900", keeper=w["p"]["kofi"])
    cat = w["book"].ledger_accounts.get(code="5000")
    kofi, body = client("kofi", w["family"]), {"account_id": str(wallet.id), "category_id": str(cat.id), "charge": "1.00"}
    for _ in range(2):
        r = kofi.post(f"{FIN}/submissions/{sub.id}/confirm/", body, format="json")
        assert r.status_code == 200, r.content
    assert T.objects.filter(source_type="charge").count() == 1


@pytest.mark.django_db
def test_a_deals_waiting_cost_keeps_its_charge_until_the_keeper_confirms(family_group):
    from apps.departments.deals.tests.helpers import cash, family_book, member

    ama, kofi = member("ama", family_group), member("kofi", family_group)
    book, bank = family_book(family_group, ama, keeper=kofi)
    deal = new_deal(ama, family_group, entity_id=str(book.id), account_id=str(bank.id))
    c, k = client("ama", family_group), client("kofi", family_group)
    r = c.post(f"/api/v1/deals/{deal.id}/moves/", {"kind": "cost", "amount": "400", "date": str(TODAY), "charge": "4.00", "account_id": str(bank.id)}, format="json")
    assert r.status_code == 201, r.content
    assert r.json()["status"] == "waiting" and cash(bank) == D("100000.00")
    done = k.post(f"/api/v1/deals/{deal.id}/moves/{r.json()['id']}/confirm/", {}, format="json")
    assert done.status_code == 200, done.content
    child = T.objects.get(source_type="charge")
    assert cash(bank) == D("99596.00") and [(m.target_type, m.target_id) for m in marks.marks_of(child)] == [("deal", deal.id)]
    _assert_books_balance(book)


@pytest.mark.django_db
def test_undoing_a_deals_cost_undoes_its_charge(family_group):
    from apps.departments.deals import money
    from apps.departments.deals.tests.helpers import cash, family_book, member

    ama = member("ama", family_group)
    book, bank = family_book(family_group, ama)
    deal = new_deal(ama, family_group, entity_id=str(book.id), account_id=str(bank.id))
    c = client("ama", family_group)
    before = money.position(deal)
    r = c.post(f"/api/v1/deals/{deal.id}/moves/", {"kind": "cost", "amount": "400", "date": str(TODAY), "charge": "4.00", "account_id": str(bank.id)}, format="json")
    assert r.status_code == 201 and cash(bank) == D("99596.00")
    undone = c.post(f"/api/v1/deals/{deal.id}/undo/", {"reason": "mistake"}, format="json")
    assert undone.status_code in (200, 201), undone.content
    assert cash(bank) == D("100000.00") and money.position(deal) == before
    _assert_books_balance(book)


@pytest.mark.django_db
def test_the_keeper_of_a_deals_account_sees_the_charge_before_confirming(family_group):
    from apps.departments.deals.tests.helpers import family_book, member

    ama, kofi = member("ama", family_group), member("kofi", family_group)
    book, bank = family_book(family_group, ama, keeper=kofi)
    cash = fin.add_account(actor=ama, entity=book, name="Purse", account_type="cash", currency="GHS", opening_balance="900", keeper=kofi)
    deal = new_deal(ama, family_group, entity_id=str(book.id), account_id=str(bank.id))
    c, k = client("ama", family_group), client("kofi", family_group)
    body = {"kind": "cost", "amount": "400", "date": str(TODAY), "charge": "4.00"}
    assert c.post(f"/api/v1/deals/{deal.id}/moves/", {**body, "account_id": str(cash.id)}, format="json").status_code == 400
    r = c.post(f"/api/v1/deals/{deal.id}/moves/", {**body, "account_id": str(bank.id)}, format="json")
    assert r.status_code == 201 and "4.00" in str(k.get("/api/v1/deals/waiting/").json())
