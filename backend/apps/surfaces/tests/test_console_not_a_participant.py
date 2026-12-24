"""The console manages tasks and events but never takes part in them."""
import datetime

import pytest
from django.utils import timezone

from apps.departments.calendars import planning
from apps.departments.calendars import services as cal
from apps.departments.calendars.models import EventInvitation
from apps.departments.families.models import FamilyMembership
from apps.departments.tasks.services import _check_assignee
from apps.platform.common.exceptions import ValidationPlatformError
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

PASSWORD = "CorrectHorseBattery1!"


def _member(family_group, username):
    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1990, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


@pytest.fixture
def people(family_group):
    ama = _member(family_group, "ama")
    kofi = _member(family_group, "kofi")
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1975, 1, 1))
    console = UserAccount.objects.create_user(username="admin", password=PASSWORD, person=person, is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=console, steward=ama.person)
    return {"ama": ama, "kofi": kofi, "console": console}


@pytest.fixture
def event(people, family_group):
    calendar = cal.create_calendar(account=people["ama"], family_group=family_group, name="Ama", category="personal",
                                   timezone_name="Africa/Accra")
    start = timezone.now() + datetime.timedelta(days=3)
    return cal.create_event(account=people["ama"], calendar=calendar, starts_at=start, ends_at=start + datetime.timedelta(hours=1),
                            timezone_name="Africa/Accra", title="Family meeting")


@pytest.mark.django_db
def test_a_task_cannot_be_assigned_to_the_console(people, family_group):
    with pytest.raises(ValidationPlatformError, match="can't be assigned to the console"):
        _check_assignee(people["console"], family_group)
    _check_assignee(people["kofi"], family_group)  # a member still can


@pytest.mark.django_db
def test_the_console_cannot_be_invited_or_made_an_organiser(people, event):
    with pytest.raises(ValidationPlatformError, match="console can't be invited"):
        planning.invite(account=people["ama"], event=event, usernames=["admin"])
    assert not EventInvitation.objects.filter(event=event, account=people["console"]).exists()
    with pytest.raises(ValidationPlatformError, match="console can't be an organiser"):
        cal.add_organiser(account=people["ama"], event=event, recipient=people["console"])
    planning.invite(account=people["ama"], event=event, usernames=["kofi"])  # a member still can
    assert EventInvitation.objects.filter(event=event, account=people["kofi"]).exists()
