"""D12 Vault Phase 2: the server side (ADR 0002; design §5, §9, §11).

The server can't tell real ciphertext from random bytes of the right size, so
these tests use correctly sized random blobs. The client-side cryptography is
tested in apps/console (vault crypto tests).
"""

import base64
import datetime
import os
import uuid

import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.audit.models import AuditRecord
from apps.platform.authn.models import RegisteredDevice
from apps.platform.authn.services import login_with_password, revoke_device
from apps.platform.common.exceptions import DevicePendingError
from apps.departments.vault.models import DeviceKeyWrap, VaultAccessEvent

PASSWORD = "CorrectHorseBattery1!"


def b64(n):
    return base64.b64encode(os.urandom(n)).decode()


def keyset_body():
    return {
        "public_key": b64(32),
        "kdf": {"alg": "argon2id13", "salt": b64(16), "opslimit": 3, "memlimit": 64 * 1024 * 1024},
        "passphrase_wrap_nonce": b64(24),
        "passphrase_wrap": b64(48),
        "recovery_wrap_nonce": b64(24),
        "recovery_wrap": b64(48),
    }


def vault_body():
    return {"id": str(uuid.uuid4()), "name_nonce": b64(24), "name_ct": b64(40), "sealed_key": b64(80)}


def secret_body(risk="normal", category="login"):
    return {
        "id": str(uuid.uuid4()), "category": category, "risk": risk, "key_version": 1,
        "meta_nonce": b64(24), "meta_ct": b64(60),
        "item_key_nonce": b64(24), "item_key_ct": b64(48),
        "payload_nonce": b64(24), "payload_ct": b64(120),
    }


def _member(username, family_group):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1990, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _client(username, family_group, platform="web"):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    request.META["HTTP_X_DEVICE_PLATFORM"] = platform
    kwargs = dict(
        request=request, username=username, password=PASSWORD,
        device_fingerprint=f"{username}-{platform}-device", family_group_id=str(family_group.id),
    )
    try:
        session, token = login_with_password(**kwargs)
    except DevicePendingError as exc:
        # A second device needs approving first (D13); do what the owner would.
        RegisteredDevice.objects.get(id=exc.details["device_id"]).mark_authorised(method="approved_from_device")
        session, token = login_with_password(**kwargs)
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    c.session_obj = session
    return c


def _ready_vault(c):
    assert c.post("/api/v1/vault/keyset/", keyset_body(), format="json").status_code == 201
    assert c.post("/api/v1/vault/keyset/recovery-confirmed/", {}, format="json").status_code == 200
    r = c.post("/api/v1/vault/vaults/", vault_body(), format="json")
    assert r.status_code == 201, r.content
    return r.json()["id"]


@pytest.fixture
def ada(family_group):
    return _member("ada", family_group)


@pytest.mark.django_db
def test_keyset_accepts_only_encrypted_material(family_group, ada, settings):
    settings.VAULT_REVIEW_SIGNED_OFF = False  # don't depend on the local .env
    c = _client("ada", family_group)
    body = keyset_body()
    body["passphrase"] = "hunter2"  # a client bug sending plaintext must be refused
    r = c.post("/api/v1/vault/keyset/", body, format="json")
    assert r.status_code == 400 and "Unexpected fields: passphrase" in r.json()["error"]["message"]
    weak = keyset_body()
    weak["kdf"]["memlimit"] = 1024
    assert c.post("/api/v1/vault/keyset/", weak, format="json").status_code == 400
    short = keyset_body()
    short["public_key"] = b64(16)
    assert c.post("/api/v1/vault/keyset/", short, format="json").status_code == 400
    assert c.post("/api/v1/vault/keyset/", keyset_body(), format="json").status_code == 201
    assert c.post("/api/v1/vault/keyset/", keyset_body(), format="json").status_code == 400  # once only
    got = c.get("/api/v1/vault/keyset/").json()
    assert got["exists"] and got["recovery_confirmed"] is False and got["test_data_only"] is True
    settings.VAULT_REVIEW_SIGNED_OFF = True  # ADR 0002 D7: signed off, so no "test data only"
    assert c.get("/api/v1/vault/keyset/").json()["test_data_only"] is False


@pytest.mark.django_db
def test_no_vault_until_recovery_kit_confirmed(family_group, ada):
    c = _client("ada", family_group)
    c.post("/api/v1/vault/keyset/", keyset_body(), format="json")
    r = c.post("/api/v1/vault/vaults/", vault_body(), format="json")
    assert r.status_code == 400 and "recovery kit" in r.json()["error"]["message"]
    c.post("/api/v1/vault/keyset/recovery-confirmed/", {}, format="json")
    assert c.post("/api/v1/vault/vaults/", vault_body(), format="json").status_code == 201


@pytest.mark.django_db
def test_only_the_key_holder_can_reach_a_vault(family_group, other_family, ada):
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    vault_id = _ready_vault(_client("ada", family_group))
    admin = _member("admin", family_group)
    role = Role.objects.create(family_group=family_group, code="all", name="All", department="D01")
    for code in ("d12.vaults.view_all", "d13.emergency_access.request", "d01.admin"):
        role.permissions.add(Permission.objects.get_or_create(code=code, defaults={"name": code, "department": "D12"})[0])
    RoleAssignment.objects.create(account=admin, family_group=family_group, role=role)
    a = _client("admin", family_group)
    assert a.get("/api/v1/vault/vaults/").json() == []
    assert a.get(f"/api/v1/vault/vaults/{vault_id}/secrets/").status_code in (403, 404)
    _member("outsider", other_family)
    o = _client("outsider", other_family)
    o.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    assert o.get(f"/api/v1/vault/vaults/{vault_id}/secrets/").status_code in (400, 403, 404)


@pytest.mark.django_db
def test_secrets_accept_only_ciphertext(family_group, ada):
    c = _client("ada", family_group)
    vault_id = _ready_vault(c)
    url = f"/api/v1/vault/vaults/{vault_id}/secrets/"
    plain = secret_body()
    plain["title"] = "Barclays"
    assert c.post(url, plain, format="json").status_code == 400
    not_b64 = secret_body()
    not_b64["payload_ct"] = "my password is hunter2"
    assert c.post(url, not_b64, format="json").status_code == 400
    seed = secret_body(category="digital_asset", risk="high")
    assert c.post(url, seed, format="json").status_code == 400  # seeds always get the strongest level
    assert c.post(url, secret_body(), format="json").status_code == 201
    stale = secret_body()
    stale["key_version"] = 2
    assert c.post(url, stale, format="json").status_code == 400


@pytest.mark.django_db
def test_high_risk_secrets_are_withheld_until_step_up(family_group, ada):
    c = _client("ada", family_group)
    vault_id = _ready_vault(c)
    url = f"/api/v1/vault/vaults/{vault_id}/secrets/"
    normal = secret_body()
    high = secret_body(risk="high", category="recovery_codes")
    c.post(url, normal, format="json")
    c.post(url, high, format="json")
    listed = {s["id"]: s for s in c.get(url).json()}
    assert "payload_ct" in listed[normal["id"]]
    assert listed[high["id"]].get("withheld") and "payload_ct" not in listed[high["id"]]
    assert "meta_ct" in listed[high["id"]]  # its (encrypted) title is still listed
    reveal = f"{url}{high['id']}/reveal/"
    assert c.post(reveal, {}, format="json").status_code == 403
    assert c.post("/api/v1/vault/step-up/", {"password": "wrong"}, format="json").status_code == 403
    assert c.post("/api/v1/vault/step-up/", {"password": PASSWORD}, format="json").status_code == 200
    r = c.post(reveal, {}, format="json")
    assert r.status_code == 200 and r.json()["payload_ct"] == high["payload_ct"]
    events = list(VaultAccessEvent.objects.filter(secret_id=high["id"], action="reveal").values_list("result", flat=True))
    assert sorted(events) == ["ok", "refused"]


@pytest.mark.django_db
def test_seed_phrases_only_on_mobile(family_group, ada):
    web = _client("ada", family_group, platform="web")
    vault_id = _ready_vault(web)
    seed = secret_body(category="digital_asset", risk="digital_asset")
    url = f"/api/v1/vault/vaults/{vault_id}/secrets/"
    assert web.post(url, seed, format="json").status_code == 201
    web.post("/api/v1/vault/step-up/", {"password": PASSWORD}, format="json")
    r = web.post(f"{url}{seed['id']}/reveal/", {}, format="json")
    assert r.status_code == 403 and "mobile app" in r.json()["error"]["message"]
    phone = _client("ada", family_group, platform="android")
    phone.post("/api/v1/vault/step-up/", {"password": PASSWORD}, format="json")
    assert phone.post(f"{url}{seed['id']}/reveal/", {}, format="json").status_code == 200


@pytest.mark.django_db
def test_device_platform_is_filled_once_then_fixed(family_group, ada):
    phone = _client("ada", family_group, platform="")
    device = RegisteredDevice.objects.get(id=phone.session_obj.device_id)
    assert device.platform == ""
    _client("ada", family_group, platform="")  # same fingerprint, no header: still unknown
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    for claim in ("android", "web"):
        request.META["HTTP_X_DEVICE_PLATFORM"] = claim
        login_with_password(
            request=request, username="ada", password=PASSWORD,
            device_fingerprint="ada--device", family_group_id=str(family_group.id),
        )
    device.refresh_from_db()
    assert device.platform == "android"  # set once, never changed afterwards


@pytest.mark.django_db
def test_changing_the_passphrase_needs_step_up(family_group, ada):
    c = _client("ada", family_group)
    _ready_vault(c)
    before = c.get("/api/v1/vault/keyset/").json()
    new = {k: v for k, v in keyset_body().items() if k in {"kdf", "passphrase_wrap_nonce", "passphrase_wrap"}}
    assert c.put("/api/v1/vault/keyset/passphrase/", new, format="json").status_code == 403
    c.post("/api/v1/vault/step-up/", {"password": PASSWORD}, format="json")
    r = c.put("/api/v1/vault/keyset/passphrase/", new, format="json")
    assert r.status_code == 200
    after = r.json()
    assert after["passphrase_wrap"] == new["passphrase_wrap"]
    assert after["recovery_wrap"] == before["recovery_wrap"] and after["public_key"] == before["public_key"]


@pytest.mark.django_db
def test_replacing_the_recovery_kit(family_group, ada):
    c = _client("ada", family_group)
    c.post("/api/v1/vault/keyset/", keyset_body(), format="json")
    new = {"recovery_wrap_nonce": b64(24), "recovery_wrap": b64(48)}
    # Before any kit is confirmed (e.g. the page was closed mid-setup): allowed.
    assert c.put("/api/v1/vault/keyset/recovery/", new, format="json").status_code == 200
    c.post("/api/v1/vault/keyset/recovery-confirmed/", {}, format="json")
    # After confirming: needs step-up, and the new kit must be confirmed again.
    assert c.put("/api/v1/vault/keyset/recovery/", new, format="json").status_code == 403
    c.post("/api/v1/vault/step-up/", {"password": PASSWORD}, format="json")
    r = c.put("/api/v1/vault/keyset/recovery/", new, format="json")
    assert r.status_code == 200 and r.json()["recovery_confirmed"] is False


@pytest.mark.django_db
def test_concurrent_edits_do_not_overwrite(family_group, ada):
    c = _client("ada", family_group)
    vault_id = _ready_vault(c)
    s = secret_body()
    url = f"/api/v1/vault/vaults/{vault_id}/secrets/"
    c.post(url, s, format="json")
    update = {k: v for k, v in secret_body().items() if k != "id"}
    assert c.put(f"{url}{s['id']}/", {**update, "revision": 1}, format="json").status_code == 200
    assert c.put(f"{url}{s['id']}/", {**update, "revision": 1}, format="json").status_code == 400


@pytest.mark.django_db
def test_revoking_a_device_removes_its_unlock_key(family_group, ada):
    c = _client("ada", family_group)
    _ready_vault(c)
    assert c.put("/api/v1/vault/keyset/device/", {"nonce": b64(24), "wrapped": b64(48)}, format="json").status_code == 200
    assert c.get("/api/v1/vault/keyset/").json()["device_wrap"] is not None
    other = _client("ada", family_group, platform="android")
    assert other.get("/api/v1/vault/keyset/").json()["device_wrap"] is None  # never another device's
    revoke_device(account=ada, device_id=c.session_obj.device_id, reason="lost")
    assert not DeviceKeyWrap.objects.exists()


@pytest.mark.django_db
def test_history_and_audit_never_contain_values(family_group, ada):
    c = _client("ada", family_group)
    vault_id = _ready_vault(c)
    s = secret_body()
    c.post(f"/api/v1/vault/vaults/{vault_id}/secrets/", s, format="json")
    c.post("/api/v1/vault/events/", {"action": "copied", "vault_id": vault_id, "secret_id": s["id"]}, format="json")
    assert c.post("/api/v1/vault/events/", {"action": "copied", "value": "x"}, format="json").status_code == 400
    history = c.get(f"/api/v1/vault/vaults/{vault_id}/history/").json()
    assert {"secret_created", "copied", "vault_created"} <= {h["action"] for h in history}
    copied = next(h for h in history if h["action"] == "copied")
    assert copied["source"] == "client"
    for record in AuditRecord.objects.filter(department="D12"):
        text = f"{record.summary} {record.before} {record.after} {record.metadata}"
        assert s["payload_ct"] not in text and s["meta_ct"] not in text
