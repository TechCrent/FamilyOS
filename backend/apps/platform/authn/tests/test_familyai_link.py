"""FamilyAI stage 3 (ADR 0005): the FamilyAI app works only while the family app on the same phone is signed in,
reaches only the assistant, and unlocks with a fingerprint-protected key."""

import base64
import datetime
import uuid

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.urls import URLPattern, URLResolver, get_resolver
from django.utils import timezone
from rest_framework.test import APIClient

from apps.departments.documents.tests.test_documents import PASSWORD, _member
from apps.platform.authn import familyai
from apps.platform.authn.models import AuthSession, FamilyAILinkCode
from apps.platform.authn.tests.test_session_proof import Phone, _b64, _proof


@pytest.fixture(autouse=True)
def _proof_on(settings):
    settings.SESSION_PROOF_REQUIRED = True


class Fingerprint:
    """The phone's fingerprint key in Android Keystore: P-256, signing as DER."""

    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        der = self.key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        self.public = f"p256:{_b64(der)}"

    def sign(self, data: bytes) -> str:
        return _b64(self.key.sign(data, ec.ECDSA(hashes.SHA256())))


class App:
    """One app on the phone: its token and its request-signing key."""

    def __init__(self, token, session_id, key, family_group):
        self.token, self.session_id, self.key, self.family_group = token, session_id, key, family_group

    def call(self, method, path, body=None):
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {self.token}",
                      HTTP_X_SESSION_PROOF=_proof(self.key, method, path, self.session_id),
                      HTTP_X_FAMILY_GROUP_ID=str(self.family_group.id))
        return getattr(c, method.lower())(path, body or {}, format="json")


def _family_app(username, family_group, fingerprint="phone-1"):
    _member(username, family_group)
    key = Phone()
    r = APIClient().post("/api/v1/auth/login/", {"username": username, "password": PASSWORD,
                                                  "device_fingerprint": fingerprint, "proof_key": key.public},
                         format="json")
    assert r.status_code == 200, r.content
    session = AuthSession.objects.get(token_hash__isnull=False, account__username=username, is_active=True)
    return App(r.json()["token"], session.id, key, family_group)


def _link(family, fingerprint="phone-1", code=None):
    if code is None:
        r = family.call("POST", "/api/v1/auth/familyai/link-code/")
        assert r.status_code == 201, r.content
        code = r.json()["code"]
    key, finger = Phone(), Fingerprint()
    r = APIClient().post("/api/v1/auth/familyai/link/", {"code": code, "device_fingerprint": fingerprint,
                                                           "proof_key": key.public, "unlock_key": finger.public},
                         format="json")
    if r.status_code != 201:
        return r, None
    app = App(r.json()["token"], r.json()["session_id"], key, family.family_group)
    app.finger = finger
    return r, app


@pytest.mark.django_db
def test_linking_gives_a_session_that_reaches_the_assistant(family_group):
    family = _family_app("ama", family_group)
    r, ai = _link(family)
    assert r.status_code == 201
    s = AuthSession.objects.get(id=ai.session_id)
    assert s.surface == "familyai" and s.parent_id == family.session_id and s.device_id is not None
    assert ai.call("GET", "/api/v1/assistant/status/").status_code == 200
    assert ai.call("GET", "/api/v1/auth/session/").status_code == 200


@pytest.mark.django_db
def test_a_link_code_works_once_only_from_the_same_phone_and_not_after_a_minute(family_group):
    family = _family_app("ama", family_group)
    code = family.call("POST", "/api/v1/auth/familyai/link-code/").json()["code"]
    r, _ = _link(family, fingerprint="another-phone", code=code)
    assert r.status_code == 403  # a different phone, and the code is now spent
    r, _ = _link(family, code=code)
    assert r.status_code == 403
    code = family.call("POST", "/api/v1/auth/familyai/link-code/").json()["code"]
    FamilyAILinkCode.objects.update(expires_at=timezone.now() - datetime.timedelta(seconds=1))
    r, _ = _link(family, code=code)
    assert r.status_code == 403
    r, _ = _link(family, code="made-up")
    assert r.status_code == 403
    assert not AuthSession.objects.filter(surface="familyai").exists()


@pytest.mark.django_db
def test_a_code_can_be_had_while_the_family_app_is_auto_locked(family_group):
    family = _family_app("ama", family_group)
    AuthSession.objects.filter(id=family.session_id).update(is_locked=True, locked_at=timezone.now())
    r, ai = _link(family)
    assert r.status_code == 201
    assert ai.call("GET", "/api/v1/assistant/status/").status_code == 200  # FamilyAI has its own lock (C8)


@pytest.mark.django_db
def test_only_a_family_session_can_get_a_code(family_group):
    family = _family_app("ama", family_group)
    _, ai = _link(family)
    assert ai.call("POST", "/api/v1/auth/familyai/link-code/").status_code == 403
    assert APIClient().post("/api/v1/auth/familyai/link-code/").status_code in (401, 403)


@pytest.mark.django_db
@pytest.mark.parametrize("how", ["logout", "revoke_session", "revoke_device", "disable_account", "bulk_end"])
def test_familyai_stops_whenever_the_family_session_ends(family_group, how):
    from apps.platform.authn.models import RegisteredDevice

    family = _family_app("ama", family_group)
    _, ai = _link(family)
    assert ai.call("GET", "/api/v1/assistant/status/").status_code == 200
    if how == "logout":
        assert family.call("POST", "/api/v1/auth/logout/").status_code in (200, 204)
    elif how == "revoke_session":
        AuthSession.objects.get(id=family.session_id).revoke()
    elif how == "revoke_device":
        RegisteredDevice.objects.get(sessions__id=family.session_id).revoke("lost")
    elif how == "disable_account":
        from apps.platform.identity.models import UserAccount

        UserAccount.objects.filter(username="ama").update(is_active=False)
    else:  # something that ends sessions without calling revoke()
        AuthSession.objects.filter(id=family.session_id).update(is_active=False)
    assert ai.call("GET", "/api/v1/assistant/status/").status_code in (401, 403)
    assert not AuthSession.objects.get(id=ai.session_id).is_active or how == "revoke_device"


@pytest.mark.django_db
def test_a_new_link_replaces_the_old_one_and_unlink_ends_it(family_group):
    family = _family_app("ama", family_group)
    _, first = _link(family)
    _, second = _link(family)
    assert first.call("GET", "/api/v1/assistant/status/").status_code in (401, 403)
    listed = family.call("GET", "/api/v1/auth/familyai/linked/").json()
    assert [x["id"] for x in listed] == [str(second.session_id)]
    assert family.call("DELETE", "/api/v1/auth/familyai/linked/").json() == {"ended": 1}
    assert second.call("GET", "/api/v1/assistant/status/").status_code in (401, 403)


def _all_api_paths():
    out = []

    def walk(patterns, prefix):
        for p in patterns:
            if isinstance(p, URLResolver):
                walk(p.url_patterns, prefix + str(p.pattern))
            elif isinstance(p, URLPattern):
                out.append((prefix + str(p.pattern), p))

    walk(get_resolver().url_patterns, "")
    return [(route, p) for route, p in out if route.startswith("api/v1/")]


def _fill(route: str) -> str:
    import re

    route = re.sub(r"\(\?P<\w+>[^)]*\)", str(uuid.uuid4()), route)  # regex routes
    route = re.sub(r"<uuid:\w+>", str(uuid.uuid4()), route)
    route = re.sub(r"<int:\w+>", "1", route)
    route = re.sub(r"<(?:str|slug|path):\w+>|<\w+>", "x", route)
    return "/" + route.replace("^", "").replace("$", "")


def _public(pattern) -> bool:
    view = getattr(pattern.callback, "view_class", None) or getattr(pattern.callback, "cls", None)
    return view is not None and getattr(view, "authentication_classes", None) == []


@pytest.mark.django_db
def test_familyai_can_reach_nothing_but_the_assistant(family_group):
    """Every family endpoint refuses a FamilyAI session (C9); family data reaches it only through the assistant."""
    family = _family_app("ama", family_group)
    _, ai = _link(family)
    reached = []
    for route, pattern in _all_api_paths():
        path = _fill(route)
        if familyai.may_call(path) or _public(pattern):
            continue
        for method in ("GET", "POST"):
            status = ai.call(method, path).status_code
            if status not in (401, 403):
                reached.append((method, path, status))
    assert reached == []
    # And the console's assistant endpoints are refused too.
    assert ai.call("GET", "/api/v1/assistant/console/settings/").status_code in (401, 403, 404)
    assert familyai.may_call("/api/v1/assistant/ask/") and not familyai.may_call("/api/v1/assistant/console/x/")


@pytest.mark.django_db
def test_unlock_with_the_fingerprint_key(family_group):
    family = _family_app("ama", family_group)
    _, ai = _link(family)
    AuthSession.objects.filter(id=ai.session_id).update(is_locked=True, locked_at=timezone.now())
    assert ai.call("GET", "/api/v1/assistant/status/").status_code == 401  # locked
    value = ai.call("POST", "/api/v1/auth/familyai/challenge/").json()["challenge"]
    # The wrong key, then a replay, are refused.
    stranger = Fingerprint()
    bad = stranger.sign(familyai.challenge_message(ai.session_id, value))
    assert ai.call("POST", "/api/v1/auth/familyai/unlock/", {"signature": bad}).status_code == 403
    value = ai.call("POST", "/api/v1/auth/familyai/challenge/").json()["challenge"]
    good = ai.finger.sign(familyai.challenge_message(ai.session_id, value))
    assert ai.call("POST", "/api/v1/auth/familyai/unlock/", {"signature": good}).status_code == 200
    assert ai.call("POST", "/api/v1/auth/familyai/unlock/", {"signature": good}).status_code == 403  # used
    assert ai.call("GET", "/api/v1/assistant/status/").status_code == 200


@pytest.mark.django_db
def test_an_expired_challenge_is_refused(family_group):
    from django.core.cache import cache

    family = _family_app("ama", family_group)
    _, ai = _link(family)
    value = ai.call("POST", "/api/v1/auth/familyai/challenge/").json()["challenge"]
    cache.delete(f"familyai-challenge:{ai.session_id}")  # what the 60-second expiry does
    good = ai.finger.sign(familyai.challenge_message(ai.session_id, value))
    assert ai.call("POST", "/api/v1/auth/familyai/unlock/", {"signature": good}).status_code == 403


@pytest.mark.django_db
def test_a_sensitive_card_confirms_with_the_fingerprint_in_familyai_only(family_group, monkeypatch, settings):
    from apps.platform.assistant import actions, pending
    from apps.platform.assistant import services as ai_services
    from apps.platform.assistant.models import PendingAction
    from apps.platform.assistant.tests.test_actions import _Sensitive
    from apps.platform.assistant.tools import Ctx

    settings.ASSISTANT_PROVIDER = "test"
    family = _family_app("ama", family_group)
    _, ai = _link(family)
    account = AuthSession.objects.get(id=family.session_id).account
    s = ai_services.family_setting(family_group)
    s.enabled = True
    s.save()
    ai_services.set_personal(account=account, family_group=family_group, enabled=True)
    pending.set_actions(account=account, family_group=family_group, enabled=True)
    actions.get("create_task")
    monkeypatch.setitem(actions.REGISTRY, "test_sensitive", _Sensitive())

    def card():
        deps = Ctx(account=account, family_group=family_group)
        pending.prepare(deps, "test_sensitive", {"x": 1})
        return PendingAction.objects.get(id=deps.cards[0])

    pa = card()
    # A signature made to unlock the app can't confirm a card.
    value = ai.call("POST", "/api/v1/auth/familyai/challenge/").json()["challenge"]
    unlock_sig = ai.finger.sign(familyai.challenge_message(ai.session_id, value))
    r = ai.call("POST", f"/api/v1/assistant/actions/{pa.id}/confirm/", {"fingerprint": pa.fingerprint, "signature": unlock_sig})
    assert r.status_code == 403
    pa.refresh_from_db()
    assert pa.status == "waiting"
    value = ai.call("POST", "/api/v1/auth/familyai/challenge/").json()["challenge"]
    sig = ai.finger.sign(familyai.challenge_message(ai.session_id, value,
                                                      familyai.confirm_purpose(pa.id, pa.fingerprint)))
    # A signature in the family app means nothing: it still needs the password.
    r = family.call("POST", f"/api/v1/assistant/actions/{pa.id}/confirm/", {"fingerprint": pa.fingerprint, "signature": sig})
    assert r.status_code == 403
    r = ai.call("POST", f"/api/v1/assistant/actions/{pa.id}/confirm/", {"fingerprint": pa.fingerprint, "signature": sig})
    assert r.status_code == 200 and r.json()["status"] == "done"
    pa2 = card()
    r = ai.call("POST", f"/api/v1/assistant/actions/{pa2.id}/confirm/", {"fingerprint": pa2.fingerprint, "signature": sig})
    assert r.status_code == 403  # the challenge was used up
    pa2.refresh_from_db()
    assert pa2.status == "waiting"


def test_android_and_raw_signatures_both_verify():
    f = Fingerprint()
    data = b"hello"
    der = base64.urlsafe_b64decode(f.sign(data) + "==")
    assert familyai._verify(f.public, der, data)
    assert not familyai._verify(f.public, der, b"other")


@pytest.mark.django_db
def test_it_keeps_working_while_the_family_app_is_seen_and_stops_when_it_is_gone(family_group):
    """No time limit while the family app stays on the phone, signed in. If it's deleted nobody signs out, so the
    FamilyAI app must keep showing a fresh code from it; without one it's refused until the family app is back."""
    family = _family_app("ama", family_group)
    _, ai = _link(family)
    # A day later, with regular checks, it still works.
    for _ in range(3):
        AuthSession.objects.filter(id=ai.session_id).update(
            link_checked_at=timezone.now() - datetime.timedelta(minutes=familyai.CHECK_MINUTES + 1))
        assert ai.call("GET", "/api/v1/assistant/status/").status_code == 403
        code = family.call("POST", "/api/v1/auth/familyai/link-code/").json()["code"]
        assert ai.call("POST", "/api/v1/auth/familyai/check/", {"code": code}).status_code == 200
        assert ai.call("GET", "/api/v1/assistant/status/").status_code == 200
    # The family app is deleted: no fresh code can be had, so FamilyAI stays refused (but isn't ended: if the
    # family app comes back signed in to the same session, a check brings it back).
    AuthSession.objects.filter(id=ai.session_id).update(
        link_checked_at=timezone.now() - datetime.timedelta(hours=2))
    r = ai.call("GET", "/api/v1/assistant/status/")
    assert r.status_code == 403 and r.json()["error"]["code"] == "familyai_check_needed"
    assert ai.call("POST", "/api/v1/auth/familyai/check/", {"code": "made-up"}).status_code == 403
    assert AuthSession.objects.get(id=ai.session_id).is_active


@pytest.mark.django_db
def test_a_code_from_another_family_session_does_not_count(family_group):
    family = _family_app("ama", family_group)
    _, ai = _link(family)
    other = _family_app("kofi", family_group, fingerprint="phone-2")
    code = other.call("POST", "/api/v1/auth/familyai/link-code/").json()["code"]
    AuthSession.objects.filter(id=ai.session_id).update(
        link_checked_at=timezone.now() - datetime.timedelta(hours=1))
    assert ai.call("POST", "/api/v1/auth/familyai/check/", {"code": code}).status_code == 403
    assert ai.call("GET", "/api/v1/assistant/status/").status_code == 403


def _code_with_secret(secret):
    return APIClient().post("/api/v1/auth/familyai/link-code/", {}, format="json",
                            HTTP_X_FAMILYAI_LINK_SECRET=secret)


@pytest.mark.django_db
def test_the_link_service_secret_only_gets_codes_and_only_while_signed_in(family_group):
    """The family app's link service keeps a secret that can ask for codes, even when the app isn't running."""
    family = _family_app("ama", family_group)
    secret = family.call("POST", "/api/v1/auth/familyai/link-secret/").json()["secret"]
    r = _code_with_secret(secret)
    assert r.status_code == 201
    r2, ai = _link(family, code=r.json()["code"])
    assert r2.status_code == 201
    # It can't be used as a sign-in for anything else.
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {secret}")
    assert c.get("/api/v1/assistant/status/").status_code in (401, 403)
    # A new secret replaces the old one.
    newer = family.call("POST", "/api/v1/auth/familyai/link-secret/").json()["secret"]
    assert _code_with_secret(secret).status_code == 403
    assert _code_with_secret(newer).status_code == 201
    # Signed out: the secret stops, and so does FamilyAI.
    family.call("POST", "/api/v1/auth/logout/")
    assert _code_with_secret(newer).status_code == 403
    assert _code_with_secret("made-up").status_code == 403
    assert ai.call("GET", "/api/v1/assistant/status/").status_code in (401, 403)


@pytest.mark.django_db
def test_a_link_secret_works_while_the_family_app_is_auto_locked(family_group):
    family = _family_app("ama", family_group)
    secret = family.call("POST", "/api/v1/auth/familyai/link-secret/").json()["secret"]
    AuthSession.objects.filter(id=family.session_id).update(is_locked=True, locked_at=timezone.now())
    assert _code_with_secret(secret).status_code == 201
    assert family.call("POST", "/api/v1/auth/familyai/link-secret/").status_code == 201


@pytest.mark.django_db
def test_a_phone_without_a_screen_lock_links_and_uses_the_password(family_group):
    """Not every phone has a fingerprint, or any screen lock: FamilyAI still links, without the phone-lock key,
    and unlocking or a Sensitive card then needs the password."""
    family = _family_app("ama", family_group)
    code = family.call("POST", "/api/v1/auth/familyai/link-code/").json()["code"]
    key = Phone()
    r = APIClient().post("/api/v1/auth/familyai/link/", {"code": code, "device_fingerprint": "phone-1",
                                                           "proof_key": key.public, "unlock_key": ""}, format="json")
    assert r.status_code == 201, r.content
    ai = App(r.json()["token"], r.json()["session_id"], key, family_group)
    assert ai.call("GET", "/api/v1/auth/session/").status_code == 200
    r = ai.call("POST", "/api/v1/auth/familyai/challenge/")
    assert r.status_code == 403 and "password" in r.json()["error"]["message"]
    # The presence check still works without it.
    code = family.call("POST", "/api/v1/auth/familyai/link-code/").json()["code"]
    assert ai.call("POST", "/api/v1/auth/familyai/check/", {"code": code}).status_code == 200


@pytest.mark.django_db
def test_familyai_never_locks_for_lack_of_use(family_group):
    """ADR 0005 C38: no idle lock in FamilyAI, however long it goes unused."""
    family = _family_app("ama", family_group)
    _r, ai = _link(family)
    long_ago = timezone.now() - datetime.timedelta(days=30)
    AuthSession.objects.filter(id=ai.session_id).update(last_activity_at=long_ago)
    assert ai.call("GET", "/api/v1/assistant/status/").status_code == 200
    assert AuthSession.objects.get(id=ai.session_id).is_locked is False
