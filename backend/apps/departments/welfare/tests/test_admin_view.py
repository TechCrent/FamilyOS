"""The console's administrator view of welfare.

The console sees every emergency and every support case in outline. Details need a
read-only grant, and the console never changes a case, whatever its access.
"""
import datetime

import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.departments.families.models import FamilyMembership
from apps.departments.welfare import response as wr
from apps.departments.welfare import services as wf
from apps.departments.welfare.models import WelfareCategory
from apps.platform.authn.services import login_with_password
from apps.platform.authz import private_access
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


def _client(username, family_group):
    """A real token, so the URL-level guard sees who is calling."""
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    # The console has no family membership; the family comes from the request header instead.
    _, token = login_with_password(request=request, username=username, password=PASSWORD, device_fingerprint=f"{username}-d")
    c = APIClient(SERVER_NAME="localhost")
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


@pytest.fixture
def setup(membership, family_group):
    console = _console(membership.person)
    ama = _member(family_group, "ama")
    cat = WelfareCategory.objects.get(family_group=None, code="financial-hardship").id
    case = wf.create_case(account=ama, family_group=family_group, category_id=cat, summary="Rent arrears",
                          details="Landlord gave notice", confidential=True)
    return console, ama, case


@pytest.mark.django_db
def test_console_sees_cases_in_outline_only(setup, family_group):
    console, _, case = setup
    rows = wf.visible_cases(account=console, family_group=family_group)
    assert [(c.id, a.level) for c, a in rows] == [(case.id, "metadata")]
    acc = rows[0][1]
    assert not acc.manage and not acc.assign and not acc.internal_notes


@pytest.mark.django_db
def test_console_sees_every_emergency(setup, family_group):
    console, ama, _ = setup
    assert wr.visible_incidents(account=console, family_group=family_group) == []
    inc = wr.report_incident(account=ama, family_group=family_group, kind="medical", priority="high", description="Fall at home")
    assert [i.id for i in wr.visible_incidents(account=console, family_group=family_group)] == [inc.id]


@pytest.mark.django_db
def test_a_grant_opens_details_but_the_console_still_cannot_change_the_case(setup, family_group):
    console, ama, case = setup
    row = private_access.create_request(
        actor=console, family_group=family_group, subject=ama.person, resource_type="WelfareCase",
        resource_id=str(case.id), reason="Check what help is needed", access_level="view",
    )
    private_access.decide_consent(row=row, actor=ama, decision="view")
    acc = wf.access(wf.Ctx(console, family_group), case)
    assert acc.level == "full" and not acc.manage
    client = _client("admin", family_group)
    r = client.post(f"/api/v1/welfare/cases/{case.id}/status/", {"status": "closed", "reason": "x"}, format="json")
    assert r.status_code == 403, r.content
