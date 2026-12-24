"""The first-run page: one form makes the family, the owner's two accounts and the authenticator, once."""

import datetime

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.departments.families.models import FamilyGroup, FamilyMembership
from apps.platform.audit.models import AuditRecord
from apps.platform.authn import totp
from apps.platform.authn.models import AuthSession, MfaRecoveryCode, TotpAuthenticator
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

pytestmark = pytest.mark.django_db

CODE = "green-river-sunrise-42"
DETAILS = {
    "setup_code": CODE,
    "family_name": "Appiah Family",
    "legal_name": "Kofi Appiah",
    "date_of_birth": "1970-01-01",
    "admin_username": "office",
    "admin_password": "Quiet-Harbour-71",
    "member_username": "kofi",
    "member_password": "Amber-Lantern-58",
}


@pytest.fixture(autouse=True)
def _setup_code(settings):
    settings.SETUP_CODE = CODE
    settings.CONSOLE_SESSION_COOKIE = False  # the cookie has its own tests (test_session_proof.py)
    cache.clear()


def _post(step, **changes):
    return APIClient().post(f"/api/v1/auth/setup/{step}", {**DETAILS, **changes}, format="json")


def _finish(**changes):
    secret = changes.pop("secret", None) or totp.new_secret()
    otp = changes.pop("otp_code", None) or totp.code_at_step(secret, totp.current_step())
    return _post("finish/", secret=secret, otp_code=otp, device_fingerprint="laptop", device_label="Laptop", **changes)


def _nothing_saved():
    return not (UserAccount.objects.exists() or FamilyGroup.objects.exists() or Person.objects.exists()
                or ConsoleOffice.objects.exists() or AuthSession.objects.exists())


def test_a_new_server_asks_for_setup_and_says_nothing_else():
    assert APIClient().get("/api/v1/auth/setup/").json() == {"needed": True, "ready": True}


@pytest.mark.parametrize("value", ["", "short"])
def test_without_a_proper_setup_code_nobody_can_start(settings, value):
    settings.SETUP_CODE = value
    assert APIClient().get("/api/v1/auth/setup/").json() == {"needed": True, "ready": False}
    assert _post("code/", setup_code=value).status_code == 403
    assert _finish(setup_code=value).status_code == 403
    assert _nothing_saved()


def test_every_step_needs_the_setup_code():
    assert _post("code/").status_code == 200
    for wrong in ("", "wrong-code-entirely", None):  # nine tries, under the limit
        assert _post("code/", setup_code=wrong).status_code == 403
        assert _post("authenticator/", setup_code=wrong).status_code == 403
        assert _finish(setup_code=wrong).status_code == 403
    assert _nothing_saved()


def test_guessing_the_code_is_stopped():
    codes = {_post("code/", setup_code=f"guess-number-{n}").status_code for n in range(40)}
    assert codes == {403, 429}
    assert _post("code/").status_code == 429


def test_the_authenticator_step_checks_the_details_and_saves_nothing():
    r = _post("authenticator/")
    assert r.status_code == 200
    assert r.json()["otpauth_uri"].startswith("otpauth://totp/") and len(r.json()["secret"]) == 32
    assert _nothing_saved()


@pytest.mark.parametrize("field,value", [
    ("family_name", " "), ("family_name", "!!!"), ("family_name", "x" * 256), ("legal_name", ""), ("legal_name", "x" * 256),
    ("date_of_birth", "yesterday"), ("date_of_birth", ""), ("date_of_birth", "2999-01-01"),
    ("admin_username", ""), ("admin_username", "has space"), ("admin_username", "x" * 151),
    ("member_username", "OFFICE"), ("admin_password", "short"), ("admin_password", "password123"),
    ("member_password", ""), ("member_password", DETAILS["admin_password"]), ("legal_name", ["a", "list"]),
])
def test_a_bad_detail_names_its_field_and_saves_nothing(field, value):
    for r in (_post("authenticator/", **{field: value}), _finish(**{field: value})):
        assert r.status_code == 400, r.content
        assert r.json()["error"]["details"]["field"] == field
    assert _nothing_saved()


def test_a_child_cannot_set_the_family_up():
    born = (timezone.localdate() - datetime.timedelta(days=365 * 12)).isoformat()
    r = _finish(date_of_birth=born)
    assert (r.status_code, r.json()["error"]["details"]["field"]) == (400, "date_of_birth")
    assert _nothing_saved()


@pytest.mark.parametrize("bad", [{"otp_code": "000"}, {"secret": "not base32!"}, {"secret": "AAAA"}])
def test_a_wrong_authenticator_code_saves_nothing(bad):
    r = _finish(**({"otp_code": "123456"} | bad))
    assert (r.status_code, r.json()["error"]["details"]["field"]) == (400, "otp_code")
    assert _nothing_saved()


def test_finishing_makes_everything_linked_and_signs_in():
    r = _finish()
    assert r.status_code == 201, r.content
    body = r.json()
    family = FamilyGroup.objects.get()
    assert (family.name, family.slug, family.status) == ("Appiah Family", "appiah-family", "active")
    office = ConsoleOffice.objects.select_related("holder", "steward").get()
    member = UserAccount.objects.get(username="kofi")
    assert office.holder.username == "office" and office.holder.is_console_holder and office.holder.is_staff
    assert office.steward_id == member.person_id != office.holder.person_id
    assert not member.is_console_holder and not member.is_staff and member.realm == "family"
    assert FamilyMembership.objects.get().person_id == member.person_id  # the office is nobody's relative
    assert office.holder.check_password(DETAILS["admin_password"]) and member.check_password(DETAILS["member_password"])
    assert TotpAuthenticator.objects.get().account_id == office.holder_id and TotpAuthenticator.objects.get().is_confirmed
    assert len(body["recovery_codes"]) == MfaRecoveryCode.objects.filter(account=office.holder).count() > 0
    assert AuditRecord.objects.filter(action="auth.first_setup", family_group=family).exists()
    dump = str(list(AuditRecord.objects.values()))
    assert not any(DETAILS[k] in dump for k in ("setup_code", "admin_password", "member_password"))

    assert body["family_group_id"] == str(family.id) and body["surface"] == "console"
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {body['token']}", HTTP_X_FAMILY_GROUP_ID=body["family_group_id"])
    for path in ("families/mine/", "tasks/", "families/members/", "dashboards/family-overview/", "approvals/queue/",
                 "activity/feed/", "calendar/events/", "messages/conversations/", "welfare/incidents/"):
        got = client.get(f"/api/v1/{path}")
        assert got.status_code == 200, (path, got.content[:200])


def test_the_page_closes_for_good_afterwards():
    assert _finish().status_code == 201
    assert APIClient().get("/api/v1/auth/setup/").json() == {"needed": False, "ready": False}
    for r in (_post("code/"), _post("authenticator/"), _finish(admin_username="second", member_username="third")):
        assert r.status_code == 403
    assert UserAccount.objects.count() == 2 and FamilyGroup.objects.count() == 1


def test_a_server_with_a_family_or_any_account_is_never_open(family_group):
    assert APIClient().get("/api/v1/auth/setup/").json()["needed"] is False
    assert _finish().status_code == 403


def test_a_server_with_an_account_but_no_family_is_never_open(account):
    assert APIClient().get("/api/v1/auth/setup/").json()["needed"] is False
    assert _finish().status_code == 403
