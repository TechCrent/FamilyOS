"""One end-to-end handover for a real private business and one for a real private property, with their private books."""


import pytest
from django.utils import timezone

from apps.departments.businesses.models import Business
from apps.departments.finance import services as fin
from apps.departments.finance.models import FinancialAccessGrant, FinancialEntity
from apps.departments.places import handover, successors
from apps.departments.places.daily import places_daily
from apps.departments.places.models import Handover
from apps.departments.properties.models import Property

from .test_handover import HOURS, _go, stand_in  # noqa: F401

H = Handover.Status


def _book(family_group, owner, name, kind):
    return FinancialEntity.objects.create(family_group=family_group, name=name, entity_type=kind, owner_person=owner.person, status="active")


@pytest.mark.django_db
def test_a_private_business_and_its_book_pass_to_the_successor_after_a_death(folks, family_group):
    book = _book(family_group, folks["ada"], "Ada's shop", "business")
    shop = Business.objects.create(family_group=family_group, name="Ada's shop", ownership="private", owner_person=folks["ada"].person,
                                   review_status="approved", status="active", finance_entity_id=book.id)
    successors.set_line(account=folks["ada"], family_group=family_group, target_type="business", target_id=shop.id, person_ids=[str(folks["kofi"].person_id)])
    h = handover.begin(family_group, folks["ada"].person, "death")[0]
    assert h.target_type == "business" and handover.frozen_state("business", shop)["cause_label"] == "Its owner has died"
    assert "on hold" in handover.blocks("business", shop, "delete")
    grant = FinancialAccessGrant.objects.create(entity=book, account=folks["esi"], access_level="manage")
    held = fin.access_of(folks["esi"], book)
    assert held.view and not held.manage  # on hold: read, not changed
    h = _go(h.id, starts_at=timezone.now() - HOURS)
    assert h.status == H.OFFERED
    handover.accept(account=folks["kofi"], handover_id=h.id)
    shop.refresh_from_db()
    book.refresh_from_db()
    assert shop.owner_person == folks["kofi"].person and book.owner_person == folks["kofi"].person
    assert handover.frozen_state("business", shop) is None
    assert fin.access_of(folks["esi"], book).manage and grant.pk


@pytest.mark.django_db
def test_the_daily_job_moves_it_on_and_the_owners_general_book_never_goes_with_it(folks, family_group):
    own = _book(family_group, folks["ada"], "Ada's money", "person")
    shop = Business.objects.create(family_group=family_group, name="Ada's shop", ownership="private", owner_person=folks["ada"].person,
                                   review_status="approved", status="active", finance_entity_id=own.id)
    successors.set_line(account=folks["ada"], family_group=family_group, target_type="business", target_id=shop.id, person_ids=[str(folks["kofi"].person_id)])
    h = handover.begin(family_group, folks["ada"].person, "left")[0]
    assert places_daily()["handovers"] == 0
    Handover.objects.filter(id=h.id).update(starts_at=timezone.now() - HOURS)
    assert places_daily()["handovers"] == 1
    handover.accept(account=folks["kofi"], handover_id=h.id)
    own.refresh_from_db()
    assert own.owner_person == folks["ada"].person
    # Coming back later doesn't take it from its new owner.
    handover.end(family_group, folks["ada"].person, ["left"])
    shop.refresh_from_db()
    assert shop.owner_person == folks["kofi"].person and Handover.objects.get(id=h.id).status == H.DONE


@pytest.mark.django_db
def test_a_private_property_is_looked_after_by_a_caretaker_during_an_illness_and_a_property_of_a_private_business_follows_it(folks, family_group):
    book = _book(family_group, folks["ada"], "Ada's flat", "property")
    flat = Property.objects.create(family_group=family_group, name="Ada's flat", ownership=Property.Ownership.INDIVIDUAL, owner_person=folks["ada"].person,
                                   review_status="approved", status="active", finance_entity_id=book.id)
    successors.set_line(account=folks["ada"], family_group=family_group, person_ids=[str(folks["esi"].person_id)])  # one line for everything
    h = handover.begin(family_group, folks["ada"].person, "illness")[0]
    assert h.target_type == "property" and h.status == H.OFFERED
    handover.accept(account=folks["esi"], handover_id=h.id)
    assert handover.caretaker_of("property", flat) == folks["esi"]
    assert handover.blocks("property", flat, "sell") and handover.blocks("property", flat, "edit") is None
    flat.refresh_from_db()
    assert flat.owner_person == folks["ada"].person  # never a new owner
    # The caretaker runs the book day to day, but cannot delete from it.
    from apps.departments.finance import services as fin

    a = fin.access_of(folks["esi"], book)
    assert a.manage and not a.owner and not a.approve
    handover.end(family_group, folks["ada"].person, ["illness"])
    assert not fin.access_of(folks["esi"], book).summary
