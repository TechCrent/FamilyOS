"""Every approval request in the family, for the console."""
import datetime

import pytest
from rest_framework.test import APIClient

from apps.departments.families.models import FamilyMembership
from apps.departments.tasks.services import create_task
from apps.platform.approvals.models import ApprovalRequest
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

PASSWORD = "CorrectHorseBattery1!"


def _member(family_group, username):
    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1985, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _console(steward):
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1975, 1, 1))
    account = UserAccount.objects.create_user(username="admin", password=PASSWORD, person=person, is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=account, steward=steward)
    return account


def _get(account, family_group, query=""):
    client = APIClient(SERVER_NAME="localhost")
    client.force_authenticate(account)
    return client.get(f"/api/v1/approvals/family/{query}", HTTP_X_FAMILY_GROUP_ID=str(family_group.id))


@pytest.mark.django_db
def test_console_sees_every_request_but_not_private_titles(membership, family_group):
    console = _console(membership.person)
    ama = _member(family_group, "ama")
    kofi = _member(family_group, "kofi")
    secret = create_task(account=ama, family_group=family_group, title="Ama's own errand")  # personal: private
    ApprovalRequest.objects.create(family_group=family_group, department="D02", title="Approve the reunion budget",
                                   status="submitted", requester=kofi)
    ApprovalRequest.objects.create(family_group=family_group, department="D09", title="Pay for Ama's private errand",
                                   status="submitted", requester=ama, source_object_type="Task", source_object_id=str(secret.id))

    assert _get(ama, family_group).status_code == 403
    rows = {r["title"]: r for r in _get(console, family_group).json()}
    assert "Approve the reunion budget" in rows
    assert "Pay for Ama's private errand" not in rows
    hidden = [r for r in rows.values() if r["title_hidden"]]
    assert len(hidden) == 1 and hidden[0]["title"].startswith("A request in")
    assert [r["requester"] for r in _get(console, family_group, "?person=kofi").json()] == ["Kofi"]
