"""The family app on the web (ADR 0007): getting in, and every way in that has to fail."""

import datetime
import hashlib
import json
import secrets

import cbor2
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from django.utils import timezone
from freezegun import freeze_time
from rest_framework.test import APIClient

from apps.departments.families.models import FamilyMembership
from apps.platform.authn.models import AuthSession, RegisteredDevice
from apps.platform.authn.tests.test_session_proof import PASSWORD, Browser, _b64, _proof
from apps.platform.family_web import allowed, limits, services
from apps.platform.family_web.models import WebAccess, WebDayUse, WebLink, WebSettings
from apps.platform.identity.models import Person, UserAccount

ORIGIN = "https://family.example"
URL = "/api/v1/family-web/"
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _web(settings, monkeypatch):
    settings.SESSION_PROOF_REQUIRED = True
    settings.FAMILY_WEB_ORIGIN = ORIGIN
    monkeypatch.setattr("apps.platform.family_web.views.SignInThrottle.rate", "1000/min")


class Passkey:
    """A software passkey: makes real WebAuthn answers, so the real checks run."""

    def __init__(self, origin=ORIGIN, verified=True):
        self.key, self.id, self.count = ec.generate_private_key(ec.SECP256R1()), secrets.token_bytes(32), 0
        self.origin, self.verified = origin, verified

    def _client(self, kind, challenge):
        return json.dumps({"type": kind, "challenge": challenge, "origin": self.origin, "crossOrigin": False}).encode()

    def _auth(self, rp_id, extra=b"", flags=0x01):
        flags |= 0x04 if self.verified else 0
        return hashlib.sha256(rp_id.encode()).digest() + bytes([flags]) + self.count.to_bytes(4, "big") + extra

    def create(self, options):
        n = self.key.public_key().public_numbers()
        cose = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: n.x.to_bytes(32, "big"), -3: n.y.to_bytes(32, "big")})
        data = self._auth(options["rp"]["id"], bytes(16) + len(self.id).to_bytes(2, "big") + self.id + cose, flags=0x41)
        return {"id": _b64(self.id), "rawId": _b64(self.id), "type": "public-key", "response": {
            "clientDataJSON": _b64(self._client("webauthn.create", options["challenge"])),
            "attestationObject": _b64(cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": data}))}}

    def get(self, options):
        self.count += 1
        client, data = self._client("webauthn.get", options["challenge"]), self._auth(options["rpId"])
        sig = self.key.sign(data + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        return {"id": _b64(self.id), "rawId": _b64(self.id), "type": "public-key", "response": {
            "clientDataJSON": _b64(client), "authenticatorData": _b64(data), "signature": _b64(sig), "userHandle": None}}


class Page:
    """One browser: its cookies, its signing key and its own random number."""

    def __init__(self):
        self.client, self.key, self.fingerprint, self.session_id = APIClient(), Browser(), secrets.token_urlsafe(24), None

    def about(self, **more):
        return {"device_fingerprint": self.fingerprint, "device_label": "Safari on iPhone", "proof_key": self.key.public, **more}

    def post(self, path, body=None):
        return self.client.post(URL + path, body or {}, format="json")

    def call(self, method, path, body=None, *, key=None, csrf=True, app="family_web", **headers):
        headers["HTTP_X_SESSION_PROOF"] = _proof(key or self.key, method, path, self.session_id)
        if app:
            headers["HTTP_X_FOS_APP"] = app
        if csrf and "__Host-fos_web_csrf" in self.client.cookies:
            headers["HTTP_X_CSRF_TOKEN"] = self.client.cookies["__Host-fos_web_csrf"].value
        return getattr(self.client, method.lower())(path, body or {}, format="json", **headers)

    def sign_in(self, passkey, **more):
        o = self.post("sign-in/options/").json()
        r = self.post("sign-in/", self.about(challenge_id=o["challenge_id"], credential=passkey.get(o["options"]), **more))
        if r.status_code == 200:
            self.session_id = r.json()["session_id"]
        return r

    def confirm(self, passkey):
        o = self.call("POST", URL + "confirm/options/").json()
        return self.call("POST", URL + "confirm/", {"challenge_id": o["challenge_id"], "credential": passkey.get(o["options"])})


def _account(username, family_group=None, born=1985, **fields):
    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(born, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    for name, value in fields.items():
        setattr(account, name, value)
    account.save()
    if family_group:
        FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


@pytest.fixture
def holder(db):
    return _account("manager", is_console_holder=True)


@pytest.fixture
def ama(holder, family_group):
    WebSettings.objects.update_or_create(id=1, defaults={"is_open": True})
    account = _account("ama", family_group)
    services.set_access(holder=holder, account=account, enabled=True)
    return account


def _join(holder, account, **more):
    """The whole first sign-in. Returns the browser, its passkey and the recovery codes."""
    page, passkey = Page(), Passkey()
    r = page.post("start/", page.about(username=account.username, code=services.issue_code(holder=holder, account=account), **more))
    assert r.status_code == 201, r.content
    return _finish(holder, page, passkey, r.json())


def _finish(holder, page, passkey, asked):
    services.decide(holder=holder, link_id=WebLink.objects.latest("created_at").id, approve=True, number=asked["number"])
    assert page.post("waiting/", {"link_token": asked["link_token"]}).json() == {"status": "approved"}
    o = page.post("first-passkey/options/", {"link_token": asked["link_token"]}).json()
    r = page.post("first-passkey/", {"link_token": asked["link_token"], "challenge_id": o["challenge_id"],
                                     "credential": passkey.create(o["options"]), "label": "iPhone"})
    assert r.status_code == 200, r.content
    page.session_id = r.json()["session_id"]
    return page, passkey, r.json()["recovery_codes"]


def _give_phone(account):
    return RegisteredDevice.objects.create(account=account, device_label="Galaxy", device_fingerprint_hash=secrets.token_hex(16),
                                           platform="android", status=RegisteredDevice.Status.AUTHORISED)


SESSION = "/api/v1/auth/session/"
MEMBERS = "/api/v1/notifications/"


# ---- getting in ----


def test_first_sign_in_then_the_passkey_alone(holder, ama):
    page, passkey, codes = _join(holder, ama)
    r = page.call("GET", SESSION)
    assert r.status_code == 200 and r.json()["surface"] == "family_web" and r.json()["idle_timeout_seconds"] == 600
    assert page.call("GET", MEMBERS).status_code == 200
    assert len(set(codes)) == 10
    assert page.call("POST", "/api/v1/auth/logout/").status_code == 204
    assert page.call("GET", SESSION).status_code in (401, 403)
    assert page.sign_in(passkey).status_code == 200
    assert page.call("GET", MEMBERS).status_code == 200


def test_the_cookie_is_out_of_reach_of_scripts_and_the_token_is_never_in_the_answer(holder, ama):
    page, passkey, _ = _join(holder, ama)
    r = page.sign_in(passkey)
    c = r.cookies["__Host-fos_web"]
    assert c["httponly"] and c["secure"] and c["samesite"] == "Strict" and c["path"] == "/" and not c["domain"] and not c["max-age"]
    assert c.value not in r.content.decode()


def test_everyone_starts_switched_off(holder, family_group):
    account = _account("kofi", family_group)
    with pytest.raises(Exception, match="Switch on"):
        services.issue_code(holder=holder, account=account)
    assert WebSettings.current().is_open is False


@pytest.mark.parametrize("who", ["ama", "nobody"])
def test_a_wrong_code_and_an_unknown_person_get_the_same_answer(holder, ama, who):
    services.issue_code(holder=holder, account=ama)
    page = Page()
    r = page.post("start/", page.about(username=who, code="aaaa-bbbb"))
    assert r.status_code == 403 and services.WRONG_CODE in r.content.decode()


def test_a_code_works_once_expires_and_is_replaced_by_a_newer_one(holder, ama):
    page = Page()
    old, code = (services.issue_code(holder=holder, account=ama) for _ in range(2))
    assert page.post("start/", page.about(username="ama", code=old)).status_code == 403
    assert page.post("start/", page.about(username="ama", code=code)).status_code == 201
    assert Page().post("start/", Page().about(username="ama", code=code)).status_code == 403
    late = services.issue_code(holder=holder, account=ama)
    with freeze_time(timezone.now() + datetime.timedelta(hours=25)):
        assert page.post("start/", page.about(username="ama", code=late)).status_code == 403


def test_a_code_is_not_spent_when_the_browser_cannot_be_used(holder, ama):
    code, page = services.issue_code(holder=holder, account=ama), Page()
    assert page.post("start/", {**page.about(username="ama", code=code), "proof_key": "junk"}).status_code == 400
    assert page.post("start/", page.about(username="ama", code=code)).status_code == 201


def test_guessing_codes_is_stopped(holder, ama):
    code, page = services.issue_code(holder=holder, account=ama), Page()
    for _ in range(5):
        page.post("start/", page.about(username="ama", code="aaaa-bbbb"))
    assert page.post("start/", page.about(username="ama", code=code)).status_code == 429


def test_no_passkey_before_the_console_approves(holder, ama):
    page = Page()
    token = page.post("start/", page.about(username="ama", code=services.issue_code(holder=holder, account=ama))).json()["link_token"]
    assert page.post("waiting/", {"link_token": token}).json() == {"status": "waiting"}
    assert page.post("first-passkey/options/", {"link_token": token}).status_code == 403


def test_the_console_needs_the_right_number_and_gets_five_tries(holder, ama):
    page = Page()
    asked = page.post("start/", page.about(username="ama", code=services.issue_code(holder=holder, account=ama))).json()
    link = WebLink.objects.get()
    wrong = "000000" if asked["number"] != "000000" else "111111"
    for _ in range(5):
        with pytest.raises(Exception, match="isn't the number"):
            services.decide(holder=holder, link_id=link.id, approve=True, number=wrong)
    with pytest.raises(Exception, match="isn't waiting"):
        services.decide(holder=holder, link_id=link.id, approve=True, number=asked["number"])
    assert page.post("waiting/", {"link_token": asked["link_token"]}).json() == {"status": "refused"}


def test_a_browser_cannot_be_approved_as_if_it_were_a_phone(holder, ama):
    from apps.platform.authn.services import authorise_device

    page = Page()
    page.post("start/", page.about(username="ama", code=services.issue_code(holder=holder, account=ama)))
    desk = RegisteredDevice.objects.create(account=holder, device_label="PC", device_fingerprint_hash="x", status="authorised")
    request = type("R", (), {"auth_session": AuthSession(account=holder, device=desk), "META": {}})()
    with pytest.raises(Exception, match="six-digit"):
        authorise_device(request=request, account=holder, device_id=WebLink.objects.get().device_id, password=PASSWORD)


def test_a_new_browser_waits_even_with_the_passkey(holder, ama):
    _, passkey, _ = _join(holder, ama)
    other = Page()
    r = other.sign_in(passkey)
    assert r.status_code == 403 and r.json()["error"]["code"] == "device_pending"
    details = r.json()["error"]["details"]
    services.decide(holder=holder, link_id=WebLink.objects.latest("created_at").id, approve=True, number=details["number"])
    # Approval of another browser never gives a way to make a new passkey.
    assert other.post("first-passkey/options/", {"link_token": details["link_token"]}).status_code == 403
    assert other.sign_in(passkey).status_code == 200


def test_a_browser_unused_for_sixty_days_waits_again(holder, ama):
    page, passkey, _ = _join(holder, ama)
    with freeze_time(timezone.now() + datetime.timedelta(days=61)):
        assert page.sign_in(passkey).json()["error"]["code"] == "device_pending"


def test_three_browsers_at_most(holder, ama):
    _, passkey, _ = _join(holder, ama)
    for n in range(3):
        number = Page().sign_in(passkey).json()["error"]["details"]["number"]
        link = WebLink.objects.latest("created_at")
        if n < 2:
            services.decide(holder=holder, link_id=link.id, approve=True, number=number)
        else:
            with pytest.raises(Exception, match="already have 3"):
                services.decide(holder=holder, link_id=link.id, approve=True, number=number)


# ---- passkeys that must fail ----


@pytest.mark.parametrize("change", [{"origin": "https://fami1y.example"}, {"verified": False}])
def test_a_fake_site_or_no_face_or_pin_is_refused(holder, ama, change):
    page, passkey, _ = _join(holder, ama)
    for name, value in change.items():
        setattr(passkey, name, value)
    assert page.sign_in(passkey).status_code == 403


def test_an_answer_works_once_and_only_with_its_own_key(holder, ama):
    page, passkey, _ = _join(holder, ama)
    o = page.post("sign-in/options/").json()
    body = page.about(challenge_id=o["challenge_id"], credential=passkey.get(o["options"]))
    assert page.post("sign-in/", body).status_code == 200
    assert page.post("sign-in/", body).status_code == 403
    thief = Passkey()
    thief.id = passkey.id
    assert page.sign_in(thief).status_code == 403


@pytest.mark.parametrize("junk", [None, "", {}, {"id": "x"}, {"id": "x", "rawId": "x", "type": "public-key", "response": {}}, [1]])
def test_junk_is_refused_without_a_crash(holder, ama, junk):
    page, passkey, _ = _join(holder, ama)
    o = page.post("sign-in/options/").json()
    assert page.post("sign-in/", page.about(challenge_id=o["challenge_id"], credential=junk)).status_code == 403
    other = Page()
    asked = other.post("start/", other.about(username="ama", code=services.issue_code(holder=holder, account=ama))).json()
    services.decide(holder=holder, link_id=WebLink.objects.latest("created_at").id, approve=True, number=asked["number"])
    o = other.post("first-passkey/options/", {"link_token": asked["link_token"]}).json()
    assert other.post("first-passkey/", {"link_token": asked["link_token"], "challenge_id": o["challenge_id"],
                                         "credential": junk}).status_code == 403


# ---- a session is only good in its own place ----


def test_a_copied_cookie_is_useless_without_the_browsers_key(holder, ama):
    page, _, _ = _join(holder, ama)
    assert page.call("GET", SESSION, key=Browser()).status_code in (401, 403)


def test_changes_need_the_check_token(holder, ama):
    page, _, _ = _join(holder, ama)
    assert page.call("POST", URL + "confirm/options/", csrf=False).status_code == 403


def test_the_web_session_is_refused_as_a_phone_or_console_session(holder, ama):
    page, _, _ = _join(holder, ama)
    raw = page.client.cookies["__Host-fos_web"].value
    proof = _proof(page.key, "GET", SESSION, page.session_id)
    assert APIClient().get(SESSION, HTTP_AUTHORIZATION=f"Bearer {raw}", HTTP_X_SESSION_PROOF=proof).status_code in (401, 403)
    as_console = APIClient()
    as_console.cookies["fos_session"] = raw
    proof = _proof(page.key, "GET", SESSION, page.session_id)
    assert as_console.get(SESSION, HTTP_X_SESSION_PROOF=proof).status_code in (401, 403)


def test_a_phone_session_is_refused_on_the_web(ama):
    device, key = _give_phone(ama), Browser()
    session, raw = AuthSession.issue(account=ama, device=device, proof_key=key.public)
    page = Page()
    page.key, page.session_id = key, session.id
    page.client.cookies["__Host-fos_web"] = raw
    assert page.call("GET", SESSION).status_code in (401, 403)


def test_an_approved_browser_cannot_sign_in_with_a_password(holder, ama):
    page, _, _ = _join(holder, ama)
    r = page.client.post("/api/v1/auth/login/", {"username": "ama", "password": PASSWORD, "proof_key": page.key.public,
                                                 "device_fingerprint": f"family-web:{page.fingerprint}"}, format="json")
    assert r.status_code == 403


@pytest.mark.parametrize("path", [
    "/api/v1/vault/keyset/", "/api/v1/ops/overview/", "/api/v1/auth/password/change/", "/api/v1/auth/mfa/",
    "/api/v1/auth/familyai/link-code/", "/api/v1/auth/devices/", "/api/v1/family-web/console/", "/api/v1/apps/update/",
    "/api/v1/identity/", "/api/v1/tasks/../vault/", "/api/v1/auth/session/extra/", "/admin/",
])
def test_addresses_not_on_the_list_are_refused(path):
    assert not allowed.may_call(path)


def test_services_and_undo_work_on_the_web(holder, ama, family_group):
    page, _, _ = _join(holder, ama)
    group = {"HTTP_X_FAMILY_GROUP_ID": str(family_group.id)}
    assert page.call("GET", "/api/v1/directory/applications/", **group).status_code == 200
    made = page.call("POST", "/api/v1/tasks/", {"title": "Buy milk"}, **group).json()
    assert page.call("POST", "/api/v1/undo/", {"token": made["undo"]}, **group).status_code == 200
    assert not allowed.may_call("/api/v1/undo/other/")


def test_the_vault_is_refused_by_the_server(holder, ama):
    page, _, _ = _join(holder, ama)
    r = page.call("GET", "/api/v1/vault/keyset/")
    assert r.status_code == 403 and "on the web" in r.content.decode()


def test_every_api_area_has_been_decided():
    """A new area is closed to the web until someone adds it here or to the list."""
    from config import urls

    areas = {str(p.pattern).removeprefix("api/v1/").strip("/") for p in urls.urlpatterns if str(p.pattern).startswith("api/v1/")}
    closed = {"", "auth", "identity", "commands", "files", "apps", "vault", "ops", "health/ready"}
    assert areas - closed == allowed.AREAS


# ---- locking, ending, limits ----


def test_it_locks_after_ten_minutes_and_the_passkey_opens_it(holder, ama):
    page, passkey, _ = _join(holder, ama)
    with freeze_time(timezone.now() + datetime.timedelta(minutes=11)):
        assert page.call("GET", MEMBERS).status_code == 401
        assert page.confirm(Passkey()).status_code == 403
        assert page.confirm(passkey).status_code == 200
        assert page.call("GET", MEMBERS).status_code == 200


def test_another_persons_passkey_does_not_open_a_locked_page(holder, ama, family_group):
    page, _, _ = _join(holder, ama)
    kofi = _account("kofi", family_group)
    services.set_access(holder=holder, account=kofi, enabled=True)
    _, his, _ = _join(holder, kofi)
    assert page.confirm(his).status_code == 403


@pytest.mark.parametrize("shared,hours,lock", [(False, 12, 600), (True, 1, 300)])
def test_sessions_end_by_themselves(holder, ama, shared, hours, lock):
    page, _, _ = _join(holder, ama, shared_computer=shared)
    assert page.call("GET", SESSION).json()["idle_timeout_seconds"] == lock
    with freeze_time(timezone.now() + datetime.timedelta(hours=hours, minutes=1)):
        assert page.call("GET", SESSION).status_code in (401, 403)
    assert not AuthSession.objects.get(id=page.session_id).is_active


@pytest.mark.parametrize("how", ["person", "everyone"])
def test_switching_off_ends_sessions_at_once(holder, ama, how):
    page, passkey, _ = _join(holder, ama)
    if how == "person":
        services.set_access(holder=holder, account=ama, enabled=False)
    else:
        services.set_settings(holder=holder, is_open=False)
    assert page.call("GET", SESSION).status_code in (401, 403)
    assert page.sign_in(passkey).status_code == 403


def _use(page, minutes, start):
    """Someone using the page: a request every five minutes."""
    for m in range(0, minutes + 1, 5):
        with freeze_time(start + datetime.timedelta(minutes=m)):
            last = page.call("GET", MEMBERS)
    return last


def _morning():
    return (timezone.now() + datetime.timedelta(days=1)).replace(hour=6, minute=0, second=0, microsecond=0)


def test_a_daily_limit_for_people_with_the_android_app(holder, ama):
    _give_phone(ama)
    services.set_settings(holder=holder, daily_minutes=300)
    morning = _morning()
    with freeze_time(morning):
        page, passkey, _ = _join(holder, ama)
    assert _use(page, 295, morning).status_code == 200
    with freeze_time(morning + datetime.timedelta(minutes=295)):
        assert page.call("GET", SESSION).json()["web_time"] == {"allowed_seconds": 18000, "left_seconds": 300}
    with freeze_time(morning + datetime.timedelta(minutes=300)):
        r = page.call("GET", MEMBERS)
        assert r.status_code == 403 and r.json()["error"]["code"] == "web_time_up"
        assert page.call("GET", SESSION).json()["web_time"]["left_seconds"] == 0
    with freeze_time(morning + datetime.timedelta(minutes=301)):
        services.set_access(holder=holder, account=ama, daily_minutes=360)
        assert page.call("GET", MEMBERS).status_code == 200
        services.set_access(holder=holder, account=ama, daily_minutes=None)
    with freeze_time(morning + datetime.timedelta(days=1)):
        page.sign_in(passkey)
        assert page.call("GET", MEMBERS).status_code == 200


def test_there_is_no_limit_until_the_family_sets_one(holder, ama):
    _give_phone(ama)
    page, _, _ = _join(holder, ama)
    assert page.call("GET", SESSION).json()["web_time"] is None
    services.set_access(holder=holder, account=ama, daily_minutes=0)  # one person's own limit
    assert page.call("GET", MEMBERS).status_code == 403
    services.set_access(holder=holder, account=ama, daily_minutes=None)
    services.set_settings(holder=holder, daily_minutes=0)
    assert page.call("GET", MEMBERS).status_code == 403
    services.set_settings(holder=holder, daily_minutes=None)
    assert page.call("GET", MEMBERS).status_code == 200


def test_it_only_opens_at_a_safe_address(settings, holder):
    settings.FAMILY_WEB_ORIGIN = "http://family.example"
    with pytest.raises(Exception, match="https address"):
        services.set_settings(holder=holder, is_open=True)
    assert not WebSettings.current().is_open


def test_no_phone_app_means_no_limit(holder, ama):
    page, _, _ = _join(holder, ama)
    services.set_settings(holder=holder, daily_minutes=0)
    assert page.call("GET", MEMBERS).status_code == 200
    assert page.call("GET", SESSION).json()["web_time"] is None
    _give_phone(ama)
    assert page.call("GET", MEMBERS).status_code == 403


def test_only_use_is_counted_and_two_browsers_count_once(ama):
    morning = _morning()
    for minute in (0, 5, 5, 60, 65):  # twice at five past, then an hour away
        with freeze_time(morning + datetime.timedelta(minutes=minute)):
            limits.count_use(ama, longest_gap=600)
    assert WebDayUse.objects.get(account=ama).seconds == 600


# ---- losing access, passkeys ----


def test_a_recovery_code_needs_the_console_and_ends_the_old_passkeys(holder, ama):
    old_page, old, codes = _join(holder, ama)
    page = Page()
    asked = page.post("recover/", page.about(username="ama", code=codes[0]))
    assert asked.status_code == 201
    assert Page().post("recover/", page.about(username="ama", code=codes[0])).status_code == 403  # once only
    assert old_page.call("GET", SESSION).status_code == 200  # nothing changes until it's approved
    page, new, _ = _finish(holder, page, Passkey(), asked.json())
    assert old_page.call("GET", SESSION).status_code in (401, 403)
    assert old_page.sign_in(old).status_code == 403
    assert page.sign_in(new).status_code == 200


def test_the_last_passkey_stays_and_changes_need_a_fresh_check(holder, ama):
    page, passkey, _ = _join(holder, ama)
    mine = page.call("GET", URL + "passkeys/").json()[0]["id"]
    assert page.call("DELETE", URL + f"passkeys/?id={mine}").status_code in (400, 401, 403)
    with freeze_time(timezone.now() + datetime.timedelta(minutes=6)):
        r = page.call("POST", URL + "passkeys/options/")
        assert r.json()["error"]["code"] == "step_up_required"
        assert page.confirm(passkey).status_code == 200
        o = page.call("POST", URL + "passkeys/options/").json()
        second = Passkey()
        assert page.call("POST", URL + "passkeys/", {"challenge_id": o["challenge_id"], "label": "Laptop",
                                                     "credential": second.create(o["options"])}).status_code == 201
        assert page.sign_in(second).status_code == 200


def test_who_can_be_let_in(holder, family_group):
    with pytest.raises(Exception, match="under-18s"):
        services.set_access(holder=holder, account=_account("child", family_group, born=timezone.now().year - 10), enabled=True)
    for account in (holder, _account("outsider", realm="outside")):
        with pytest.raises(Exception, match="Only family members"):
            services.set_access(holder=holder, account=account, enabled=True)


def test_a_passkey_needs_no_two_step_set_up(settings, holder, ama):
    settings.TWO_STEP_REQUIRED_FOR_ADULTS = True
    page, _, _ = _join(holder, ama)
    UserAccount.objects.filter(id=ama.id).update(two_step_due_at=timezone.now() - datetime.timedelta(days=1))
    assert page.call("GET", MEMBERS).status_code == 200
    assert page.call("GET", SESSION).json()["two_step_blocked"] is False


# ---- the console's pages ----


def test_the_console_manages_it_and_risky_steps_need_a_fresh_check(settings, holder, ama):
    settings.SESSION_PROOF_REQUIRED = False
    desk = RegisteredDevice.objects.create(account=holder, device_label="PC", device_fingerprint_hash="x", status="authorised")
    session, raw = AuthSession.issue(account=holder, device=desk, surface="console")
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {raw}")
    row = next(p for p in c.get(URL + "console/").json()["people"] if p["username"] == "ama")
    assert row["enabled"] and row["has_phone_app"] is False
    person = f"{URL}console/people/{ama.id}/"
    assert c.post(person + "code/").json()["error"]["code"] == "step_up_required"
    AuthSession.objects.filter(id=session.id).update(step_up_at=timezone.now())
    assert c.post(person, {"daily_minutes": 90}, format="json").json() == {"enabled": True, "daily_minutes": 90}
    page = Page()
    asked = page.post("start/", page.about(username="ama", code=c.post(person + "code/").json()["code"])).json()
    waiting = c.get(URL + "console/waiting/").json()
    assert waiting[0]["name"] == "Ama" and asked["number"] not in json.dumps(waiting)
    r = c.post(f"{URL}console/waiting/{waiting[0]['id']}/", {"approve": True, "number": asked["number"]}, format="json")
    assert r.json() == {"status": "approved"}
    assert c.post(URL + "console/", {"is_open": False}, format="json").json()["is_open"] is False


def test_switching_someone_on_is_not_announced_to_the_family():
    from apps.surfaces.console_alerts import NO_ALERT_SEGMENTS

    assert "family-web" in NO_ALERT_SEGMENTS


def test_a_member_cannot_reach_the_consoles_pages(holder, ama):
    page, _, _ = _join(holder, ama)
    assert page.call("GET", URL + "console/").status_code == 403
    assert WebAccess.objects.get(account=ama).enabled
