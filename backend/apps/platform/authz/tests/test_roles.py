"""Roles defined and granted from the console."""
import datetime

import pytest
from django.utils import timezone

from apps.platform.audit.models import AuditRecord
from apps.platform.authn.tests.test_console_security import PASSWORD, _client, _login, _member
from apps.platform.authz.catalogue import CATALOGUE, SENSITIVE_CODES
from apps.platform.authz.models import Permission, RoleAssignment
from apps.platform.authz.services import has_permission
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount
from apps.platform.notifications.models import Notification


@pytest.fixture(autouse=True)
def _two_step_rule_on(settings):
    settings.TWO_STEP_REQUIRED_FOR_ADULTS = True


@pytest.fixture
def setup(account, membership, family_group):
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1975, 1, 1))
    holder = UserAccount.objects.create_user(username="admin", password=PASSWORD, person=person, is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=holder, steward=membership.person)
    kofi = _member(family_group, "kofi")
    akua = _member(family_group, "akua", dob=timezone.localdate() - datetime.timedelta(days=365 * 12))
    _, token = _login("admin", "console-laptop")
    return holder, kofi, akua, _client(token, family_group)


def _new_role(console, codes, name="Records keeper"):
    return console.post("/api/v1/authz/roles/", {"name": name, "permissions": codes, "reason": "Someone must keep the records",
                                                 "password": PASSWORD}, format="json")


@pytest.mark.django_db
def test_every_checked_code_is_in_the_catalogue():
    codes = set(Permission.objects.values_list("code", flat=True))
    assert {c for c, _, _ in CATALOGUE} <= codes
    assert {"d11.legal_hold.manage", "d11.records.dispose", "d13.emergency_access.request", "d13.emergency_access.review",
            "d15.safeguarding.manage", "d16.assistance.coordinate"} == SENSITIVE_CODES
    assert all(Permission.objects.get(code=c).is_sensitive for c in SENSITIVE_CODES)


@pytest.mark.django_db
def test_the_console_defines_grants_and_revokes_a_role(setup, family_group):
    holder, kofi, akua, console = setup
    assert not has_permission(account=kofi, family_group=family_group, permission_code="d11.legal_hold.manage")
    r = _new_role(console, ["d11.legal_hold.manage", "d11.records.dispose"])
    assert r.status_code == 201, r.content
    role = r.json()
    assert role["sensitive"] == ["d11.legal_hold.manage", "d11.records.dispose"]
    url = f"/api/v1/authz/roles/{role['id']}/grant/"
    assert console.post(url, {"username": "kofi", "reason": "Kofi keeps the records"}, format="json").status_code == 403  # no password
    r = console.post(url, {"username": "kofi", "reason": "Kofi keeps the records", "password": PASSWORD}, format="json")
    assert r.status_code == 201, r.content
    assert [h["username"] for h in r.json()["holders"]] == ["kofi"]
    assert has_permission(account=kofi, family_group=family_group, permission_code="d11.legal_hold.manage")
    assert Notification.objects.filter(recipient=kofi, title__contains="Records keeper").exists()
    assert AuditRecord.objects.filter(action="authz.role_granted").exists()
    # A second grant of the same role is refused.
    assert console.post(url, {"username": "kofi", "reason": "Again, by mistake", "password": PASSWORD}, format="json").status_code == 400
    holder_id = r.json()["holders"][0]["id"]
    r = console.post(f"/api/v1/authz/roles/{role['id']}/holders/{holder_id}/revoke/", {"reason": "Kofi stepped down", "password": PASSWORD}, format="json")
    assert r.status_code == 200 and r.json()["holders"] == []
    assert not has_permission(account=kofi, family_group=family_group, permission_code="d11.legal_hold.manage")
    assert AuditRecord.objects.filter(action="authz.role_revoked").exists()
    # With nobody holding it, the role can go.
    assert console.delete(f"/api/v1/authz/roles/{role['id']}/", {"reason": "Not needed now", "password": PASSWORD}, format="json").status_code == 204


@pytest.mark.django_db
def test_roles_go_only_to_active_adult_members(setup, family_group):
    holder, kofi, akua, console = setup
    role = _new_role(console, ["d15.safeguarding.manage"], name="Safeguarding").json()
    url = f"/api/v1/authz/roles/{role['id']}/grant/"
    for username in ("akua", "admin", "nobody"):
        r = console.post(url, {"username": username, "reason": "Trying a grant", "password": PASSWORD}, format="json")
        assert r.status_code == 400, (username, r.content)
    assert not RoleAssignment.objects.filter(role_id=role["id"]).exists()
    # Unknown codes are refused; and a sensitive power can't be added to a role a child already holds.
    assert _new_role(console, ["d99.made.up"], name="Odd").status_code == 400
    plain = _new_role(console, ["d02.members.view"], name="Viewer").json()
    assert console.post(f"/api/v1/authz/roles/{plain['id']}/grant/", {"username": "akua", "reason": "Akua may look", "password": PASSWORD},
                        format="json").status_code == 201
    r = console.patch(f"/api/v1/authz/roles/{plain['id']}/", {"permissions": ["d02.members.view", "d15.safeguarding.manage"],
                                                              "reason": "Adding safeguarding", "password": PASSWORD}, format="json")
    assert r.status_code == 400


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_members_cannot_use_the_roles_api(setup, family_group):
    holder, kofi, akua, console = setup
    _, token = _login("kofi", "kofi-phone")
    member = _client(token, family_group)
    assert member.get("/api/v1/authz/roles/").status_code == 403
    assert member.post("/api/v1/authz/roles/", {"name": "Mine", "permissions": ["d02.members.view"], "reason": "I want it",
                                                "password": PASSWORD}, format="json").status_code == 403


@pytest.mark.django_db
def test_rename_keeps_powers_built_in_roles_stay_and_names_can_be_reused(setup, family_group):
    from apps.platform.authz.models import Role

    holder, kofi, akua, console = setup
    role = _new_role(console, ["d02.members.view"], name="Viewer").json()
    r = console.patch(f"/api/v1/authz/roles/{role['id']}/", {"name": "Family viewer", "reason": "Clearer name", "password": PASSWORD}, format="json")
    assert r.status_code == 200 and r.json()["permissions"] == ["d02.members.view"]
    assert console.post("/api/v1/authz/roles/", ["not", "an", "object"], format="json").status_code == 400
    assert console.delete(f"/api/v1/authz/roles/{role['id']}/", {"reason": "Not needed now", "password": PASSWORD}, format="json").status_code == 204
    again = console.post("/api/v1/authz/roles/", {"name": "Viewer", "permissions": ["d04.contacts.manage"], "reason": "Needed again",
                                                  "password": PASSWORD}, format="json")
    assert again.status_code == 201 and again.json()["permissions"] == ["d04.contacts.manage"]
    built_in = Role.objects.create(family_group=family_group, code="steward", name="Steward", is_system=True)
    assert console.patch(f"/api/v1/authz/roles/{built_in.id}/", {"permissions": ["d02.members.view"], "reason": "Trying it",
                                                                 "password": PASSWORD}, format="json").status_code == 403
