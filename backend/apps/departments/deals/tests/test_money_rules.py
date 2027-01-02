"""A deal's money follows every rule of Finance: it is a money record in its book like any other, so the history,
"started with + in - out = now", the keepers' notices and the large-payment alert all count it."""

import pytest

from apps.departments.deals import closing, moves
from apps.departments.finance import services as fin
from apps.departments.finance.models import Transaction
from apps.platform.common.exceptions import ValidationPlatformError
from apps.platform.notifications.models import Notification

from .helpers import cash, family_book, member, new_deal, personal_book
from .test_private import client

pytestmark = pytest.mark.django_db


@pytest.fixture
def deal(family_group):
    kofi, ama = member("kofi", family_group), member("ama", family_group)
    book, bank = family_book(family_group, kofi)
    d = new_deal(kofi, family_group, entity_id=str(book.id), account_id=str(bank.id), partners=[{"name": "Uncle"}], profit_split="equal")
    return dict(d=d, kofi=kofi, ama=ama, book=book, bank=bank, fg=family_group, p=d.partners.get(ours=False))


def _rec(w, kind, amount, **kw):
    return moves.record(actor=w["kofi"], family_group=w["fg"], deal_id=w["d"].id, d={"kind": kind, "amount": amount, **kw})


def _history(w, query=""):
    r = client(w["kofi"], w["fg"]).get(f"/api/v1/finance/history/?{query}").json()
    return [(x["direction"], x["amount"], x["status"]) for x in (r["results"] if isinstance(r, dict) else r) if x["kind_label"] != "Opening balance"]


def test_every_movement_of_an_account_is_in_the_money_history(deal):
    w = deal
    _rec(w, "put_in", "12000")
    _rec(w, "put_in", "6000", partner_id=str(w["p"].id))  # never touched our account, so it is not in its history
    _rec(w, "cost", "500")
    _rec(w, "money_back", "24000")
    assert sorted(_history(w)) == [("in", "24000.00", "settled"), ("out", "12000.00", "settled"), ("out", "500.00", "settled")]
    assert _history(w, "direction=in") == [("in", "24000.00", "settled")]
    assert cash(w["bank"]) == 100000 - 12000 - 500 + 24000


def test_started_with_plus_in_minus_out_is_what_is_there_now(deal):
    from apps.departments.finance import area_money

    w = deal
    _rec(w, "put_in", "12000")
    _rec(w, "money_back", "15000")
    row = area_money._figures(w["book"], {"period": "all"})["currencies"][0]
    assert (row["in"], row["out"]) == ("15000.00", "12000.00")
    assert str(cash(w["bank"])) == "103000.00" and "103000.00" in {str(v) for v in row.values()}
    assert all(str(v) in ("0", "0.00") for k, v in row.items() if "other" in k)


def test_an_undo_marks_the_record_reversed_and_a_deals_money_is_undone_only_there(deal):
    w = deal
    m = _rec(w, "put_in", "12000")
    tx = Transaction.objects.get(source_type="deal", source_id=str(w["d"].id))
    assert m.transaction_id == tx.id
    assert fin.tx_actions(w["kofi"], tx)["reverse"] is False
    with pytest.raises(ValidationPlatformError, match="deal"):
        fin.change_transaction(actor=w["kofi"], tx=tx, action="reverse", reason="x")
    moves.undo(actor=w["kofi"], family_group=w["fg"], deal_id=w["d"].id, reason="Wrong amount")
    tx.refresh_from_db()
    assert tx.status == "reversed" and tx.reversal_journal_id and tx.status_reason == "Wrong amount"
    assert cash(w["bank"]) == 100000


def test_money_checked_against_a_statement_is_not_undone(deal):
    w = deal
    _rec(w, "put_in", "12000")
    Transaction.objects.filter(source_type="deal").update(status="reconciled")
    with pytest.raises(ValidationPlatformError, match="bank statement"):
        moves.undo(actor=w["kofi"], family_group=w["fg"], deal_id=w["d"].id)


def test_a_large_payment_into_a_deal_is_told_like_any_other(deal):
    w = deal
    fin.set_large_payment_alert(actor=w["kofi"], entity=w["book"], threshold="1000")
    _rec(w, "put_in", "12000")
    assert Notification.objects.filter(recipient=w["kofi"], title__startswith="Large payment").exists()


def test_the_history_opens_the_deal_but_only_for_those_who_know_a_private_one(family_group):
    kofi, ama = member("kofi", family_group), member("ama", family_group)
    book, bank = personal_book(kofi, family_group)
    d = new_deal(kofi, family_group, ownership="private", name="Quiet Land Deal", entity_id=str(book.id), account_id=str(bank.id))
    moves.record(actor=kofi, family_group=family_group, deal_id=d.id, d={"kind": "put_in", "amount": "1000"})
    from apps.departments.finance.models import FinancialAccessGrant

    FinancialAccessGrant.objects.create(entity=book, account=ama, access_level="view", granted_by=kofi, reason="helps me")

    def rows(who):
        r = client(who, family_group).get("/api/v1/finance/history/").json()
        return [x for x in (r["results"] if isinstance(r, dict) else r) if x["amount"] == "1000.00"]

    assert rows(kofi)[0]["deal_id"] == str(d.id)
    seen = rows(ama)
    assert seen and seen[0]["deal_id"] is None and "Quiet" not in str(seen)


def test_a_family_partner_finds_their_share_in_their_own_money(family_group):
    kofi, ama = member("kofi", family_group), member("ama", family_group)
    book, bank = family_book(family_group, kofi)
    d = new_deal(kofi, family_group, entity_id=str(book.id), account_id=str(bank.id), partners=[{"person_id": str(ama.person_id)}])
    from apps.departments.deals import services

    services.answer_naming(actor=ama, deal_id=d.id, family_group=family_group, yes=True)
    p = d.partners.get(ours=False)
    w = dict(d=d, kofi=kofi, fg=family_group)
    _rec(w, "put_in", "6000", partner_id=str(p.id))
    _rec(w, "money_back", "8000")
    closing.propose(actor=kofi, family_group=family_group, deal_id=d.id)
    closing.confirm(actor=ama, family_group=family_group, deal_id=d.id, d={})
    d.refresh_from_db()
    if not closing.settled(d):
        closing.settle(d, kofi)
    _rec(w, "share_paid", "8000", partner_id=str(p.id))
    mine = fin.my_history(account=ama, family_group=family_group)
    assert [(r["direction"], r["amount"]) for r in mine] == [("in", "8000.00")]


def test_a_deal_in_profit_never_hides_what_is_still_in_another(deal):
    from apps.departments.finance import totals

    w = deal
    _rec(w, "put_in", "1000")
    _rec(w, "money_back", "5000")
    other = new_deal(w["kofi"], w["fg"], entity_id=str(w["book"].id), account_id=str(w["bank"].id), name="Second")
    moves.record(actor=w["kofi"], family_group=w["fg"], deal_id=other.id, d={"kind": "put_in", "amount": "300"})
    assert totals.totals_for(w["kofi"], w["fg"])["in_deals"] == [{"currency": "GHS", "amount": "300.00"}]


def test_a_deal_in_a_business_book_leaves_the_business_its_whole_book(family_group):
    from apps.departments.businesses.models import Business
    from apps.departments.finance import area_money
    from apps.departments.finance.models import FinancialEntity

    kofi = member("kofi", family_group)
    book, bank = family_book(family_group, kofi, name="Shop book")
    FinancialEntity.objects.filter(pk=book.pk).update(entity_type="business")
    book.refresh_from_db()
    shop = Business.objects.create(family_group=family_group, name="Shop", finance_entity_id=book.id)
    assert area_money.whole_book(shop, book) and area_money.group_of(book) == "businesses"
    new_deal(kofi, family_group, entity_id=str(book.id), account_id=str(bank.id))
    assert area_money.whole_book(shop, book) and area_money.group_of(book) == "businesses"
