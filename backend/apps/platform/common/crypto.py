"""Platform-secret encryption: Tier B of the D12 security architecture.

For small secrets the server itself must use, such as authenticator (TOTP)
seeds. Vault content (Tier A) is never encrypted here; it is encrypted on
members' devices (ADR 0002 D1).

Envelope encryption (docs/architecture/d12-vault-security-architecture.md §6):
each value gets its own random 256-bit data key (AES-256-GCM). The data key
is wrapped by a versioned key-encryption key (KEK) that lives outside the
database: PLATFORM_KEYS (JSON) or PLATFORM_KEYS_FILE (a JSON file), per
ADR 0002 D6. Outside development the server refuses to start without one
(see config/settings.py).

Stored format:  pk1:<key id>:<wrap nonce>:<wrapped data key>:<nonce>:<ciphertext>
(base64url parts). Each value's `purpose` is bound in as associated data, so a
value can't be moved to a different kind of field and still decrypt.

Older values (Fernet tokens from before) can still be read, so
existing authenticators keep working, until `manage.py rotate_platform_keys`
re-encrypts them. New values are never written in the old format.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from dataclasses import dataclass
from functools import lru_cache

from cryptography.exceptions import InvalidTag
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

PREFIX = "pk1"
DEV_KEY_ID = "dev"
_KEY_ID = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


# ---- keys --------------------------------------------------------------------------


@dataclass(frozen=True)
class KeyRing:
    active: str
    keys: dict  # key id -> 32 raw bytes
    is_dev_fallback: bool = False


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _b64e(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def parse_keyring(raw: str) -> KeyRing:
    """{"active": "k1", "keys": {"k1": "<base64url of 32 random bytes>"}}"""
    try:
        data = json.loads(raw)
        active = data["active"]
        keys = {kid: _b64d(value) for kid, value in data["keys"].items()}
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ImproperlyConfigured("Platform keys must be JSON: {\"active\": id, \"keys\": {id: key}}.") from exc
    for kid, key in keys.items():
        if not _KEY_ID.match(kid):
            raise ImproperlyConfigured(f"Platform key id '{kid}' must be 1-32 letters, digits, '-' or '_'.")
        if len(key) != 32:
            raise ImproperlyConfigured(f"Platform key '{kid}' must be 32 bytes (base64url-encoded).")
    if active not in keys:
        raise ImproperlyConfigured(f"The active platform key '{active}' is not among the keys provided.")
    return KeyRing(active=active, keys=keys)


def _configured_raw() -> str:
    raw = getattr(settings, "PLATFORM_KEYS", "") or ""
    path = getattr(settings, "PLATFORM_KEYS_FILE", "") or ""
    if not raw and path:
        try:
            with open(path, encoding="utf-8") as handle:
                raw = handle.read()
        except OSError as exc:
            raise ImproperlyConfigured(f"Cannot read PLATFORM_KEYS_FILE: {exc.strerror}.") from exc
    return raw


@lru_cache(maxsize=8)
def _keyring_for(raw: str, debug: bool, secret_key: str) -> KeyRing:
    if raw:
        return parse_keyring(raw)
    if not debug:
        # settings.py already refuses to start like this; this is a second guard.
        raise ImproperlyConfigured("No platform keys configured (PLATFORM_KEYS or PLATFORM_KEYS_FILE).")
    # Development only: a key derived from SECRET_KEY, never used in production.
    derived = hashlib.sha256(("platform-kek:dev:" + secret_key).encode("utf-8")).digest()
    return KeyRing(active=DEV_KEY_ID, keys={DEV_KEY_ID: derived}, is_dev_fallback=True)


def keyring() -> KeyRing:
    return _keyring_for(_configured_raw(), bool(settings.DEBUG), settings.SECRET_KEY)


def generate_key() -> str:
    """A new random key, base64url-encoded, for adding to the key ring."""
    return _b64e(os.urandom(32))


# ---- encrypt / decrypt -------------------------------------------------------------


def _wrap_aad(key_id: str) -> bytes:
    return f"{PREFIX}|dek|{key_id}".encode("utf-8")


def _data_aad(purpose: str) -> bytes:
    return f"{PREFIX}|data|{purpose}".encode("utf-8")


def encrypt(value: str, purpose: str = "") -> str:
    ring = keyring()
    kek = ring.keys[ring.active]
    dek = AESGCM.generate_key(bit_length=256)
    wrap_nonce, nonce = os.urandom(12), os.urandom(12)
    wrapped = AESGCM(kek).encrypt(wrap_nonce, dek, _wrap_aad(ring.active))
    ciphertext = AESGCM(dek).encrypt(nonce, value.encode("utf-8"), _data_aad(purpose))
    return ":".join([PREFIX, ring.active, *(_b64e(p) for p in (wrap_nonce, wrapped, nonce, ciphertext))])


def _split(token: str):
    parts = token.split(":")
    if len(parts) != 6 or parts[0] != PREFIX:
        raise ValueError("Not a platform-encrypted value.")
    kid = parts[1]
    wrap_nonce, wrapped, nonce, ciphertext = (_b64d(p) for p in parts[2:])
    return kid, wrap_nonce, wrapped, nonce, ciphertext


def _unwrap(kid, wrap_nonce, wrapped) -> bytes:
    ring = keyring()
    if kid not in ring.keys:
        raise ValueError(f"Platform key '{kid}' is not configured; it may have been retired too early.")
    try:
        return AESGCM(ring.keys[kid]).decrypt(wrap_nonce, wrapped, _wrap_aad(kid))
    except InvalidTag as exc:
        raise ValueError("Encrypted value could not be decrypted with the configured keys.") from exc


def is_legacy(token: str) -> bool:
    return not token.startswith(PREFIX + ":")


def decrypt(token: str, purpose: str = "") -> str:
    if is_legacy(token):
        return _legacy_decrypt(token)
    kid, wrap_nonce, wrapped, nonce, ciphertext = _split(token)
    dek = _unwrap(kid, wrap_nonce, wrapped)
    try:
        return AESGCM(dek).decrypt(nonce, ciphertext, _data_aad(purpose)).decode("utf-8")
    except InvalidTag as exc:
        raise ValueError("Encrypted value could not be decrypted (wrong purpose or tampered).") from exc


def needs_rotation(token: str) -> bool:
    """True for old-format values and values wrapped under a non-active key."""
    if is_legacy(token):
        return True
    return token.split(":", 2)[1] != keyring().active


def rotate(token: str, purpose: str = "") -> str:
    """Bring a value up to date. Values already in the current format only have
    their data key re-wrapped under the active key; the ciphertext is unchanged."""
    if is_legacy(token):
        return encrypt(_legacy_decrypt(token), purpose)
    kid, wrap_nonce, wrapped, nonce, ciphertext = _split(token)
    ring = keyring()
    if kid == ring.active:
        return token
    dek = _unwrap(kid, wrap_nonce, wrapped)
    new_wrap_nonce = os.urandom(12)
    new_wrapped = AESGCM(ring.keys[ring.active]).encrypt(new_wrap_nonce, dek, _wrap_aad(ring.active))
    return ":".join([PREFIX, ring.active, *(_b64e(p) for p in (new_wrap_nonce, new_wrapped, nonce, ciphertext))])


# ---- old format (read-only, for migration) ----------------------------------------


def _legacy_decrypt(token: str) -> str:
    configured = getattr(settings, "FIELD_ENCRYPTION_KEY", "") or ""
    if configured:
        key = configured.encode("utf-8")
    else:
        digest = hashlib.sha256(("field-encryption:" + settings.SECRET_KEY).encode("utf-8")).digest()
        key = base64.urlsafe_b64encode(digest)
    try:
        return Fernet(key).decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        raise ValueError("Encrypted value could not be decrypted with the current key.") from exc


# ---- registry of encrypted fields (for rotation) ---------------------------------

_FIELDS: list[tuple[str, str, str]] = []


def register_encrypted_field(model_label: str, field: str, purpose: str) -> None:
    """Declare a text field holding values from encrypt(..., purpose), so
    `rotate_platform_keys` can find it."""
    entry = (model_label, field, purpose)
    if entry not in _FIELDS:
        _FIELDS.append(entry)


def encrypted_fields() -> list[tuple[str, str, str]]:
    return list(_FIELDS)
