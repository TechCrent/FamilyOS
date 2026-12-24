"""The console's administrator view of the calendar."""
import datetime
from datetime import timezone as dt_tz

import pytest
from rest_framework.test import APIClient

from apps.departments.calendars import planning, services
from apps.departments.families.models import FamilyMembership
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

PASSWORD = "CorrectHorseBattery1!"
T0 = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=dt_tz.utc)


def _member(family_group, username, name):
    person = Person.objects.create(legal_name=name, date_of_birth=datetime.date(1990, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _console(steward):
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1975, 1, 1))
    account = UserAccount.objects.create_user(username="admin", password=PASSWORD, person=person, is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=account, steward=steward)
    return account


def _titles(account, family_group, query=""):
    client = APIClient(SERVER_NAME="localhost")
    client.force_authenticate(account)
    sep = "&" if query else ""
    r = client.get(
        f"/api/v1/calendar/events/?from=2026-11-01T00:00:00Z&to=2027-01-01T00:00:00Z{sep}{query}",
        HTTP_X_FAMILY_GROUP_ID=str(family_group.id),
    )
    assert r.status_code == 200, r.content
    return {e["title"] for e in r.json()}


@pytest.fixture
def setup(membership, family_group):
    console = _console(membership.person)
    ama = _member(family_group, "ama", "Ama Appiah")
    kwame = _member(family_group, "kwame", "Kwame Appiah")
    family_cal = services.create_calendar(
        account=console, family_group=family_group, name="Family", category="family", owner_type="family", visibility="family",
    )
    lunch = services.create_event(account=console, calendar=family_cal, title="Family lunch", starts_at=T0, ends_at=T0 + datetime.timedelta(hours=2))
    planning.invite(account=console, event=lunch, usernames=["kwame"])
    services.create_event(account=console, calendar=family_cal, title="Clean-up day", starts_at=T0, ends_at=T0 + datetime.timedelta(hours=3))
    own = services.create_calendar(account=ama, family_group=family_group, name="Ama", category="personal")
    services.create_event(account=ama, calendar=own, title="Ama's dentist", starts_at=T0, ends_at=T0 + datetime.timedelta(hours=1))
    return console, kwame


@pytest.mark.django_db
def test_console_sees_family_events_but_not_private_ones(setup, family_group):
    console, _ = setup
    assert _titles(console, family_group) == {"Family lunch", "Clean-up day"}


@pytest.mark.django_db
def test_person_and_reply_filters(setup, family_group):
    console, kwame = setup
    assert _titles(console, family_group, f"person={kwame.person_id}") == {"Family lunch"}
    assert _titles(console, family_group, "person=kwame&reply=pending") == {"Family lunch"}
    assert _titles(console, family_group, "person=kwame&reply=accepted") == set()
