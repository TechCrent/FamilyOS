"""A private business and the properties it owns are one thing: private, and kept together."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.businesses import services as bs
from apps.departments.businesses.models import Business, BusinessMember
from apps.departments.finance import area_money, place_ownership
from apps.departments.finance import services as fin
from apps.departments.finance.models import FinancialAccessGrant, FinancialAccount, FinancialEntity
from apps.departments.places import asking, handover, lifecycle, registry, successors
from apps.departments.places import requests as pr
from apps.departments.places.daily import places_daily
from apps.departments.places.models import Handover, PlaceRequest
from apps.departments.properties import services as ps
from apps.departments.properties.models import FarmUnit, Property, PropertyAccessGrant

from .test_handover import stand_in  # noqa: F401
from .test_review_findings import _reviewer


@pytest.fixture
def held(folks, family_group):
    """Ada's private business, a property it owns, and that property's own book."""
    ada = folks["ada"]
    shop = bs.propose_business(account=ada, family_group=family_group, name="Ada Holdings", ownership_choice="private")
    plot = ps.propose_property(account=ada, family_group=family_group, name="Secret plot", ownership="business", business_id=str(shop.id))
    book = area_money.set_book(actor=ada, family=family_group, kind="property", area_id=plot.id, create=True)
    plot.refresh_from_db()
    return shop, plot, book


@pytest.mark.django_db
def test_the_business_cannot_go_while_it_owns_a_property_and_is_never_erased(folks, family_group, held):
    shop, plot, _ = held
    asked = asking.options(actor=folks["ada"], family_group=family_group, kind="delete", target_type="business", target_id=shop.id)
    assert any("Secret plot" in line for line in asked["blockers"])
    assert registry.kind_of("business").has_history(shop)


@pytest.mark.django_db
def test_a_property_whose_business_is_gone_stays_closed(folks, family_group, held):
    _reviewer(folks["esi"], family_group)
    shop, plot, _ = held
    Business.objects.filter(id=shop.id).delete()
    plot = Property.objects.get(id=plot.id)
    for who in ("console", "esi", "kofi"):
        assert ps.actions_for(folks[who], plot) == set()


@pytest.mark.django_db
def test_its_propertys_book_becomes_family_money_with_it_and_private_again(folks, family_group, held):
    _reviewer(folks["esi"], family_group)
    shop, plot, book = held
    assert book.owner_person_id == folks["ada"].person_id
    req = asking.ask(actor=folks["ada"], family_group=family_group, kind="to_family", target_type="business", target_id=shop.id, reason="We share it")
    assert not any(a.assignee_id == folks["console"].id for a in req.approval.assignments.all())  # somebody else can answer
    pr.decide(request=req, actor=folks["esi"], decision="approve")
    book.refresh_from_db()
    assert not book.is_personal and fin.access_of(folks["ada"], book).manage
    grant = PropertyAccessGrant.objects.create(property=plot, grantee=folks["yaw"], actions=["view"], granted_by=folks["ada"])
    asked = asking.options(actor=folks["ada"], family_group=family_group, kind="to_private", target_type="business", target_id=shop.id)
    assert any("Secret plot" in line for line in asked["blockers"])
    grant.delete()
    asked = asking.options(actor=folks["ada"], family_group=family_group, kind="to_private", target_type="business", target_id=shop.id)
    assert asked["allowed"], asked
    place_ownership.make_private(Business.objects.get(id=shop.id), folks["ada"].person, folks["ada"])
    book.refresh_from_db()
    assert book.owner_person_id == folks["ada"].person_id


@pytest.mark.django_db
def test_the_propertys_book_freezes_and_goes_to_the_successor(folks, family_group, held):
    _, plot, book = held
    FinancialAccessGrant.objects.create(entity=book, account=folks["yaw"], access_level="manage")
    successors.set_line(account=folks["ada"], family_group=family_group, person_ids=[str(folks["kofi"].person_id)])
    handover.begin(family_group, folks["ada"].person, "left")
    assert not fin.access_of(folks["yaw"], book).manage
    Handover.objects.update(starts_at=timezone.now() - datetime.timedelta(hours=1))
    places_daily()
    handover.accept(account=folks["kofi"], handover_id=Handover.objects.get().id)
    book.refresh_from_db()
    assert fin.access_of(folks["kofi"], book).owner and not fin.access_of(folks["ada"], book).summary


@pytest.mark.django_db
def test_a_farm_record_or_a_contact_keeps_a_deleted_place(folks, family_group):
    from apps.departments.contacts.models import ContactRecord

    ada = folks["ada"]
    farm = ps.propose_property(account=ada, family_group=family_group, name="Farm", ownership="individual")
    empty = ps.propose_property(account=ada, family_group=family_group, name="Mistake", ownership="individual")
    FarmUnit.objects.create(property=farm, name="Field 1")
    shop = bs.propose_business(account=ada, family_group=family_group, name="Shop", ownership_choice="private")
    kinds = registry.kind_of("property"), registry.kind_of("business")
    assert kinds[0].has_history(farm) and not kinds[0].has_history(empty) and not kinds[1].has_history(shop)
    assert ContactRecord._meta.get_field("business").remote_field.model is Business  # points at it, so it is covered
    for p in (farm, empty):
        asking.ask(actor=ada, family_group=family_group, kind="delete", target_type="property", target_id=p.id)
    PlaceRequest.objects.update(restorable_until=timezone.now() - datetime.timedelta(days=1))
    lifecycle.clean_up()
    assert Property.objects.filter(id=farm.id).exists() and not Property.objects.filter(id=empty.id).exists()


@pytest.mark.django_db
def test_an_older_book_somebody_else_keeps_waits_until_that_is_settled(folks, family_group):
    ada = folks["ada"].person
    book = FinancialEntity.objects.create(family_group=family_group, name="Flat", entity_type="property", status="active")
    Property.objects.create(family_group=family_group, name="Flat", ownership="individual", owner_person=ada, status="active", review_status="approved",
                            finance_entity_id=book.id)
    till = FinancialAccount.objects.create(entity=book, name="Till", account_type="cash", currency="GHS", keeper=folks["yaw"])
    assert place_ownership.settle_older_books() == 0
    till.keeper = None
    till.save()
    assert place_ownership.settle_older_books() == 1
    book.refresh_from_db()
    assert book.owner_person_id == ada.id


@pytest.mark.django_db
def test_an_adult_who_lets_someone_else_run_it_is_left_alone(folks, family_group):
    b = bs.propose_business(account=folks["ada"], family_group=family_group, name="Shop", ownership_choice="private")
    BusinessMember.objects.filter(business=b, account=folks["ada"]).update(ended_at=timezone.now())
    BusinessMember.objects.create(business=b, account=folks["yaw"], role="owner")
    places_daily()
    assert BusinessMember.objects.filter(business=b, account=folks["yaw"], ended_at__isnull=True).exists()


@pytest.mark.django_db
def test_living_there_does_not_show_a_private_propertys_name(folks, family_group):
    from apps.departments.households import services as hs
    from apps.departments.households.models import Household, HouseholdProperty
    from apps.departments.households.views import _household

    flat = ps.propose_property(account=folks["ada"], family_group=family_group, name="Secret flat", ownership="individual")
    h = Household.objects.create(family_group=family_group, name="Home", created_by=folks["ada"])
    HouseholdProperty.objects.create(household=h, property=flat)
    seen = {who: _household(h, hs.View(level="admin"), True, folks[who])["properties"][0]["name"] for who in ("ada", "kofi", "console")}
    assert seen == {"ada": "Secret flat", "kofi": "A private property", "console": "A private property"}


