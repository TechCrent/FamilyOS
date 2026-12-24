"""The console's administrator view of tasks."""
import datetime

import pytest
from rest_framework.test import APIClient

from apps.departments.families.models import FamilyMembership
from apps.departments.tasks.models import Task
from apps.departments.tasks.services import create_task
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

PASSWORD = "CorrectHorseBattery1!"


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


def _list(account, family_group, query=""):
    client = APIClient(SERVER_NAME="localhost")
    client.force_authenticate(account)
    r = client.get(f"/api/v1/tasks/{query}", HTTP_X_FAMILY_GROUP_ID=str(family_group.id))
    assert r.status_code == 200, r.content
    return {t["title"] for t in r.json()}


@pytest.fixture
def setup(account, membership, family_group):
    console = _console(membership.person)
    kwame = _member(family_group, "kwame", "Kwame Appiah")
    yesterday = datetime.date.today() - datetime.timedelta(days=1)
    create_task(account=console, family_group=family_group, title="Fix the gate", owner_type=Task.OwnerType.FAMILY,
                assignee=kwame, due_date=yesterday)
    create_task(account=console, family_group=family_group, title="Book the hall", owner_type=Task.OwnerType.FAMILY,
                assignee=account)
    create_task(account=kwame, family_group=family_group, title="Kwame's own errand")  # personal: private
    return console, kwame


@pytest.mark.django_db
def test_console_sees_every_family_task_but_no_personal_ones(setup, family_group):
    console, _ = setup
    assert _list(console, family_group) == {"Fix the gate", "Book the hall"}


@pytest.mark.django_db
def test_person_filter_by_id_or_username(setup, family_group):
    console, kwame = setup
    assert _list(console, family_group, f"?person={kwame.person_id}") == {"Fix the gate"}
    assert _list(console, family_group, "?person=kwame") == {"Fix the gate"}
    assert _list(console, family_group, "?person=kwame&role=created") == set()
    assert _list(console, family_group, "?person=nobody") == set()


@pytest.mark.django_db
def test_other_filters_only_narrow(setup, family_group):
    console, _ = setup
    assert _list(console, family_group, "?overdue=1") == {"Fix the gate"}
    assert _list(console, family_group, "?owner_type=family") == {"Fix the gate", "Book the hall"}
    # A member's view is unchanged: the personal task stays theirs.
    _, kwame = setup
    assert "Kwame's own errand" in _list(kwame, family_group)
