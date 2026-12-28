"""Passkeys (WebAuthn), through the py_webauthn library. Each challenge is used once and expires in five minutes."""

from __future__ import annotations

import json
import secrets
from urllib.parse import urlparse

import webauthn
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url, options_to_json
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from apps.platform.common.exceptions import PermissionDeniedError

from .models import WebPasskey

CHALLENGE_SECONDS = 300
FAILED = "That passkey didn't work. Try again."


def _origin() -> str:
    return settings.FAMILY_WEB_ORIGIN


def _rp_id() -> str:
    return urlparse(_origin()).hostname or ""


def _remember(challenge: bytes, purpose: str) -> str:
    key = secrets.token_urlsafe(24)
    cache.set(f"family-web:challenge:{key}", {"challenge": bytes_to_base64url(challenge), "purpose": purpose}, CHALLENGE_SECONDS)
    return key


def _take(key: str, purpose: str) -> bytes:
    name = f"family-web:challenge:{str(key)[:64]}"
    saved = cache.get(name)
    # delete() says whether it was still there, so of two requests with the same challenge only one gets it.
    if not saved or not cache.delete(name) or saved["purpose"] != purpose:
        raise PermissionDeniedError(FAILED)
    return base64url_to_bytes(saved["challenge"])


def registration_options(account, *, purpose: str) -> dict:
    options = webauthn.generate_registration_options(
        rp_id=_rp_id(), rp_name=settings.FAMILY_WEB_NAME, user_id=account.id.bytes, user_name=account.username,
        user_display_name=account.person.display_name if account.person_id else account.username,
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED, user_verification=UserVerificationRequirement.REQUIRED),
        exclude_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(c))
                             for c in account.web_passkeys.values_list("credential_id", flat=True)])
    return {"challenge_id": _remember(options.challenge, purpose), "options": json.loads(options_to_json(options))}


def register(account, *, challenge_id: str, credential, label: str, purpose: str) -> WebPasskey:
    challenge = _take(challenge_id, purpose)
    if not isinstance(credential, dict):
        raise PermissionDeniedError(FAILED)
    try:
        done = webauthn.verify_registration_response(
            credential=credential, expected_challenge=challenge, expected_rp_id=_rp_id(), expected_origin=_origin(),
            require_user_verification=True)
    except (WebAuthnException, ValueError, KeyError, TypeError) as exc:
        raise PermissionDeniedError(FAILED) from exc
    credential_id = bytes_to_base64url(done.credential_id)
    if WebPasskey.objects.filter(credential_id=credential_id).exists():
        raise PermissionDeniedError(FAILED)
    return WebPasskey.objects.create(
        account=account, credential_id=credential_id, public_key=done.credential_public_key, sign_count=done.sign_count,
        label=(label or "").strip()[:120] or "Passkey", synced=done.credential_backed_up, last_used_at=timezone.now())


def sign_in_options(*, purpose: str, account=None, challenge: bytes | None = None) -> dict:
    """Without an account no list is given, so the answer says nothing about who has a passkey."""
    allow = [] if account is None else [PublicKeyCredentialDescriptor(id=base64url_to_bytes(c))
                                        for c in account.web_passkeys.values_list("credential_id", flat=True)]
    options = webauthn.generate_authentication_options(
        rp_id=_rp_id(), challenge=challenge, allow_credentials=allow, user_verification=UserVerificationRequirement.REQUIRED)
    return {"challenge_id": _remember(options.challenge, purpose), "options": json.loads(options_to_json(options))}


def verify(*, challenge_id: str, credential, purpose: str, account=None) -> WebPasskey:
    challenge = _take(challenge_id, purpose)
    credential_id = str(credential.get("id") or "") if isinstance(credential, dict) else ""
    passkey = WebPasskey.objects.select_related("account", "account__person").filter(credential_id=credential_id).first()
    if passkey is None or (account is not None and passkey.account_id != account.id):
        raise PermissionDeniedError(FAILED)
    try:
        done = webauthn.verify_authentication_response(
            credential=credential, expected_challenge=challenge, expected_rp_id=_rp_id(), expected_origin=_origin(),
            credential_public_key=bytes(passkey.public_key), credential_current_sign_count=passkey.sign_count,
            require_user_verification=True)
    except (WebAuthnException, ValueError, KeyError, TypeError) as exc:
        raise PermissionDeniedError(FAILED) from exc
    passkey.sign_count, passkey.last_used_at, passkey.synced = done.new_sign_count, timezone.now(), done.credential_backed_up
    passkey.save(update_fields=["sign_count", "last_used_at", "synced", "updated_at"])
    return passkey
