"""Linking the FamilyAI app to the family app on the same phone (FamilyAI stage 3; ADR 0005).

- The family app, signed in (an idle lock is fine, C8), asks for a one-time code that lasts 60 seconds. It hands it
  to the FamilyAI app through a service only apps signed with our key can call (C2).
- The FamilyAI app exchanges the code, from the same device, for its own `familyai` session on the same account,
  linked to that family session. It sends two public keys: one that signs every request (as every app does) and
  one the phone unlocks only with the fingerprint or PIN (C7).
- A `familyai` session works only while its family session is active and the device is authorised (C3), and only
  on the assistant's endpoints and its own (C9); see `authentication.py`.
- To unlock after the idle time, or to confirm a Sensitive action, the app signs a one-time challenge with the
  fingerprint key (C7). The password is the fallback (`/auth/reauthenticate/`, `step_up`).
"""

from __future__ import annotations

import base64
import datetime
import secrets

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from apps.platform.common.exceptions import FamilyAILockedError, PermissionDeniedError, ValidationPlatformError

from . import proof
from .models import AuthenticationEvent, AuthSession, FamilyAILinkCode, hash_token

CODE_SECONDS = 60
CHALLENGE_SECONDS = 60
# The FamilyAI app checks every 5 minutes while open, and before its first request after opening. A check older
# than this means the family app may be gone: requests are refused (not ended) until a fresh check succeeds.
CHECK_MINUTES = 30
CHECK_NEEDED = "Open the family app on this phone to keep using FamilyAI."
FAMILYAI = AuthSession.Surface.FAMILYAI
# What a `familyai` session may call (ADR 0005, C9). Everything else in the API refuses it.
# Its own updates too: the newest FamilyAI, nothing about the family.
ALLOWED_PREFIXES = ("/api/v1/assistant/", "/api/v1/auth/familyai/", "/api/v1/apps/update/")
ALLOWED_PATHS = ("/api/v1/auth/logout/", "/api/v1/auth/session/", "/api/v1/auth/reauthenticate/",
                 "/api/v1/health/")
# What still works while a check is due: the check itself, and ending the link.
CHECK_EXEMPT = ("/api/v1/auth/familyai/check/", "/api/v1/auth/logout/", "/api/v1/auth/familyai/linked/")
# Console-only assistant endpoints are refused by their own permission as well.
REFUSED_PREFIXES = ("/api/v1/assistant/console/",)
LINK_REFUSED = "Open the family app and sign in, then try again."


def may_call(path: str) -> bool:
    if any(path.startswith(p) for p in REFUSED_PREFIXES):
        return False
    return path in ALLOWED_PATHS or any(path.startswith(p) for p in ALLOWED_PREFIXES)


class CheckNeeded(Exception):
    """The family app hasn't been seen on the phone recently (it may have been deleted)."""


def check_linked(session: AuthSession, path: str = "") -> None:
    """Called on every request from a `familyai` session (C3). Raises PermissionDeniedError (and ends the
    FamilyAI session) if its family session has ended, or CheckNeeded if the family app hasn't been seen lately."""
    parent = session.parent
    if (parent is None or not parent.is_active or parent.surface != AuthSession.Surface.FAMILY
            or parent.account_id != session.account_id or parent.device_id != session.device_id
            or not session.account.is_active):
        session.revoke()
        raise PermissionDeniedError(LINK_REFUSED)
    # The family context follows the family app (it may switch family).
    session.family_group_id = parent.family_group_id
    session.family_group = parent.family_group
    checked = session.link_checked_at or session.created_at
    if path not in CHECK_EXEMPT and timezone.now() - checked > datetime.timedelta(minutes=CHECK_MINUTES):
        raise CheckNeeded(CHECK_NEEDED)


def _event(session, kind: str, request, success: bool = True) -> None:
    from .services import _client_meta

    ip, ua = _client_meta(request) if request is not None else (None, "")
    AuthenticationEvent.objects.create(account=session.account, event_type=kind, success=success, session=session,
                                       ip_address=ip, user_agent=ua)


def issue_link_secret(*, request) -> dict:
    """The family app (signed in, an auto-lock is fine) gets a fresh secret for its link service; the old one stops
    working. The secret can only ask for link codes for this family session."""
    session = getattr(request, "auth_session", None)
    if session is None or session.surface != AuthSession.Surface.FAMILY or not session.is_active:
        raise PermissionDeniedError(LINK_REFUSED)
    if session.account.is_console_holder or getattr(session.account, "realm", "family") != "family":
        raise PermissionDeniedError(LINK_REFUSED)
    raw = secrets.token_urlsafe(32)
    session.link_secret_hash = hash_token(raw)
    session.save(update_fields=["link_secret_hash", "updated_at"])
    return {"secret": raw}


def session_for_link_secret(raw: str) -> AuthSession:
    """The family session a link secret belongs to, while it is active on an authorised phone."""
    if not raw:
        raise PermissionDeniedError(LINK_REFUSED)
    session = (AuthSession.objects.select_related("account", "device")
               .filter(link_secret_hash=hash_token(str(raw)), surface=AuthSession.Surface.FAMILY, is_active=True)
               .first())
    if (session is None or session.device is None or session.device.status != "authorised"
            or not session.account.is_active):
        raise PermissionDeniedError(LINK_REFUSED)
    return session


def issue_link_code(*, request, session: AuthSession | None = None) -> dict:
    session = session or getattr(request, "auth_session", None)
    if session is None or session.surface != AuthSession.Surface.FAMILY or not session.is_active:
        raise PermissionDeniedError(LINK_REFUSED)
    if session.account.is_console_holder or getattr(session.account, "realm", "family") != "family":
        raise PermissionDeniedError(LINK_REFUSED)
    raw = secrets.token_urlsafe(24)
    expires = timezone.now() + datetime.timedelta(seconds=CODE_SECONDS)
    FamilyAILinkCode.objects.create(code_hash=hash_token(raw), family_session=session, expires_at=expires)
    return {"code": raw, "expires_at": expires}


def link(*, request, code: str, device_fingerprint: str, proof_key: str, unlock_key: str,
         label: str = "FamilyAI") -> tuple[AuthSession, str]:
    """Exchange a link code for a `familyai` session. One answer for every failure, so it reveals nothing."""
    from .services import _client_meta

    if not code or not device_fingerprint or not proof_key:
        raise ValidationPlatformError("Update the app and try again.")
    proof_key = proof.parse_public_key(proof_key)
    # No unlock key: the phone has no screen lock (or no way to use it), so unlocking and Sensitive cards use the
    # password instead (C7's fallback).
    unlock_key = proof.parse_public_key(unlock_key) if unlock_key else ""
    ip, ua = _client_meta(request)
    session = raw = None
    with transaction.atomic():
        # Lock only the code row: Postgres refuses FOR UPDATE on the nullable side of the joins (CI).
        row = (FamilyAILinkCode.objects.select_for_update(of=("self",)).select_related(
            "family_session", "family_session__device", "family_session__account")
            .filter(code_hash=hash_token(str(code))).first())
        now = timezone.now()
        usable = row is not None and row.used_at is None and row.expires_at >= now
        if usable:
            row.used_at = now  # single use, even when the rest is refused (raised after this commits)
            row.save(update_fields=["used_at", "updated_at"])
            family = row.family_session
            device = family.device
            same_phone = (device is not None
                          and device.device_fingerprint_hash == hash_token(str(device_fingerprint).strip()))
            if (family.is_active and same_phone and device.status == "authorised" and family.account.is_active
                    and not family.account.is_console_holder):
                # One FamilyAI session per family session: a new link replaces the old one.
                AuthSession.objects.filter(parent=family, is_active=True).update(is_active=False, revoked_at=now)
                session, raw = AuthSession.issue(account=family.account, device=device,
                                                 family_group=family.family_group, user_agent=ua or label,
                                                 ip_address=ip, auth_methods=["linked"], surface=FAMILYAI,
                                                 proof_key=proof_key)
                session.parent = family
                session.unlock_key = unlock_key
                session.link_checked_at = now
                session.save(update_fields=["parent", "unlock_key", "link_checked_at", "updated_at"])
    if session is None:
        raise PermissionDeniedError(LINK_REFUSED)
    _event(session, "familyai_linked", request)
    return session, raw


def check_presence(*, request, code: str) -> AuthSession:
    """The FamilyAI app shows a fresh link code from the family app on this phone: proof that the family app is
    still installed and signed in to the same session (an auto-lock is fine). A code from any other session is
    refused, and spent."""
    session = _familyai_session(request, need_key=False)
    with transaction.atomic():
        row = (FamilyAILinkCode.objects.select_for_update()
               .filter(code_hash=hash_token(str(code or ""))).first())
        now = timezone.now()
        ok = (row is not None and row.used_at is None and row.expires_at >= now
              and row.family_session_id == session.parent_id)
        if row is not None and row.used_at is None:
            row.used_at = now
            row.save(update_fields=["used_at", "updated_at"])
        if ok:
            session.link_checked_at = now
            session.save(update_fields=["link_checked_at", "updated_at"])
    if not ok:
        raise PermissionDeniedError(CHECK_NEEDED)
    return session


NO_PHONE_LOCK = "This phone's lock can't be used here. Use your password."


def _familyai_session(request, need_key: bool = True) -> AuthSession:
    session = getattr(request, "auth_session", None)
    if session is None or session.surface != FAMILYAI:
        raise PermissionDeniedError("FamilyAI only.")
    if need_key and not session.unlock_key:
        raise PermissionDeniedError(NO_PHONE_LOCK)
    return session


def challenge(*, request) -> dict:
    session = _familyai_session(request)
    value = secrets.token_urlsafe(32)
    cache.set(f"familyai-challenge:{session.id}", value, CHALLENGE_SECONDS)
    return {"challenge": value, "expires_in": CHALLENGE_SECONDS}


def challenge_message(session_id, value: str, purpose: str = "unlock") -> bytes:
    """What the fingerprint key signs. `purpose` ties it to one use, so a signature made to unlock the app can't
    confirm a card, and one made for a card can't confirm another: "unlock", or confirm_purpose(card)."""
    return f"familyai-{purpose}\n{session_id}\n{value}".encode()


def confirm_purpose(action_id, card_fingerprint: str) -> str:
    return f"confirm:{action_id}:{card_fingerprint}"


def _verify(stored_key: str, signature: bytes, data: bytes) -> bool:
    """Android Keystore signs ECDSA as DER; accept DER or raw r||s for P-256, and Ed25519."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import load_der_public_key

    alg, _, key = stored_key.partition(":")
    if alg == "p256" and len(signature) != 64:
        try:
            load_der_public_key(proof._b64(key)).verify(signature, data, ec.ECDSA(hashes.SHA256()))
            return True
        except (InvalidSignature, ValueError):
            return False
    return proof._verify_signature(stored_key, signature, data)


def check_signed_challenge(*, request, signature: str, purpose: str = "unlock") -> AuthSession:
    """True proof of the fingerprint (C7): the current challenge, signed with the phone's key for this purpose.
    Single use."""
    session = _familyai_session(request)
    key = f"familyai-challenge:{session.id}"
    value = cache.get(key)
    try:
        sig = base64.urlsafe_b64decode(str(signature) + "=" * (-len(str(signature)) % 4))
    except ValueError:
        sig = b""
    if not value or not cache.delete(key) or not sig or not _verify(session.unlock_key, sig, challenge_message(session.id, value, purpose)):
        _event(session, "familyai_unlock_failed", request, success=False)
        raise PermissionDeniedError("That didn't work. Try again, or use your password.")
    return session


def private_locked(session) -> bool:
    """C79: while the family app is idle-locked, FamilyAI asks for the phone's lock (or the
    password) before it reads money, documents, texts, calls or notifications. One proof lasts until the family app
    locks again. Other questions are answered as usual, and a family session itself is never held back here."""
    if session is None or getattr(session, "surface", "") != FAMILYAI:
        return False
    parent = session.parent
    if parent is None or not parent.is_locked:
        return False
    proven, since = session.step_up_at, parent.locked_at
    return not (proven and since and proven >= since)


def require_unlocked(session) -> None:
    """Before work that goes on by itself and may read private things (C91)."""
    if private_locked(session):
        raise FamilyAILockedError("Unlock FamilyAI first, then start it again.")


def unlock(*, request, signature: str) -> AuthSession:
    session = check_signed_challenge(request=request, signature=signature)
    session.unlock_after_reauth()
    session.step_up_at = timezone.now()
    session.save(update_fields=["step_up_at", "updated_at"])
    _event(session, "familyai_unlocked", request)
    return session


def linked_sessions(*, account):
    return (AuthSession.objects.filter(account=account, surface=FAMILYAI, is_active=True, parent__is_active=True)
            .select_related("device").order_by("-created_at"))


def unlink(*, request, session_id=None) -> int:
    """From the family app (one linked session, or all of them) or from FamilyAI itself (its own)."""
    current = getattr(request, "auth_session", None)
    if current is None:
        raise PermissionDeniedError(LINK_REFUSED)
    if current.surface == FAMILYAI:
        current.revoke()
        _event(current, "familyai_unlinked", request)
        return 1
    qs = linked_sessions(account=current.account)
    if session_id:
        qs = qs.filter(id=session_id)
    ended = 0
    for s in qs:
        s.revoke()
        _event(s, "familyai_unlinked", request)
        ended += 1
    return ended
