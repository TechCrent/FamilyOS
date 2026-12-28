"""Signing in and unlocking with the phone's own lock."""

import datetime

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.departments.documents.tests.test_documents import PASSWORD, _member
from apps.platform.authn import phone_lock, totp
from apps.platform.authn.models import AuthenticationEvent, AuthSession, PhoneLock, RegisteredDevice, TotpAuthenticator
from apps.platform.authn.tests.test_familyai_link import App, Fingerprint, _family_app
from apps.platform.authn.tests.test_session_proof import Phone, _b64
from apps.platform.identity.models import Person, UserAccount
from apps.platform.notifications.models import Notification

A = "/api/v1/auth/phone-lock/"


@pytest.fixture(autouse=True)
def _proof_on(settings):
    settings.SESSION_PROOF_REQUIRED = True


class LockedPhone:
    """One person's app on one phone, with the phone-lock key made and turned on."""

    def __init__(self, app: App, fingerprint: str, surface: str = "family"):
        self.app, self.fp, self.surface = app, fingerprint, surface
        self.key = Fingerprint()
        self.lock_id = None

    def session(self):
        return AuthSession.objects.get(id=self.app.session_id)

    def enable(self, password=PASSWORD, otp=None, key=None, expect=201):
        key = key or self.key
        body = {"password": password, "public_key": key.public, **({"otp_code": otp} if otp else {})}
        r = self.app.call("POST", A + "enrol-challenge/", body)
        if r.status_code != 200:
            return r
        c = r.json()
        s = self.session()
        signed = phone_lock.message("enrol", None, c["challenge"], app=s.surface, account_id=s.account_id,
                                    device_id=s.device_id, public_key=key.public)
        r = self.app.call("POST", A + "enable/", {"challenge_id": c["challenge_id"], "public_key": key.public,
                                                  "signature": key.sign(signed), "protection": "strongbox"})
        assert r.status_code == expect, r.content
        if r.status_code == 201:
            self.lock_id = r.json()["lock_id"]
        return r

    # --- the signed-out phone

    def challenge(self, fp=None, lock_id=None):
        return APIClient().post(A + "sign-in-challenge/", {"lock_id": lock_id or self.lock_id,
                                                           "device_fingerprint": fp or self.fp}, format="json")

    def sign_in(self, challenge=None, key=None, purpose="signin", otp=None, fp=None, surface=None, sign_lock=None):
        c = challenge or self.challenge().json()
        lock = sign_lock or PhoneLock.objects.get(id=self.lock_id)
        key = key or self.key
        proof = Phone()
        body = {"challenge_id": c["challenge_id"], "device_fingerprint": fp or self.fp, "proof_key": proof.public,
                "signature": key.sign(phone_lock.message(purpose, lock, c["challenge"])),
                "surface": surface or self.surface, **({"otp_code": otp} if otp else {})}
        r = APIClient().post(A + "sign-in/", body, format="json")
        r.proof = proof
        return r


def _on(username, family_group, fp="phone-1", enable=True):
    p = LockedPhone(_family_app(username, family_group, fp), fp)
    if enable:
        p.enable()
    return p


# ---- turning it on ----------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_turning_it_on_needs_the_password_and_tells_the_person(family_group):
    p = _on("ama", family_group, enable=False)
    assert p.enable(password="wrong", expect=403).status_code == 403
    assert p.app.call("POST", A + "enrol-challenge/", {"public_key": p.key.public}).status_code == 403
    assert PhoneLock.objects.count() == 0
    # Nobody gets to the second step without a challenge from the first.
    forged = p.app.call("POST", A + "enable/", {"challenge_id": "x", "public_key": p.key.public, "signature": p.key.sign(b"x")})
    assert forged.status_code == 403 and PhoneLock.objects.count() == 0
    assert p.enable().status_code == 201
    assert Notification.objects.filter(recipient__username="ama", title="Phone lock turned on").exists()
    assert AuthenticationEvent.objects.filter(event_type="phone_lock_on").count() == 1
    state = p.app.call("GET", A).json()
    assert state["enabled"] and state["usable"]


@pytest.mark.django_db
def test_a_key_that_cannot_sign_does_not_turn_it_on(family_group):
    p = _on("ama", family_group, enable=False)
    c = p.app.call("POST", A + "enrol-challenge/", {"password": PASSWORD, "public_key": p.key.public}).json()
    r = p.app.call("POST", A + "enable/", {"challenge_id": c["challenge_id"], "public_key": p.key.public,
                                           "signature": Fingerprint().sign(b"not it")})
    assert r.status_code == 403 and PhoneLock.objects.count() == 0


@pytest.mark.django_db
def test_the_key_must_be_the_one_the_challenge_was_made_for(family_group):
    p = _on("ama", family_group, enable=False)
    c = p.app.call("POST", A + "enrol-challenge/", {"password": PASSWORD, "public_key": p.key.public}).json()
    other = Fingerprint()
    r = p.app.call("POST", A + "enable/", {"challenge_id": c["challenge_id"], "public_key": other.public,
                                           "signature": other.sign(c["message"].encode())})
    assert r.status_code == 403 and PhoneLock.objects.count() == 0


@pytest.mark.django_db
def test_an_account_told_to_change_its_password_signs_in_with_it(family_group):
    p = _on("ama", family_group)
    UserAccount.objects.filter(username="ama").update(must_change_password=True)
    assert p.challenge().status_code == 403


@pytest.mark.django_db
def test_it_is_listed_with_the_phone_and_turning_it_off_needs_no_password(family_group):
    p = _on("ama", family_group)
    listed = p.app.call("GET", "/api/v1/auth/devices/").json()
    assert listed[0]["phone_lock"]["since"]
    assert p.app.call("DELETE", A).json() == {"ended": 1}
    assert p.app.call("GET", "/api/v1/auth/devices/").json()[0]["phone_lock"] is None
    assert p.challenge().status_code == 403


@pytest.mark.django_db
def test_turning_it_on_again_replaces_the_key(family_group):
    p = _on("ama", family_group)
    old = p.key
    p.key = Fingerprint()
    p.enable()
    assert PhoneLock.objects.filter(revoked_at__isnull=True).count() == 1
    assert p.sign_in(key=old).status_code == 403
    assert p.sign_in().status_code == 200


# ---- signing in -------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_the_lock_opens_the_same_session_a_password_sign_in_would(family_group):
    p = _on("ama", family_group)
    r = p.sign_in()
    assert r.status_code == 200, r.content
    body = r.json()
    assert body["account"]["username"] == "ama" and body["auth_methods"] == ["phone_lock"]
    session = AuthSession.objects.get(id=body["session_id"])
    assert session.device_id == p.session().device_id and session.surface == "family" and session.family_group_id == family_group.id
    again = App(body["token"], session.id, r.proof, family_group)
    assert again.call("GET", "/api/v1/auth/session/").status_code == 200
    assert AuthenticationEvent.objects.filter(event_type="phone_lock_signin", success=True).count() == 1
    assert AuthenticationEvent.objects.filter(event_type="login_success", details__how="phone_lock").count() == 1


@pytest.mark.django_db
def test_a_challenge_works_once(family_group):
    p = _on("ama", family_group)
    c = p.challenge().json()
    assert p.sign_in(c).status_code == 200
    assert p.sign_in(c).status_code == 403  # replayed


@pytest.mark.django_db
def test_an_expired_challenge_is_refused(family_group):
    p = _on("ama", family_group)
    c = p.challenge().json()
    cache.delete(phone_lock._CACHE + c["challenge_id"])  # what a minute does
    assert p.sign_in(c).status_code == 403


@pytest.mark.django_db
def test_a_challenge_made_for_another_purpose_is_refused(family_group):
    p = _on("ama", family_group)
    AuthSession.objects.filter(id=p.app.session_id).update(is_locked=True)
    unlock = p.app.call("POST", A + "unlock-challenge/").json()
    assert p.sign_in(unlock, purpose="unlock").status_code == 403
    # And a sign-in challenge can't unlock.
    c = p.challenge().json()
    lock = PhoneLock.objects.get(id=p.lock_id)
    r = p.app.call("POST", A + "unlock/", {"challenge_id": c["challenge_id"],
                                           "signature": p.key.sign(phone_lock.message("unlock", lock, c["challenge"]))})
    assert r.status_code == 403
    # A signature made for another purpose doesn't match either.
    c = p.challenge().json()
    assert p.sign_in(c, purpose="unlock").status_code == 403


@pytest.mark.django_db
def test_another_phone_cannot_use_it(family_group):
    p = _on("ama", family_group)
    assert p.challenge(fp="someone-elses-phone").status_code == 403
    c = p.challenge().json()
    assert p.sign_in(c, fp="someone-elses-phone").status_code == 403
    # An unknown lock gets the very same answer, so nothing is learned about who has one.
    import uuid

    unknown = p.challenge(lock_id=str(uuid.uuid4()))
    assert unknown.status_code == 403 and unknown.json() == p.challenge(fp="x").json()


@pytest.mark.django_db
def test_one_persons_key_never_opens_another_persons_account(family_group):
    ama, kofi = _on("ama", family_group, fp="phone-1"), _on("kofi", family_group, fp="phone-2")
    # Ama's key on Kofi's challenge (the lock id and phone are Kofi's).
    c = kofi.challenge().json()
    assert kofi.sign_in(c, key=ama.key).status_code == 403
    # Ama's lock on Kofi's phone.
    assert ama.challenge(fp="phone-2").status_code == 403
    # Each opens only their own.
    assert ama.sign_in().json()["account"]["username"] == "ama"
    assert kofi.sign_in().json()["account"]["username"] == "kofi"


@pytest.mark.django_db
def test_two_people_on_one_phone_each_need_to_have_turned_it_on(family_group):
    one = _on("ama", family_group, fp="shared")
    other = LockedPhone(_family_app("kofi", family_group, "shared"), "shared")  # signed in, never turned it on
    assert other.app.call("GET", A).json()["enabled"] is False
    assert PhoneLock.objects.filter(account__username="kofi").count() == 0
    # Ama's lock id can only ever open Ama's account, whoever holds the phone.
    r = one.sign_in()
    assert r.json()["account"]["username"] == "ama"
    # Kofi has no lock to ask for a challenge with.
    other.lock_id = one.lock_id
    other.key = Fingerprint()
    assert other.sign_in().status_code == 403
    assert RegisteredDevice.objects.filter(device_fingerprint_hash__isnull=False).count() == 2


@pytest.mark.django_db
def test_a_lock_for_one_app_never_opens_the_other(family_group):
    p = _on("ama", family_group)
    c = p.challenge().json()
    assert p.sign_in(c, surface="outsider").status_code == 403
    assert PhoneLock.objects.get(id=p.lock_id).app == "family"
    # A signature that says it is for the other app doesn't verify either.
    c = p.challenge().json()
    lock = PhoneLock.objects.get(id=p.lock_id)
    wrong_app = p.key.sign(phone_lock.message("signin", lock, c["challenge"]).replace(b"family", b"outsider"))
    r = APIClient().post(A + "sign-in/", {"challenge_id": c["challenge_id"], "device_fingerprint": p.fp, "proof_key": Phone().public,
                                          "signature": wrong_app, "surface": "family"}, format="json")
    assert r.status_code == 403


@pytest.mark.django_db
def test_a_circle_lock_opens_circle_only(family_group):
    person = Person.objects.create(legal_name="Yaw B", date_of_birth=datetime.date(1990, 1, 1))
    UserAccount.objects.create_user(username="yaw.b", password=PASSWORD, person=person, realm="outside")
    key = Phone()
    r = APIClient().post("/api/v1/auth/login/", {"username": "yaw.b", "password": PASSWORD, "device_fingerprint": "circle-1",
                                                 "proof_key": key.public, "surface": "outsider"}, format="json")
    assert r.status_code == 200, r.content
    session = AuthSession.objects.get(id=r.json()["session_id"])
    p = LockedPhone(App(r.json()["token"], session.id, key, family_group), "circle-1", surface="outsider")
    p.enable()
    assert PhoneLock.objects.get(id=p.lock_id).app == "outsider"
    assert p.sign_in(surface="family").status_code == 403
    assert p.sign_in().status_code == 200


# ---- it stops ---------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_removing_the_phone_stops_it(family_group):
    p = _on("ama", family_group)
    s = p.session()
    s.device.revoke("gone")
    r = p.challenge()
    assert r.status_code == 403 and r.json()["error"]["details"]["forget"] is True


@pytest.mark.django_db
def test_revoking_the_phone_from_the_app_ends_the_lock(family_group):
    p = _on("ama", family_group)
    from apps.platform.authn.services import revoke_device

    revoke_device(account=p.session().account, device_id=p.session().device_id, reason="lost", request=None)
    assert PhoneLock.objects.get(id=p.lock_id).revoked_at is not None
    assert p.challenge().status_code == 403


@pytest.mark.django_db
def test_changing_the_password_stops_it(family_group):
    p = _on("ama", family_group)
    r = p.app.call("POST", "/api/v1/auth/password/change/", {"current_password": PASSWORD, "new_password": "Another-Strong-Pass-77!"})
    assert r.status_code in (200, 204), r.content
    assert PhoneLock.objects.get(id=p.lock_id).revoked_reason == "password changed"
    assert p.challenge().status_code == 403
    # The new password works as ever, and turning it on again works.
    assert APIClient().post("/api/v1/auth/login/", {"username": "ama", "password": "Another-Strong-Pass-77!", "device_fingerprint": "phone-1",
                                                    "proof_key": Phone().public}, format="json").status_code == 200


@pytest.mark.django_db
def test_a_changed_password_stops_it_even_when_nothing_told_the_lock(family_group):
    p = _on("ama", family_group)
    account = p.session().account
    account.set_password("Reset-By-Some-Other-Way-9!")
    account.save()
    assert p.challenge().status_code == 403
    assert PhoneLock.objects.get(id=p.lock_id).revoked_reason == "password changed" or p.sign_in().status_code == 403


@pytest.mark.django_db
def test_a_stale_challenge_does_not_survive_a_password_change(family_group):
    p = _on("ama", family_group)
    c = p.challenge().json()
    account = p.session().account
    account.set_password("Reset-By-Some-Other-Way-9!")
    account.save()
    assert p.sign_in(c).status_code == 403


@pytest.mark.django_db
def test_a_suspended_account_cannot_use_it(family_group):
    p = _on("ama", family_group)
    c = p.challenge().json()
    UserAccount.objects.filter(username="ama").update(is_active=False)
    assert p.challenge().status_code == 403
    assert p.sign_in(c).status_code == 403


@pytest.mark.django_db
def test_ending_a_session_from_elsewhere_stops_it(family_group):
    p = _on("ama", family_group)
    s = p.session()
    from apps.platform.authn.services import revoke_session

    revoke_session(account=s.account, session_id=s.id)
    assert PhoneLock.objects.get(id=p.lock_id).revoked_at is not None
    assert p.challenge().status_code == 403


@pytest.mark.django_db
def test_signing_out_on_the_phone_itself_keeps_it(family_group):
    p = _on("ama", family_group)
    assert p.app.call("POST", "/api/v1/auth/logout/").status_code == 204
    assert p.sign_in().status_code == 200


@pytest.mark.django_db
def test_it_needs_the_password_again_after_the_longest_time_without_it(family_group, settings):
    p = _on("ama", family_group)
    PhoneLock.objects.update(password_proved_at=timezone.now() - datetime.timedelta(days=phone_lock.max_days() + 1))
    assert p.challenge().status_code == 403
    assert p.app.call("GET", A).json()["usable"] is False
    # Giving the password on that phone starts the time again.
    r = APIClient().post("/api/v1/auth/login/", {"username": "ama", "password": PASSWORD, "device_fingerprint": "phone-1",
                                                 "proof_key": Phone().public}, format="json")
    assert r.status_code == 200
    assert p.sign_in().status_code == 200


# ---- two-step ---------------------------------------------------------------------------------------------------


def _two_step(p):
    c = p.app.call("POST", "/api/v1/auth/mfa/totp/setup/", {"password": PASSWORD}).json()
    secret = c["secret"]
    p.app.call("POST", "/api/v1/auth/mfa/totp/confirm/", {"code": totp.code_at_step(secret, totp.current_step())})
    return secret


def _next(secret, account):
    """A good code each time: the test clock doesn't move, so the replay guard is wound back first."""
    TotpAuthenticator.objects.filter(account=account).update(last_used_step=0)
    return totp.code_at_step(secret, totp.current_step())


@pytest.mark.django_db
def test_two_step_is_never_weaker_with_the_lock(family_group):
    p = _on("ama", family_group, enable=False)
    secret = _two_step(p)
    account = p.session().account
    # Turning it on asks for the code as well as the password.
    assert p.enable(expect=401).status_code == 401
    assert p.enable(otp="000000", expect=403).status_code == 403
    p.enable(otp=_next(secret, account))
    assert p.challenge().json()["needs_code"] is True
    # Signing in asks for the code, as with the password.
    assert p.sign_in().status_code == 401
    assert p.sign_in(otp="000000").status_code == 403
    ok = p.sign_in(otp=_next(secret, account))
    assert ok.status_code == 200 and ok.json()["auth_methods"] == ["phone_lock", "totp"]
    assert ok.json()["auth_strength"] == "multi_factor"
    # Unlocking a quiet session asks for nothing more, as with the password.
    AuthSession.objects.filter(id=p.app.session_id).update(is_locked=True)
    c = p.app.call("POST", A + "unlock-challenge/").json()
    lock = PhoneLock.objects.get(id=p.lock_id)
    r = p.app.call("POST", A + "unlock/", {"challenge_id": c["challenge_id"], "signature": p.key.sign(phone_lock.message("unlock", lock, c["challenge"]))})
    assert r.status_code == 200


@pytest.mark.django_db
def test_without_two_step_the_lock_alone_is_one_step_like_the_password(family_group):
    p = _on("ama", family_group)
    assert p.sign_in().json()["auth_strength"] == "single_factor"


# ---- the rate limit ---------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_wrong_tries_pause_the_lock_but_never_the_password(family_group):
    p = _on("ama", family_group)
    for _ in range(phone_lock.MAX_FAILURES):
        assert p.sign_in(key=Fingerprint()).status_code == 403
    assert p.challenge().status_code == 429
    assert p.sign_in({"challenge_id": "x", "challenge": "y"}).status_code in (403, 429)
    r = APIClient().post("/api/v1/auth/login/", {"username": "ama", "password": PASSWORD, "device_fingerprint": "phone-1",
                                                 "proof_key": Phone().public}, format="json")
    assert r.status_code == 200
    # Wrong tries on the lock don't count against the password.
    assert not AuthenticationEvent.objects.filter(event_type="login_failed").exists()


# ---- unlocking --------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_the_lock_unlocks_a_quiet_session_but_is_not_the_password(family_group):
    p = _on("ama", family_group)
    AuthSession.objects.filter(id=p.app.session_id).update(is_locked=True, locked_at=timezone.now())
    assert p.app.call("GET", "/api/v1/auth/devices/").status_code == 401
    lock = PhoneLock.objects.get(id=p.lock_id)
    c = p.app.call("POST", A + "unlock-challenge/").json()
    bad = p.app.call("POST", A + "unlock/", {"challenge_id": c["challenge_id"], "signature": Fingerprint().sign(phone_lock.message("unlock", lock, c["challenge"]))})
    assert bad.status_code == 403
    c = p.app.call("POST", A + "unlock-challenge/").json()
    sig = p.key.sign(phone_lock.message("unlock", lock, c["challenge"]))
    assert p.app.call("POST", A + "unlock/", {"challenge_id": c["challenge_id"], "signature": sig}).status_code == 200
    assert p.app.call("POST", A + "unlock/", {"challenge_id": c["challenge_id"], "signature": sig}).status_code == 403  # replay
    assert p.app.call("GET", "/api/v1/auth/devices/").status_code == 200
    # It's not a fresh password check: the very sensitive acts still want the password.
    assert AuthSession.objects.get(id=p.app.session_id).step_up_at is None
    assert not AuthSession.objects.get(id=p.app.session_id).has_recent_step_up(600)


@pytest.mark.django_db
def test_another_session_cannot_unlock_with_this_ones_challenge(family_group):
    p = _on("ama", family_group)
    key = Phone()
    r = APIClient().post("/api/v1/auth/login/", {"username": "ama", "password": PASSWORD, "device_fingerprint": "phone-1",
                                                 "proof_key": key.public}, format="json")
    assert r.status_code == 200, r.content
    other = App(r.json()["token"], r.json()["session_id"], key, family_group)
    AuthSession.objects.filter(id=p.app.session_id).update(is_locked=True)
    c = p.app.call("POST", A + "unlock-challenge/").json()
    lock = PhoneLock.objects.get(id=p.lock_id)
    sig = p.key.sign(phone_lock.message("unlock", lock, c["challenge"]))
    assert other.call("POST", A + "unlock/", {"challenge_id": c["challenge_id"], "signature": sig}).status_code == 403


@pytest.mark.django_db
def test_familyai_and_the_console_cannot_turn_it_on(family_group):
    from apps.platform.authn.tests.test_familyai_link import _link

    family = _family_app("ama", family_group)
    _, ai = _link(family)
    assert ai.call("POST", A + "enrol-challenge/", {"password": PASSWORD, "public_key": Fingerprint().public}).status_code in (401, 403)
