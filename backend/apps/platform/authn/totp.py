"""Time-based one-time passwords (RFC 6238), as used by authenticator apps.

SHA-1, 6 digits, 30-second steps, the settings every common authenticator
app (Google Authenticator, Microsoft Authenticator, 1Password, Authy) uses.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

STEP_SECONDS = 30
DIGITS = 6
# Accept the previous and next step too, to allow for clock drift.
DRIFT_STEPS = 1


def new_secret() -> str:
    """A random 160-bit secret, base32-encoded without padding."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def current_step(at: float | None = None) -> int:
    return int((time.time() if at is None else at) // STEP_SECONDS)


def code_at_step(secret: str, step: int) -> str:
    padded = secret + "=" * (-len(secret) % 8)
    key = base64.b32decode(padded.upper())
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(value % (10**DIGITS)).zfill(DIGITS)


def verify(secret: str, code: str, *, last_used_step: int = 0, at: float | None = None) -> int | None:
    """Return the matched time step if `code` is valid and newer than
    `last_used_step` (so it can't be replayed), else None."""
    code = (code or "").strip().replace(" ", "")
    if len(code) != DIGITS or not code.isdigit():
        return None
    now = current_step(at)
    for step in range(now - DRIFT_STEPS, now + DRIFT_STEPS + 1):
        if step > last_used_step and hmac.compare_digest(code_at_step(secret, step), code):
            return step
    return None


def provisioning_uri(secret: str, *, account_name: str, issuer: str = "FamilyOS") -> str:
    """otpauth:// URI that authenticator apps read from a QR code."""
    label = quote(f"{issuer}:{account_name}")
    return (
        f"otpauth://totp/{label}?secret={secret}&issuer={quote(issuer)}"
        f"&algorithm=SHA1&digits={DIGITS}&period={STEP_SECONDS}"
    )
