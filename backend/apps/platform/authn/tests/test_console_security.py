"""The console's Security tab and required two-step sign-in."""
import datetime

import pytest
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import APIClient

from apps.departments.families.models import FamilyMembership
from apps.platform.audit.models import AuditRecord
from apps.platform.authn import totp
from apps.platform.authn.models import AuthSession, RegisteredDevice
from apps.platform.authn.services import login_with_password
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount
from apps.platform.notifications.models import Notification

PASSWORD = "CorrectHorseBattery1!"


def _request():
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    return request


def _login(username, device):
    return login_with_password(request=_request(), username=username, password=PASSWORD, device_fingerprint=device, device_label=device)


def _client(token, family_group=None):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    if family_group is not None:
        c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


def _member(family_group, username, dob=datetime.date(1990, 1, 1)):
    person = Person.objects.create(legal_name=username.title(), date_of_birth=dob)
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


@pytest.fixture(autouse=True)
def _two_step_rule_on(settings):
    settings.TWO_STEP_REQUIRED_FOR_ADULTS = True


@pytest.fixture
def setup(account, membership, family_group):
    """Ada (the `account` fixture) is the steward. Kofi is an adult member, Akua a child."""
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1975, 1, 1))
    holder = UserAccount.objects.create_user(username="admin", password=PASSWORD, person=person, is_staff=True,
                                             is_console_holder=True)
    ConsoleOffice.objects.create(holder=holder, steward=membership.person)
    kofi = _member(family_group, "kofi")
    akua = _member(family_group, "akua", dob=timezone.localdate() - datetime.timedelta(days=365 * 12))
    _, console_token = _login("admin", "console-laptop")
    return holder, account, kofi, akua, _client(console_token)


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_the_console_sees_and_ends_sessions_with_its_password(setup, family_group):
    holder, ada, kofi, akua, console = setup
    session, _ = _login("kofi", "kofi-phone")
    rows = console.get("/api/v1/auth/console/sessions/").json()
    assert any(r["id"] == str(session.id) for r in rows)
    url = f"/api/v1/auth/console/sessions/{session.id}/end/"
    assert console.post(url, {"password": "wrong"}, format="json").status_code == 403
    assert console.post(url, {}, format="json").status_code == 403
    assert console.post(url, {"password": PASSWORD}, format="json").status_code == 200
    session.refresh_from_db()
    assert not session.is_active
    assert Notification.objects.filter(recipient=kofi, tag="security", title__contains="signed you out").exists()
    assert AuditRecord.objects.filter(action="auth.console_session_ended").exists()


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_members_cannot_use_the_console_security_endpoints(setup, family_group):
    holder, ada, kofi, akua, console = setup
    _, token = _login("kofi", "kofi-phone")
    assert _client(token).get("/api/v1/auth/console/sessions/").status_code == 403


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_the_stewards_family_app_sessions_can_be_ended_but_not_the_consoles(setup, family_group):
    holder, ada, kofi, akua, console = setup
    session, _ = _login("ada", "ada-phone")
    r = console.post(f"/api/v1/auth/console/people/{ada.person_id}/end-sessions/", {"password": PASSWORD}, format="json")
    assert r.status_code == 200 and r.json()["ended"] >= 1
    session.refresh_from_db()
    assert not session.is_active
    # The console's own session is separate and untouched.
    assert AuthSession.objects.filter(account=holder, is_active=True).exists()
    assert console.get("/api/v1/auth/console/sessions/").status_code == 200
    # The console's sessions and phones never show in the family lists.
    assert all(r["username"] != "admin" for r in console.get("/api/v1/auth/console/sessions/").json())
    assert all(p["username"] != "admin" for p in console.get("/api/v1/auth/console/devices/").json()["people"])


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_adults_get_a_deadline_children_are_exempt_and_the_console_can_remind(setup, family_group):
    holder, ada, kofi, akua, console = setup
    _login("kofi", "kofi-phone")
    _login("akua", "akua-phone")
    kofi.refresh_from_db()
    akua.refresh_from_db()
    assert kofi.two_step_due_at and akua.two_step_due_at is None
    rows = {r["username"]: r for r in console.get("/api/v1/auth/console/protection/").json()}
    assert rows["kofi"]["two_step"] == "due" and rows["akua"]["two_step"] == "exempt"
    assert console.post(f"/api/v1/auth/console/protection/{kofi.person_id}/nudge/").status_code == 200
    assert Notification.objects.filter(recipient=kofi, tag="security", title__startswith="Add two-step").count() == 2


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_after_the_deadline_only_setting_up_two_step_is_allowed(setup, family_group):
    holder, ada, kofi, akua, console = setup
    _, token = _login("kofi", "kofi-phone")
    UserAccount.objects.filter(id=kofi.id).update(two_step_due_at=timezone.now() - datetime.timedelta(minutes=1))
    c = _client(token, family_group)
    blocked = c.get("/api/v1/tasks/")
    assert blocked.status_code == 403 and blocked.json()["error"]["code"] == "two_step_required"
    assert c.get("/api/v1/auth/mfa/").status_code == 200
    setup_r = c.post("/api/v1/auth/mfa/totp/setup/", {"password": PASSWORD}, format="json")
    assert setup_r.status_code == 200, setup_r.content
    secret = setup_r.json()["secret"]
    code = totp.code_at_step(secret, totp.current_step())
    assert c.post("/api/v1/auth/mfa/totp/confirm/", {"code": code}, format="json").status_code == 200
    kofi.refresh_from_db()
    assert kofi.two_step_due_at is None
    assert c.get("/api/v1/tasks/").status_code == 200
    # And an adult can't turn it off while it's required.
    later = totp.code_at_step(secret, totp.current_step() + 1)
    off = c.post("/api/v1/auth/mfa/totp/disable/", {"password": PASSWORD, "code": later}, format="json")
    assert off.status_code == 400


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_failed_sign_ins_and_new_phones_show_as_alerts_and_the_console_can_unlock(setup, family_group, settings):
    holder, ada, kofi, akua, console = setup
    settings.LOGIN_MAX_FAILURES = 3
    _login("kofi", "kofi-phone")  # a new phone is always flagged
    for _ in range(3):
        with pytest.raises(Exception):
            login_with_password(request=_request(), username="kofi", password="nope", device_fingerprint="kofi-phone")
    with pytest.raises(Exception):  # locked out, even with the right password
        _login("kofi", "kofi-phone")
    kinds = {a["kind"] for a in console.get(f"/api/v1/auth/console/sign-in-alerts/?person={kofi.person_id}").json()}
    assert {"device_registered", "login_failed", "login_locked_out"} <= kinds
    problems = console.get("/api/v1/auth/console/sign-in-alerts/?problems=1").json()
    assert all(a["problem"] for a in problems)
    assert any(a.get("still_locked") for a in problems if a["kind"] == "login_locked_out")
    r = console.post(f"/api/v1/auth/console/people/{kofi.person_id}/unlock/", {"password": PASSWORD}, format="json")
    assert r.status_code == 200
    # Once cleared, the server says so and refuses to clear it again.
    problems = console.get("/api/v1/auth/console/sign-in-alerts/?problems=1").json()
    assert not any(a.get("still_locked") for a in problems if a["kind"] == "login_locked_out")
    again = console.post(f"/api/v1/auth/console/people/{kofi.person_id}/unlock/", {"password": PASSWORD}, format="json")
    assert again.status_code == 400
    _login("kofi", "kofi-phone")  # works again
    assert AuthSession.objects.filter(account=kofi, is_active=True).exists()


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_revoking_an_approved_phone_tells_its_owner_why(setup, family_group):
    """Every revoke by the console is told to the owner, with the reason."""
    from apps.platform.authn.models import RegisteredDevice
    from apps.platform.authn.services import revoke_device

    holder, ada, kofi, akua, console = setup
    _login("kofi", "kofi-phone")
    device = RegisteredDevice.objects.get(account=kofi, device_label="kofi-phone")
    request = _request()
    session = AuthSession.objects.filter(account=holder, is_active=True).first()
    request.auth_session = session
    revoke_device(account=holder, device_id=device.id, reason="Phone reported stolen", password=PASSWORD, request=request)
    n = Notification.objects.get(recipient=kofi, title="A phone was signed out of your account")
    assert "Phone reported stolen" in n.body and n.tag == "security"


@pytest.mark.django_db
def test_the_consoles_own_security_needs_its_password(setup, family_group, settings):
    """revoking its own device and clearing old sessions need the password; its own
    failed sign-ins stay off the family alerts; the page learns the real idle timeout."""
    from apps.platform.authn.models import RegisteredDevice

    holder, ada, kofi, akua, console = setup
    for label in ("console-desktop", "console-tablet"):
        with pytest.raises(Exception):
            _login("admin", label)  # a new console device waits for approval
        device = RegisteredDevice.objects.get(account=holder, device_label=label)
        assert console.post(f"/api/v1/auth/devices/{device.id}/authorise/", {"password": PASSWORD}, format="json").status_code == 200
        _login("admin", label)
    tablet = RegisteredDevice.objects.get(account=holder, device_label="console-tablet")
    url = f"/api/v1/auth/devices/{tablet.id}/revoke/"
    assert console.post(url, {"reason": "old"}, format="json").status_code == 403
    assert console.post(url, {"reason": "old", "password": PASSWORD}, format="json").status_code == 200

    before = AuthSession.objects.filter(account=holder, is_active=True).count()
    assert before >= 2
    assert console.post("/api/v1/auth/sessions/end-others/", {"password": "wrong"}, format="json").status_code == 403
    r = console.post("/api/v1/auth/sessions/end-others/", {"password": PASSWORD}, format="json")
    assert r.status_code == 200 and r.json()["ended"] == before - 1
    assert AuthSession.objects.filter(account=holder, is_active=True).count() == 1

    with pytest.raises(Exception):
        login_with_password(request=_request(), username="admin", password="nope", device_fingerprint="console-laptop")
    kinds = [a for a in console.get("/api/v1/auth/console/sign-in-alerts/").json() if a["username"] == "admin"]
    assert kinds == []
    assert console.get("/api/v1/auth/session/").json()["idle_timeout_seconds"] == settings.CONSOLE_IDLE_TIMEOUT_SECONDS


@pytest.mark.django_db
def test_dev_data_seeding_refuses_without_debug(settings):
    """DEBUG is off unless asked for, and the dev seed never runs without it."""
    from django.core.management import CommandError, call_command

    settings.DEBUG = False
    with pytest.raises(CommandError):
        call_command("seed_dev_data")
