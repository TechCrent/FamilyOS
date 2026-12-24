"""Safer sign-in: the console's session lives
in a cookie its page can't read, changes need the CSRF header, and every session is tied to a key on
its device, so a copied token or cookie is useless on its own."""

import base64
import datetime
import secrets
import time

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from rest_framework.test import APIClient

from apps.platform.authn import proof
from apps.platform.authn.models import AuthSession
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

PASSWORD = "CorrectHorseBattery1!"


@pytest.fixture(autouse=True)
def _proof_on(settings):
    settings.SESSION_PROOF_REQUIRED = True
    settings.CONSOLE_SESSION_COOKIE = True


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


class Phone:
    """A phone: an Ed25519 key that never leaves it."""

    def __init__(self):
        self.key = ed25519.Ed25519PrivateKey.generate()
        raw = self.key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        self.public = f"ed25519:{_b64(raw)}"

    def sign(self, data: bytes) -> bytes:
        return self.key.sign(data)


class Browser:
    """The console: a P-256 key, signing like WebCrypto (raw r||s)."""

    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        der = self.key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        self.public = f"p256:{_b64(der)}"

    def sign(self, data: bytes) -> bytes:
        r, s = decode_dss_signature(self.key.sign(data, ec.ECDSA(hashes.SHA256())))
        return r.to_bytes(32, "big") + s.to_bytes(32, "big")


def _proof(device, method, path, session_id, ts=None, nonce=None):
    ts = str(int(time.time()) if ts is None else ts)
    nonce = nonce or secrets.token_urlsafe(18)
    sig = device.sign(proof.message(method, path, ts, nonce, session_id))
    return f"{ts}.{nonce}.{_b64(sig)}"


def _member(username):
    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1985, 1, 1))
    return UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)


def _login(client, username, device, surface=None):
    body = {"username": username, "password": PASSWORD, "device_fingerprint": f"{username}-device", "proof_key": device.public}
    if surface:
        body["surface"] = surface
    r = client.post("/api/v1/auth/login/", body, format="json")
    assert r.status_code == 200, r.content
    return r.json()


@pytest.mark.django_db
def test_a_phone_session_works_only_with_its_devices_signature():
    _member("ama")
    phone, thief = Phone(), Phone()
    c = APIClient()
    data = _login(c, "ama", phone)
    sid, path = data["session_id"], "/api/v1/auth/session/"
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {data['token']}")
    assert c.get(path).status_code in (401, 403)  # the token alone
    good = _proof(phone, "GET", path, sid)
    assert c.get(path, HTTP_X_SESSION_PROOF=good).status_code == 200
    assert c.get(path, HTTP_X_SESSION_PROOF=good).status_code in (401, 403)  # the same signature again
    assert c.get(path, HTTP_X_SESSION_PROOF=_proof(thief, "GET", path, sid)).status_code in (401, 403)
    assert c.get(path, HTTP_X_SESSION_PROOF=_proof(phone, "GET", path, sid, ts=int(time.time()) - 600)).status_code in (401, 403)
    # Signed for another path or method: refused.
    assert c.get(path, HTTP_X_SESSION_PROOF=_proof(phone, "GET", "/api/v1/auth/devices/", sid)).status_code in (401, 403)
    assert c.get(path, HTTP_X_SESSION_PROOF=_proof(phone, "POST", path, sid)).status_code in (401, 403)


@pytest.mark.django_db
def test_signing_in_without_a_device_key_is_refused_and_old_sessions_end():
    account = _member("ama")
    c = APIClient()
    r = c.post("/api/v1/auth/login/", {"username": "ama", "password": PASSWORD, "device_fingerprint": "ama-device"}, format="json")
    assert r.status_code == 400 and "Update the app" in r.json()["error"]["message"]
    r = c.post("/api/v1/auth/login/", {"username": "ama", "password": PASSWORD, "device_fingerprint": "ama-device",
                                       "proof_key": "ed25519:not-a-key"}, format="json")
    assert r.status_code == 400
    # A session from before device keys is ended the first time it's used.
    data = _login(c, "ama", Phone())
    old = AuthSession.objects.get(id=data["session_id"])
    old.proof_key = ""
    old.save()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {data['token']}")
    assert c.get("/api/v1/auth/session/").status_code in (401, 403)
    old.refresh_from_db()
    assert old.is_active is False and account.auth_sessions.filter(is_active=True).count() == 0


@pytest.fixture
def console():
    holder_person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1975, 1, 1))
    steward = _member("steward")
    holder = UserAccount.objects.create_user(username="console", password=PASSWORD, person=holder_person, is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=holder, steward=steward.person)
    return holder


@pytest.mark.django_db
def test_the_console_signs_in_with_a_cookie_its_page_cant_read(console):
    browser = Browser()
    c = APIClient()
    data = _login(c, "console", browser, surface="console")
    assert data["token"] is None
    cookie = c.cookies["fos_session"]
    assert cookie["httponly"] and cookie["samesite"] == "Strict" and cookie["path"] == "/api/"
    csrf = c.cookies["fos_csrf"].value
    sid = data["session_id"]
    path = "/api/v1/auth/session/"
    assert c.get(path, HTTP_X_SESSION_PROOF=_proof(browser, "GET", path, sid)).status_code == 200
    assert c.get(path).status_code in (401, 403)  # the cookie alone
    ticket = "/api/v1/auth/file-ticket/"
    body = {"path": "/api/v1/auth/session/"}
    # A change without the CSRF header is refused, even when signed.
    assert c.post(ticket, body, format="json", HTTP_X_SESSION_PROOF=_proof(browser, "POST", ticket, sid)).status_code == 403
    r = c.post(ticket, body, format="json", HTTP_X_SESSION_PROOF=_proof(browser, "POST", ticket, sid), HTTP_X_CSRF_TOKEN=csrf)
    assert r.status_code == 200, r.content
    # Signing out clears both cookies.
    out = "/api/v1/auth/logout/"
    r = c.post(out, HTTP_X_SESSION_PROOF=_proof(browser, "POST", out, sid), HTTP_X_CSRF_TOKEN=csrf)
    assert r.status_code == 204
    assert c.cookies["fos_session"].value == "" and c.cookies["fos_csrf"].value == ""
    assert AuthSession.objects.get(id=sid).is_active is False


@pytest.mark.django_db
def test_a_file_ticket_opens_one_path_for_a_minute():
    _member("ama")
    phone = Phone()
    c = APIClient()
    data = _login(c, "ama", phone)
    sid = data["session_id"]
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {data['token']}")
    url = "/api/v1/auth/file-ticket/"
    r = c.post(url, {"path": "/api/v1/auth/session/"}, format="json", HTTP_X_SESSION_PROOF=_proof(phone, "POST", url, sid))
    assert r.status_code == 200, r.content
    ticket = r.json()["ticket"]
    bare = APIClient()  # no token at all, as an image loader would be
    assert bare.get(f"/api/v1/auth/session/?ticket={ticket}").status_code == 200
    assert bare.get(f"/api/v1/auth/session/?ticket={ticket}").status_code == 200  # a photo may load twice
    assert bare.get(f"/api/v1/auth/devices/?ticket={ticket}").status_code in (401, 403)  # another path
    assert bare.post(f"/api/v1/auth/logout/?ticket={ticket}").status_code in (401, 403)  # never for changes
    r = c.post(url, {"path": "https://elsewhere.example/x"}, format="json", HTTP_X_SESSION_PROOF=_proof(phone, "POST", url, sid))
    assert r.status_code == 400
