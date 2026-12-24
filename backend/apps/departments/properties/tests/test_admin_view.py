"""The console's administrator view of property."""
import datetime

import pytest
from rest_framework.test import APIClient

from apps.departments.families.models import FamilyMembership
from apps.departments.properties import services as ps
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

PASSWORD = "CorrectHorseBattery1!"


def _member(family_group, username):
    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1980, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _console(steward):
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1975, 1, 1))
    account = UserAccount.objects.create_user(username="admin", password=PASSWORD, person=person, is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=account, steward=steward)
    return account


def _names(account, family_group, query=""):
    client = APIClient(SERVER_NAME="localhost")
    client.force_authenticate(account)
    r = client.get(f"/api/v1/properties/{query}", HTTP_X_FAMILY_GROUP_ID=str(family_group.id))
    assert r.status_code == 200, r.content
    return {p["name"] for p in r.json()}


@pytest.mark.django_db
def test_console_sees_family_property_not_private_and_filters_narrow(membership, family_group):
    console = _console(membership.person)
    kofi = _member(family_group, "kofi")
    ama = _member(family_group, "ama")
    house = ps.propose_property(account=kofi, family_group=family_group, name="East Legon House", city="Accra")
    ps.review_registration(account=console, prop=house, decision="approve")
    plot = ps.propose_property(account=ama, family_group=family_group, name="Kumasi plot", city="Kumasi", property_type="land")
    ps.review_registration(account=console, prop=plot, decision="approve")
    flat = ps.propose_property(account=ama, family_group=family_group, name="Ama's own flat", ownership="individual", owner_person=ama.person)

    # Reviewing a registration is an administrative duty: a private property is shown to
    # the console while it waits for review, and becomes private once approved.
    assert _names(console, family_group) == {"East Legon House", "Kumasi plot", "Ama's own flat"}
    ps.review_registration(account=console, prop=flat, decision="approve")
    assert _names(console, family_group) == {"East Legon House", "Kumasi plot"}
    assert _names(console, family_group, "?person=kofi") == {"East Legon House"}
    assert _names(console, family_group, f"?person={ama.person_id}") == {"Kumasi plot"}
    assert _names(console, family_group, "?type=land") == {"Kumasi plot"}
    assert _names(console, family_group, "?open_maintenance=1") == set()
