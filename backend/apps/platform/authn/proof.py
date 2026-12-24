"""Sessions tied to their device.

At sign-in each app makes a key pair and sends the public key. Every request then carries
`X-Session-Proof: <unix time>.<nonce>.<signature>`, signing

    METHOD \\n /api/v1/path/ \\n time \\n nonce \\n session id

with the private key, which never leaves the device. A copied token or cookie is useless without it.
The time must be within PROOF_WINDOW seconds and each nonce is accepted once.

Phones use Ed25519 (libsodium); the console uses a non-extractable P-256 key from the browser
(WebCrypto ECDSA with SHA-256, signature as raw r||s).

Things a phone loads by URL without headers it can set per request (photos, voice notes, files) use a
file ticket instead: a 60-second link to one path, issued to a proven session.
"""

from __future__ import annotations

import base64
import re
import time

from django.conf import settings
from django.core import signing
from django.core.cache import cache
from rest_framework import exceptions

PROOF_HEADER = "X-Session-Proof"
PROOF_WINDOW = 60
NONCE_TTL = 120
TICKET_SECONDS = 60
_NONCE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
_TICKET_SALT = "fos.file-ticket"


def _b64(value: str) -> bytes:
    value = value.strip()
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def parse_public_key(value: str) -> str:
    """Check a public key sent at sign-in and return it in stored form ("ed25519:..." or "p256:...")."""
    from cryptography.hazmat.primitives.asymmetric import ec, ed25519
    from cryptography.hazmat.primitives.serialization import load_der_public_key

    from apps.platform.common.exceptions import ValidationPlatformError

    alg, _, key = (value or "").partition(":")
    try:
        raw = _b64(key)
        if alg == "ed25519":
            ed25519.Ed25519PublicKey.from_public_bytes(raw)
        elif alg == "p256":
            loaded = load_der_public_key(raw)
            if not isinstance(loaded, ec.EllipticCurvePublicKey) or loaded.curve.name != "secp256r1":
                raise ValueError("not P-256")
        else:
            raise ValueError("unknown algorithm")
    except Exception as exc:  # noqa: BLE001  (any malformed key is the same answer)
        raise ValidationPlatformError("The app's device key isn't valid. Update the app and sign in again.") from exc
    return f"{alg}:{base64.urlsafe_b64encode(raw).decode().rstrip('=')}"


def message(method: str, path: str, ts: str, nonce: str, session_id) -> bytes:
    return f"{method.upper()}\n{path}\n{ts}\n{nonce}\n{session_id}".encode()


def _verify_signature(stored_key: str, signature: bytes, data: bytes) -> bool:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec, ed25519
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
    from cryptography.hazmat.primitives.serialization import load_der_public_key

    alg, _, key = stored_key.partition(":")
    raw = _b64(key)
    try:
        if alg == "ed25519":
            ed25519.Ed25519PublicKey.from_public_bytes(raw).verify(signature, data)
            return True
        if alg == "p256":
            if len(signature) != 64:
                return False
            der = encode_dss_signature(int.from_bytes(signature[:32], "big"), int.from_bytes(signature[32:], "big"))
            load_der_public_key(raw).verify(der, data, ec.ECDSA(hashes.SHA256()))
            return True
    except (InvalidSignature, ValueError):
        return False
    return False


def check(request, session) -> None:
    """Refuse the request unless it proves it comes from the device holding the session's key."""
    header = request.headers.get(PROOF_HEADER, "")
    parts = header.split(".")
    if len(parts) != 3:
        raise exceptions.AuthenticationFailed("This request isn't signed by your device. Sign in again.")
    ts, nonce, sig = parts
    try:
        when = int(ts)
        signature = _b64(sig)
    except ValueError as exc:
        raise exceptions.AuthenticationFailed("This request isn't signed by your device. Sign in again.") from exc
    if abs(time.time() - when) > PROOF_WINDOW:
        raise exceptions.AuthenticationFailed("Your device's clock is off, or the request is old. Check the time and try again.")
    if not _NONCE.match(nonce):
        raise exceptions.AuthenticationFailed("This request isn't signed by your device. Sign in again.")
    if not _verify_signature(session.proof_key, signature, message(request.method, request.path, ts, nonce, session.id)):
        raise exceptions.AuthenticationFailed("This request isn't signed by your device. Sign in again.")
    # Each signed request is accepted once.
    if not cache.add(f"proof:{session.id}:{nonce}", 1, NONCE_TTL):
        raise exceptions.AuthenticationFailed("This request was already used.")


def required() -> bool:
    return bool(getattr(settings, "SESSION_PROOF_REQUIRED", True))


# ---- file tickets ------------------------------------------------------------------------------


def issue_ticket(session, path: str) -> str:
    return signing.dumps({"s": str(session.id), "p": path}, salt=_TICKET_SALT, compress=False)


def read_ticket(ticket: str, path: str) -> str | None:
    """The session id a valid ticket for this path was issued to, or None."""
    try:
        data = signing.loads(ticket, salt=_TICKET_SALT, max_age=TICKET_SECONDS)
    except signing.BadSignature:
        return None
    if not isinstance(data, dict) or data.get("p") != path:
        return None
    return data.get("s")
