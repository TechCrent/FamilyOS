"""ADR 0003: the console manages families without being a member of any."""

import datetime

import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.surfaces.console import CONSOLE_MANAGER_CODES
from apps.platform.authz.record_visibility import visible_record_ids
from apps.platform.authz.services import has_active_membership, has_permission
from apps.departments.families.models import FamilyMembership
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

PASSWORD = "CorrectHorseBattery1!"


def _login(username, surface=None):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _session, token = login_with_password(
        request=request, username=username, password=PASSWORD,
        device_fingerprint=f"{username}-device", device_label="test", surface=surface,
    )
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


@pytest.fixture
def console(db, account):
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1980, 1, 1))
    holder = UserAccount.objects.create_user(
        username="admin", password=PASSWORD, person=person, is_staff=True, is_console_holder=True
    )
    ConsoleOffice.objects.create(holder=holder, steward=account.person)
    return holder


@pytest.mark.django_db
def test_console_holds_only_the_manager_permissions(console, family_group, membership):
    assert has_permission(account=console, family_group=family_group, permission_code="d02.members.view")
    assert has_permission(account=console, family_group=family_group, permission_code="d05.property.administer")
    for decision in ("d01.approvals.act", "d03.handover.release", "d14.instruments.approve", "d15.welfare.officer", "d04.contacts.view_sensitive"):
        assert decision not in CONSOLE_MANAGER_CODES
        assert not has_permission(account=console, family_group=family_group, permission_code=decision)


@pytest.mark.django_db
def test_console_is_a_virtual_member_with_no_membership_row(console, family_group, other_family, membership):
    assert has_active_membership(person=console.person, family_group=family_group)
    assert has_active_membership(person=console.person, family_group=other_family)
    assert not FamilyMembership.objects.filter(person=console.person).exists()
    console.is_active = False
    console.save(update_fields=["is_active"])
    assert not has_active_membership(person=console.person, family_group=family_group)


@pytest.mark.django_db
def test_console_manages_every_family_and_never_appears_among_members(console, account, family_group, other_family, membership):
    admin = _login("admin", surface="console")
    families = admin.get("/api/v1/families/mine/").json()
    assert {f["family_group_id"] for f in families} == {str(family_group.id), str(other_family.id)}
    assert {f["membership_status"] for f in families} == {"managed"}

    members = admin.get("/api/v1/families/members/", HTTP_X_FAMILY_GROUP_ID=str(family_group.id))
    assert members.status_code == 200, members.content
    body = members.json()
    rows = body if isinstance(body, list) else body.get("results") or body.get("members") or []
    ids = {str(r.get("person_id") or r.get("id")) for r in rows}
    assert str(account.person_id) in ids
    assert str(console.person_id) not in ids


@pytest.mark.django_db
def test_private_records_stay_closed_to_the_console(console, account, family_group, membership):
    from apps.departments.tasks.services import create_task

    personal = create_task(account=account, family_group=family_group, title="My own errand")
    assert visible_record_ids(account=account, family_group=family_group, object_type="Task", object_ids=[personal.id]) == {str(personal.id)}
    assert visible_record_ids(account=console, family_group=family_group, object_type="Task", object_ids=[personal.id]) == set()
