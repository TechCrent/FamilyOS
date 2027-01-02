"""The security review of deals: what a new owner may undo, a partner who becomes the owner, a deal on hold, the console's books,
money a partner holds, and names of private deals in Finance."""

from decimal import Decimal

import pytest

from apps.departments.deals import closing, moves, place, places_flow, services
from apps.departments.deals.models import Deal, DealMove, DealPartner
from apps.departments.finance import services as fin
from apps.departments.finance.models import Investment, LargePaymentAlert, Transaction
from apps.departments.places import handover
from apps.departments.places.models import Handover
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

from .helpers import assert_books_balance, cash, console, family_book, member, new_deal, personal_book

pytestmark = pytest.mark.django_db


def put(actor, fg, deal, amount="100", kind="put_in", **kw):
    return moves.record(actor=actor, family_group=fg, deal_id=deal.id, d={"kind": kind, "amount": amount, **kw})


def undo(actor, fg, deal):
    return moves.undo(actor=actor, family_group=fg, deal_id=deal.id)


def again(obj):
    return type(obj).objects.get(pk=obj.pk)


def private_deal(owner, fg, **kw):
    book, bank = personal_book(owner, fg)
    return new_deal(owner, fg, ownership="private", name="Quiet Land Deal", entity_id=str(book.id), account_id=str(bank.id), **kw), book, bank


def held_deal(fg, actor, **kw):
    book, bank = family_book(fg, actor)
    return new_deal(actor, fg, holder="partner", entity_id=str(book.id), account_id=str(bank.id), partners=[{"name": "Kwame"}], **kw), book, bank


def test_a_new_owner_cannot_undo_what_is_in_the_last_owners_book(family_group):
    kofi, ama = member("kofi", family_group), member("ama", family_group)
    deal, book, bank = private_deal(kofi, family_group, partners=[{"name": "Yaw"}])
    yaw = deal.partners.get(ours=False)
    put(kofi, family_group, deal, "500", partner_id=str(yaw.id))
    place.set_owner(again(deal), ama.person, None)
    with pytest.raises(ValidationPlatformError, match="last owner's book"):
        undo(ama, family_group, deal)
    assert not DealMove.objects.filter(deal=deal, kind="reverse").exists()
    assert_books_balance(book)


def test_a_partner_who_becomes_the_owner_keeps_their_own_line(family_group):
    kofi, ama = member("kofi", family_group), member("ama", family_group)
    deal, _, _ = private_deal(kofi, family_group, partners=[{"person_id": str(ama.person.id)}])
    row = deal.partners.get(person=ama.person)
    DealPartner.objects.filter(pk=row.pk).update(agreed_at=deal.created_at)
    put(kofi, family_group, deal, "300", partner_id=str(row.id))
    place.set_owner(again(deal), ama.person, None)
    deal = again(deal)
    assert deal.owner_person_id == ama.person.id and deal.partners.get(ours=True).person_id == ama.person.id
    assert again(row).put_in == Decimal("300.00") and again(row).person_id == ama.person.id
    place.set_owner(deal, kofi.person, None)  # the death was a mistake: it goes back as it was
    assert deal.partners.get(ours=True).person_id == kofi.person.id and deal.partners.get(ours=False).person_id == ama.person.id


def test_a_partner_with_nothing_in_it_is_only_the_owner_afterwards(family_group):
    kofi, ama = member("kofi", family_group), member("ama", family_group)
    deal, _, _ = private_deal(kofi, family_group, partners=[{"person_id": str(ama.person.id)}])
    place.set_owner(again(deal), ama.person, None)
    assert list(deal.partners.values_list("ours", "person_id")) == [(True, ama.person.id)]


def test_a_family_deal_made_private_for_one_of_its_partners(family_group, monkeypatch):
    kofi, ama = member("kofi", family_group), member("ama", family_group)
    deal = new_deal(kofi, family_group, partners=[{"person_id": str(ama.person.id)}])
    monkeypatch.setattr(places_flow, "_owner_person_for", lambda request, d: ama.person)
    request = type("R", (), {"target_id": deal.id, "family_group": family_group})()
    places_flow._to_private(request, "approve", kofi, "")
    assert list(deal.partners.values_list("ours", "person_id")) == [(True, ama.person.id)]


def test_nothing_is_answered_while_a_deal_is_on_hold(family_group):
    kofi, ama = member("kofi", family_group), member("ama", family_group)
    deal, book, bank = private_deal(kofi, family_group, partners=[{"person_id": str(ama.person.id)}])
    DealPartner.objects.filter(deal=deal, ours=False).update(agreed_at=deal.created_at)
    put(kofi, family_group, deal, "100")
    waiting = DealMove.objects.create(deal=deal, seq=9, kind="cost", amount=5, date=moves.today(), account=bank, recorded_by=ama, status="waiting")
    Handover.objects.create(family_group=family_group, target_type="deal", target_id=deal.id, from_person=kofi.person,
                            status=Handover.Status.WAITING, cause="death", starts_at="2026-01-01T00:00:00Z")
    assert handover.blocks("deal", deal, "record")
    with pytest.raises(ValidationPlatformError, match="on hold"):
        moves.confirm(actor=kofi, family_group=family_group, move_id=waiting.id)
    waiting.delete()
    d = again(deal)
    d.status, d.closing = "closing", {"figures": {"profit": "0", "sides": []}}
    d.save()
    for answer in (lambda: closing.confirm(actor=ama, family_group=family_group, deal_id=deal.id, d={}),
                   lambda: closing.dispute(actor=ama, family_group=family_group, deal_id=deal.id, reason="Not what we said")):
        with pytest.raises(ValidationPlatformError, match="on hold"):
            answer()
    assert again(deal).status == "closing"


def test_the_console_cannot_use_a_book_closed_to_it(family_group):
    kofi, steward = member("kofi", family_group), member("steward", family_group)
    book, bank = family_book(family_group, kofi, name="Home")
    type(book).objects.filter(pk=book.pk).update(entity_type="household")
    book.refresh_from_db()
    c = console(steward)
    assert not fin.access_of(c, book).manage
    with pytest.raises(PermissionDeniedError):
        new_deal(c, family_group, run_by_person_id=str(kofi.person.id), entity_id=str(book.id), account_id=str(bank.id))


def test_the_first_money_a_partner_holds_can_be_undone(family_group):
    ama = member("ama", family_group)
    deal, book, bank = held_deal(family_group, ama)
    before = cash(bank)
    move = put(ama, family_group, deal, "1000")
    inv = again(deal).investment
    undo(ama, family_group, deal)
    deal = again(deal)
    assert cash(bank) == before and deal.investment_id is None and services.blockers(deal, "delete") == []
    inv = again(inv)
    assert (inv.status, inv.capital, inv.amount_invested) == ("closed", 0, 0)
    assert again(move).activity.transaction.status == Transaction.Status.REVERSED
    assert_books_balance(book)
    put(ama, family_group, deal, "900")  # typed right this time
    assert cash(bank) == before - 900 and again(deal).investment_id != inv.id


def test_profit_can_come_after_all_the_money_is_back(family_group):
    ama = member("ama", family_group)
    deal, book, bank = held_deal(family_group, ama)
    before = cash(bank)
    put(ama, family_group, deal, "1000")
    put(ama, family_group, deal, "1000", kind="money_back")
    assert again(deal).investment.status == "active"
    put(ama, family_group, deal, "250", kind="money_back")
    assert cash(bank) == before + 250
    closing.propose(actor=ama, family_group=family_group, deal_id=deal.id)
    deal = again(deal)
    assert deal.status == "closed" and deal.investment.status == "closed"
    undo(ama, family_group, deal)
    assert again(deal).status == "open" and again(deal).investment.status == "active"
    undo(ama, family_group, deal)
    assert cash(bank) == before
    assert_books_balance(book)


def test_undoing_a_closing_brings_back_what_was_written_off(family_group):
    ama = member("ama", family_group)
    deal, book, bank = held_deal(family_group, ama)
    fin.FinancialAccessGrant.objects.create(entity=book, account=ama, access_level="approve", granted_by=ama, reason="test")
    put(ama, family_group, deal, "1000")
    put(ama, family_group, deal, "400", kind="money_back")
    closing.propose(actor=ama, family_group=family_group, deal_id=deal.id)
    deal = again(deal)
    assert deal.status == "closed" and deal.investment.status == "written_off"
    undo(ama, family_group, deal)
    deal = again(deal)
    assert deal.status == "open" and (deal.investment.status, deal.investment.capital) == ("active", Decimal("600.00"))
    put(ama, family_group, deal, "600", kind="money_back")
    assert_books_balance(book)


def test_a_private_deals_name_stays_out_of_finance(family_group):
    kofi, ama = member("kofi", family_group), member("ama", family_group)
    deal, book, bank = private_deal(kofi, family_group)
    fin.FinancialAccessGrant.objects.create(entity=book, account=ama, access_level="manage", granted_by=kofi, reason="test")
    LargePaymentAlert.objects.create(entity=book, threshold=10, set_by=kofi)
    put(kofi, family_group, deal, "100")
    told = Notification.objects.filter(recipient=ama, title__startswith="Large payment")
    assert told.exists() and not [n for n in told if "Quiet" in n.title + n.body]

    held = new_deal(kofi, family_group, ownership="private", name="Quiet Boat Deal", holder="partner", entity_id=str(book.id), account_id=str(bank.id),
                    partners=[{"name": "Kwame"}])
    put(kofi, family_group, held, "50")
    put(kofi, family_group, held, "20", kind="money_back")
    inv = Investment.objects.get(entity=book)
    words = [inv.name, inv.platform, inv.notes, *inv.activity.values_list("note", flat=True)]
    assert not [w for w in words if "Quiet" in w or "Kwame" in w]


def test_money_the_console_records_is_followed_by_whoever_runs_the_deal(family_group):
    ama, steward = member("ama", family_group), member("steward", family_group)
    deal, _, bank = held_deal(family_group, ama)
    c = console(steward)
    type(bank).objects.filter(pk=bank.pk).update(custodian=None) if hasattr(bank, "custodian_id") else None
    try:
        put(c, family_group, deal, "100")
    except (PermissionDeniedError, ValidationPlatformError):
        return  # the console may not move this account's money: nothing was recorded
    assert list(again(deal).investment.investors.values_list("person_id", flat=True)) == [ama.person.id]


@pytest.mark.parametrize("bad", [{"currency": 5}, {"currency": ["GHS"]}, {"partners": 7}, {"partners": {"name": "x"}}, {"partners": ["x"]}])
def test_wrong_kinds_of_values_are_refused_in_words(family_group, bad):
    ama = member("ama", family_group)
    with pytest.raises(ValidationPlatformError):
        new_deal(ama, family_group, **bad)
    if "currency" in bad:
        deal = new_deal(ama, family_group)
        with pytest.raises(ValidationPlatformError):
            services.update_deal(actor=ama, deal=deal, d=bad)
    assert Deal.objects.filter(family_group=family_group).count() == ("currency" in bad)
