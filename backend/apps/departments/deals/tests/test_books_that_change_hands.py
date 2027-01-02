"""The security review of stages 3 and 4: a book that changes hands, is shared, or belongs to someone else, never carries
or shows money it shouldn't. One test for each finding."""

import pytest

from apps.departments.businesses.models import Business
from apps.departments.deals import access, moves, place, services
from apps.departments.deals.models import Deal, DealMove
from apps.departments.finance import place_ownership
from apps.departments.finance import services as fin
from apps.departments.finance.models import FinancialAccessGrant, FinancialEntity, LedgerAccount
from apps.departments.finance.private_names import search_filter
from apps.departments.places import handover, successors
from apps.departments.places.models import Handover
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .helpers import cash, console, family_book, member, new_deal, personal_book

pytestmark = pytest.mark.django_db


def shop(owner, fg, name="Quiet Shop"):
    """A private business with its own private book holding 1,000."""
    book = fin.create_financial_entity(account=owner, family_group=fg, name=f"{name} book", entity_type="business", place_owner=owner.person)
    bank = fin.add_account(actor=owner, entity=book, name="Till", currency="GHS", opening_balance="1000")
    return Business.objects.create(family_group=fg, name=name, ownership="private", owner_person=owner.person, finance_entity_id=book.id), book, bank


def private_deal(owner, fg, book, bank, **kw):
    return new_deal(owner, fg, ownership="private", name="Quiet Land Deal", entity_id=str(book.id), account_id=str(bank.id), **kw)


def put(actor, fg, deal, amount="100", **kw):
    return moves.record(actor=actor, family_group=fg, deal_id=deal.id, d={"kind": "put_in", "amount": amount, **kw})


def caretaker(deal, fg, owner, who):
    Handover.objects.create(family_group=fg, target_type="deal", target_id=deal.id, from_person=owner.person, to_person=who.person,
                            status=Handover.Status.CARETAKER, cause="illness", starts_at="2026-01-01T00:00:00Z")


# 1
def test_a_search_never_spells_out_a_hidden_name(family_group):
    kofi, ama = member("kofi", family_group), member("ama", family_group)
    shop(kofi, family_group, "Secret House")
    fund, bank = family_book(family_group, ama)
    cat = LedgerAccount.objects.filter(entity=fund, kind="expense", is_archived=False).first()
    fin.record_transaction(actor=ama, entity=fund, kind="expense", amount="5", date=moves.timezone.localdate(), description="Rent: Secret House",
                           account_id=bank.id, category_id=cat.id)
    rows = fund.transactions.all()
    for q in ("Rent: S", "Rent: Secret", "secret", "t: se", "House"):
        assert not search_filter(rows, q, ama, family_group).filter(description__startswith="Rent").exists(), q
    for q in ("Rent", "rent: a private"):
        assert search_filter(rows, q, ama, family_group).filter(description__startswith="Rent").exists(), q
    assert search_filter(rows, "Rent: Secret", kofi, family_group).filter(description__startswith="Rent").exists()


# 2
def test_a_business_cannot_take_another_private_things_money_into_the_family(family_group):
    kofi = member("kofi", family_group)
    a, book, bank = shop(kofi, family_group)
    assert place_ownership.stops_family(a) == []
    deal = private_deal(kofi, family_group, book, bank)
    assert place_ownership.stops_family(a)
    Deal.objects.filter(pk=deal.pk).update(is_archived=True)  # deleting it doesn't take its records out of the book
    assert place_ownership.stops_family(a)


def test_a_deleted_private_deal_keeps_the_book_closed_to_the_console(family_group):
    kofi, steward = member("kofi", family_group), member("steward", family_group)
    c = console(steward)
    book = FinancialEntity.objects.create(family_group=family_group, name="B", entity_type="business", status="active")
    Business.objects.create(family_group=family_group, name="Open Shop", ownership="family", finance_entity_id=book.id)
    assert fin._family_place_book(book)
    Deal.objects.create(family_group=family_group, name="Hidden", ownership="private", owner_person=kofi.person, entity=book, is_archived=True)
    assert not fin._family_place_book(book) and not fin.access_of(c, book).summary


# 3
def test_a_family_deal_stops_when_its_book_became_private(family_group):
    kofi, ama = member("kofi", family_group), member("ama", family_group)
    book, bank = family_book(family_group, kofi)
    deal = new_deal(kofi, family_group, entity_id=str(book.id), account_id=str(bank.id))
    FinancialEntity.objects.filter(pk=book.pk).update(owner_person=ama.person)
    with pytest.raises(ValidationPlatformError):
        put(kofi, family_group, deal)
    assert not deal.moves.exists()


def test_a_waiting_record_cannot_be_confirmed_into_a_book_that_changed_hands(family_group):
    kofi, ama = member("kofi", family_group), member("ama", family_group)
    book, bank = family_book(family_group, kofi, keeper=ama)
    deal = new_deal(kofi, family_group, entity_id=str(book.id), account_id=str(bank.id))
    move = put(kofi, family_group, deal)
    assert move.status == DealMove.Status.WAITING
    FinancialEntity.objects.filter(pk=book.pk).update(owner_person=ama.person)
    with pytest.raises((ValidationPlatformError, PermissionDeniedError)):
        moves.confirm(actor=ama, family_group=family_group, move_id=move.id)


def test_a_restored_deal_lets_go_of_a_book_that_is_someones_now(family_group):
    kofi, ama = member("kofi", family_group), member("ama", family_group)
    book, bank = family_book(family_group, kofi)
    deal = new_deal(kofi, family_group, entity_id=str(book.id), account_id=str(bank.id))
    place.hide(deal, kofi, "")
    FinancialEntity.objects.filter(pk=book.pk).update(owner_person=ama.person)
    deal = Deal.objects.get(pk=deal.pk)
    place.unhide(deal, kofi, {})
    assert Deal.objects.get(pk=deal.pk).entity_id is None


def test_the_old_owners_deal_lets_go_when_the_business_is_handed_over(family_group):
    kofi, ama = member("kofi", family_group), member("ama", family_group)
    a, book, bank = shop(kofi, family_group)
    deal = private_deal(kofi, family_group, book, bank)
    handover._move_book(a, family_group, kofi.person, ama.person)
    assert Deal.objects.get(pk=deal.pk).entity_id is None
    with pytest.raises(ValidationPlatformError):
        put(kofi, family_group, deal)


# 4
def test_a_private_deal_is_handed_over_and_its_own_book_goes_with_it(family_group):
    kofi, ama = member("kofi", family_group), member("ama", family_group)
    book = fin.create_financial_entity(account=kofi, family_group=family_group, name="Deal book", entity_type="business", place_owner=kofi.person)
    bank = fin.add_account(actor=kofi, entity=book, name="Till", currency="GHS", opening_balance="1000")
    deal = private_deal(kofi, family_group, book, bank)
    put(kofi, family_group, deal)
    assert ("deal", deal) in successors.private_places_of(family_group, kofi.person)
    made = handover.begin(family_group, kofi.person, Handover.Cause.DEATH)
    assert [h.target_id for h in made] == [deal.id]
    assert handover.book_blocks(book, "record")
    handover._complete(made[0], ama.person, None)
    deal, book = Deal.objects.get(pk=deal.pk), FinancialEntity.objects.get(pk=book.pk)
    assert (deal.owner_person_id, book.owner_person_id, deal.entity_id) == (ama.person_id, ama.person_id, book.id)
    put(ama, family_group, deal, "50")


def test_a_deal_and_its_business_going_to_one_person_are_not_counted_twice(family_group):
    kofi, ama = member("kofi", family_group), member("ama", family_group)
    a, book, bank = shop(kofi, family_group)
    deal = private_deal(kofi, family_group, book, bank)
    put(kofi, family_group, deal, "300")
    place.set_owner(Deal.objects.get(pk=deal.pk), ama.person, None)
    Business.objects.filter(pk=a.pk).update(owner_person=ama.person)
    handover._move_book(a, family_group, kofi.person, ama.person)
    services.update_deal(actor=ama, deal=Deal.objects.get(pk=deal.pk), d={"entity_id": str(book.id), "account_id": str(bank.id)})
    assert list(deal.moves.values_list("kind", flat=True)) == ["put_in"]
    assert cash(bank) == 700


def test_a_caretaker_never_records_in_or_reads_the_owners_personal_book(family_group):
    kofi, ama = member("kofi", family_group), member("ama", family_group)
    book, bank = personal_book(kofi, family_group)
    deal = private_deal(kofi, family_group, book, bank)
    caretaker(deal, family_group, kofi, ama)
    assert "record" not in access.acts_of(ama, deal)
    with pytest.raises(PermissionDeniedError):
        put(ama, family_group, deal)
    from apps.departments.deals import presenters

    assert "My book" not in str(presenters.detail(deal, access.acts_of(ama, deal), ama))


# 5
def test_a_partners_history_never_names_the_private_book(family_group):
    kofi, ama = member("kofi", family_group), member("ama", family_group)
    _, book, bank = shop(kofi, family_group)
    deal = private_deal(kofi, family_group, book, bank, partners=[{"person_id": str(ama.person_id)}])
    p = deal.partners.get(person=ama.person)
    from apps.departments.finance.models import Transaction

    tx = Transaction.objects.create(entity=book, kind="distribution", status="settled", date=moves.timezone.localdate(), amount="9", currency="GHS",
                                    description="Share of a deal paid out: Quiet Land Deal", source_type="deal", source_id=str(deal.id), created_by=kofi, account=bank)
    DealMove.objects.create(deal=deal, seq=1, kind="share_paid", amount="9", date=tx.date, partner=p, account=bank, status="recorded", transaction=tx)
    rows = [r for r in fin.my_history(account=ama, family_group=family_group) if r["id"] == str(tx.id)]
    assert rows and rows[0]["fund"] == "Quiet Land Deal" and rows[0]["fund_id"] == "" and "Quiet Shop" not in str(rows)


# 7
def test_keeping_one_account_of_a_business_book_is_not_enough_to_run_a_deal_from_it(family_group):
    kofi, ama = member("kofi", family_group), member("ama", family_group)
    book, bank = family_book(family_group, kofi, keeper=ama)
    FinancialEntity.objects.filter(pk=book.pk).update(entity_type="business")
    with pytest.raises(PermissionDeniedError):
        new_deal(ama, family_group, entity_id=str(book.id), account_id=str(bank.id))
    FinancialAccessGrant.objects.create(entity=book, account=ama, access_level="manage", granted_by=kofi, reason="x")
    assert new_deal(ama, family_group, entity_id=str(book.id), account_id=str(bank.id)).entity_id == book.id


# 8
def test_a_second_tap_does_not_record_the_same_money_twice(family_group):
    kofi = member("kofi", family_group)
    book, bank = family_book(family_group, kofi)
    deal = new_deal(kofi, family_group, entity_id=str(book.id), account_id=str(bank.id))
    put(kofi, family_group, deal)
    with pytest.raises(ValidationPlatformError):
        put(kofi, family_group, deal)
    put(kofi, family_group, deal, "101")
    assert deal.moves.count() == 2


# 9
def test_the_daily_job_leaves_a_shared_book_alone(family_group):
    from apps.departments.properties.models import Property

    kofi = member("kofi", family_group)
    book = FinancialEntity.objects.create(family_group=family_group, name="Old", entity_type="property", status="active")
    Property.objects.create(family_group=family_group, name="Old House", ownership="individual", owner_person=kofi.person, finance_entity_id=book.id)
    Business.objects.create(family_group=family_group, name="Open Shop", ownership="family", finance_entity_id=book.id)
    assert place_ownership.settle_older_books() == 0
    Business.objects.all().update(finance_entity_id=None)
    assert place_ownership.settle_older_books() == 1


def test_ordinary_money_is_never_recorded_for_a_deal(family_group):
    """It would count as income or a cost, and the deal's own figures would never see it: a deal's money is added from the deal."""
    from apps.departments.finance import marks_api, submissions

    kofi = member("kofi", family_group)
    book, bank = family_book(family_group, kofi)
    deal = new_deal(kofi, family_group, entity_id=str(book.id), account_id=str(bank.id))
    bare = new_deal(kofi, family_group, name="No book yet")
    with pytest.raises(ValidationPlatformError):
        marks_api.parse([{"target_type": "deal", "target_id": str(deal.id)}])
    with pytest.raises(ValidationPlatformError):
        submissions.send(actor=kofi, family=family_group, d={"target_type": "deal", "target_id": str(deal.id), "direction": "in", "amount": "5",
                                                            "date": "2026-01-01", "description": "x"})
    assert marks_api.places_to_mark(kofi, family_group, book) == []
    assert [(p["id"], p["can_set_up"]) for p in submissions.places_for_sending(kofi, family_group)] == [(str(bare.id), True)]
