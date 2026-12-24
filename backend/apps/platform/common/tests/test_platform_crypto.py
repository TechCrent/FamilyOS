"""Platform-secret encryption (D12 design §6, ADR 0002 D6)."""

import base64
import hashlib
import json
import os
import subprocess
import sys
from io import StringIO
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command

from apps.platform.common import crypto

BACKEND = Path(__file__).resolve().parents[4]


def _ring(active, *ids):
    return json.dumps({"active": active, "keys": {i: crypto.generate_key() for i in ids}})


@pytest.fixture
def keys(settings):
    settings.PLATFORM_KEYS = _ring("k1", "k1")
    settings.PLATFORM_KEYS_FILE = ""
    return settings


def test_round_trip_uses_configured_key_and_fresh_randomness(keys):
    a = crypto.encrypt("JBSWY3DPEHPK3PXP", "authn.totp_seed")
    b = crypto.encrypt("JBSWY3DPEHPK3PXP", "authn.totp_seed")
    assert a.startswith("pk1:k1:") and a != b
    assert "JBSWY3DPEHPK3PXP" not in a
    assert crypto.decrypt(a, "authn.totp_seed") == "JBSWY3DPEHPK3PXP"
    assert not crypto.keyring().is_dev_fallback


def test_purpose_is_bound_and_tampering_is_detected(keys):
    token = crypto.encrypt("secret", "authn.totp_seed")
    with pytest.raises(ValueError):
        crypto.decrypt(token, "some.other_field")
    parts = token.split(":")
    ct = bytearray(base64.urlsafe_b64decode(parts[5] + "=" * (-len(parts[5]) % 4)))
    ct[0] ^= 1
    parts[5] = base64.urlsafe_b64encode(bytes(ct)).decode().rstrip("=")
    with pytest.raises(ValueError):
        crypto.decrypt(":".join(parts), "authn.totp_seed")


def test_rotation_rewraps_without_touching_ciphertext(settings):
    ring = {"k1": crypto.generate_key(), "k2": crypto.generate_key()}
    settings.PLATFORM_KEYS = json.dumps({"active": "k1", "keys": {"k1": ring["k1"]}})
    token = crypto.encrypt("seed", "p")
    settings.PLATFORM_KEYS = json.dumps({"active": "k2", "keys": ring})
    assert crypto.needs_rotation(token)
    rotated = crypto.rotate(token, "p")
    assert rotated.split(":")[1] == "k2" and rotated.split(":")[4:] == token.split(":")[4:]
    assert not crypto.needs_rotation(rotated)
    # Once rotated, the old key can be retired.
    settings.PLATFORM_KEYS = json.dumps({"active": "k2", "keys": {"k2": ring["k2"]}})
    assert crypto.decrypt(rotated, "p") == "seed"
    with pytest.raises(ValueError, match="not configured"):
        crypto.decrypt(token, "p")


def _legacy_token(secret_key, value):
    key = base64.urlsafe_b64encode(hashlib.sha256(("field-encryption:" + secret_key).encode()).digest())
    return Fernet(key).encrypt(value.encode()).decode()


def test_old_format_is_readable_and_rotates_to_new(keys):
    from django.conf import settings

    old = _legacy_token(settings.SECRET_KEY, "legacy-seed")
    assert crypto.is_legacy(old) and crypto.needs_rotation(old)
    assert crypto.decrypt(old) == "legacy-seed"
    new = crypto.rotate(old, "authn.totp_seed")
    assert new.startswith("pk1:k1:") and crypto.decrypt(new, "authn.totp_seed") == "legacy-seed"


def test_keyring_validation():
    with pytest.raises(ImproperlyConfigured):
        crypto.parse_keyring("not json")
    with pytest.raises(ImproperlyConfigured):
        crypto.parse_keyring(json.dumps({"active": "k9", "keys": {"k1": crypto.generate_key()}}))
    with pytest.raises(ImproperlyConfigured):
        crypto.parse_keyring(json.dumps({"active": "k1", "keys": {"k1": "c2hvcnQ"}}))
    with pytest.raises(ImproperlyConfigured):
        crypto.parse_keyring(json.dumps({"active": "a:b", "keys": {"a:b": crypto.generate_key()}}))


def test_no_dev_fallback_outside_development():
    with pytest.raises(ImproperlyConfigured):
        crypto._keyring_for("", False, "anything")
    assert crypto._keyring_for("", True, "anything").is_dev_fallback


def test_keys_file_is_read(settings, tmp_path):
    path = tmp_path / "keys.json"
    path.write_text(_ring("kf", "kf"), encoding="utf-8")
    settings.PLATFORM_KEYS = ""
    settings.PLATFORM_KEYS_FILE = str(path)
    assert crypto.encrypt("x").startswith("pk1:kf:")


def test_server_refuses_to_start_without_keys_outside_development():
    env = {k: v for k, v in os.environ.items() if k not in {"PLATFORM_KEYS", "PLATFORM_KEYS_FILE"}}
    env.update({"DJANGO_DEBUG": "false", "DJANGO_SECRET_KEY": "x", "PLATFORM_KEYS": "", "PLATFORM_KEYS_FILE": ""})
    code = "import config.settings"
    result = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=env, capture_output=True, text=True)
    assert result.returncode != 0 and "PLATFORM_KEYS" in result.stderr
    env["PLATFORM_KEYS"] = _ring("k1", "k1")
    assert subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=env, capture_output=True).returncode == 0


@pytest.mark.django_db
def test_rotate_command_migrates_authenticator_seeds(keys, account):
    from django.conf import settings

    from apps.platform.authn import services as authn
    from apps.platform.authn.models import TotpAuthenticator

    TotpAuthenticator.objects.create(account=account, secret_encrypted=_legacy_token(settings.SECRET_KEY, "JBSWY3DPEHPK3PXP"))
    out = StringIO()
    call_command("rotate_platform_keys", "--dry-run", stdout=out)
    assert "would update 1" in out.getvalue()
    assert crypto.is_legacy(TotpAuthenticator.objects.get().secret_encrypted)
    call_command("rotate_platform_keys", stdout=StringIO())
    stored = TotpAuthenticator.objects.get().secret_encrypted
    assert stored.startswith("pk1:k1:")
    assert crypto.decrypt(stored, authn.TOTP_PURPOSE) == "JBSWY3DPEHPK3PXP"
    out = StringIO()
    call_command("rotate_platform_keys", stdout=out)
    assert "Total updated: 0" in out.getvalue()


def test_generate_key_command_prints_a_32_byte_key():
    out = StringIO()
    call_command("generate_platform_key", "--id", "k2", stdout=out, stderr=StringIO())
    key_id, value = out.getvalue().strip().replace('"', "").split(": ")
    assert key_id == "k2" and len(base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))) == 32
