"""Signing in and unlocking with the phone's own lock.

What the phone has: a key pair made in its secure hardware that works only after its lock (fingerprint, face, PIN,
pattern or password) is passed, for every single use, and can't be taken out. The server keeps the public half in a
PhoneLock row tied to one person, one approved phone and one app.

How a sign-in goes: the phone asks for a challenge; the server gives a random one that lives a minute, is used once and
is tied to that lock (so to the person, phone and app) and to the purpose; the phone signs it after the lock prompt; the
server checks the signature and every rule below, then opens the same session a password sign-in on that phone would.
A "the lock was passed" flag kept on the phone opens nothing: only a valid signature does. The password is never kept.

It stops working, and the password is needed again, when:
- the password is changed or reset, by any route (the stamp no longer matches, and the lock is ended on the spot);
- the phone is removed or no longer approved, or its sign-in is ended remotely (the lock is ended);
- the account is suspended or recovered, or the person turns it off (the lock is ended);
- the phone says the key is no longer valid (it deletes it; the next turn-on replaces the lock);
- more than PHONE_LOCK_MAX_DAYS pass without the password being given on this phone (it is asked once, then counts again).

Two-step: a sign-in on a new session still asks for the authenticator code on an account that has two-step on, exactly as
a password sign-in does, so two-step is never weaker. Unlocking a quiet session needs no code, as with the password.
Turning the lock on needs the password (and the code, when two-step is on). The password is still the only thing that
opens the very sensitive acts: changing the password or email, the vault passphrase, turning two-step off.
"""

from __future__ import annotations

import datetime
import hashlib
import hmac
import secrets

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.common.exceptions import (
    MfaRequiredError,
    PermissionDeniedError,
    TooManyAttemptsError,
    ValidationPlatformError,
)

from . import proof
from .models import AuthenticationEvent, AuthSession, PhoneLock, RegisteredDevice

CHALLENGE_SECONDS = 60
MAX_FAILURES = 5
FAILURE_WINDOW = datetime.timedelta(minutes=15)
APPS = ("family", "outsider")
PROTECTIONS = ("strongbox", "hardware")
REFUSED = "Use your password to sign in this time."
NOT_NOW = "That didn't work. Try again, or use your password."
_CACHE = "phone-lock:challenge:"


def max_days() -> int:
    """The longest the lock works without the password being given on the phone."""
    return int(getattr(settings, "PHONE_LOCK_MAX_DAYS_WITHOUT_PASSWORD", 30))


# ---- the password, as far as the lock is concerned -------------------------------------------------------------


def stamp(account) -> str:
    """A keyed hash of the stored password hash: it changes whenever the password does, however it was changed."""
    return hmac.new(settings.SECRET_KEY.encode(), f"phone-lock|{account.password}".encode(), hashlib.sha256).hexdigest()


def password_proved(account, device) -> None:
    """The password was just given on this phone: its locks count from now, and keep matching the password."""
    if device is None:
        return
    PhoneLock.objects.filter(account=account, device=device, revoked_at__isnull=True).update(
        password_stamp=stamp(account), password_proved_at=timezone.now())


# ---- ending locks ------------------------------------------------------------------------------------------------


def revoke(locks, reason: str) -> int:
    ended = 0
    for lock in locks.filter(revoked_at__isnull=True) if hasattr(locks, "filter") else locks:
        lock.revoked_at, lock.revoked_reason = timezone.now(), reason[:80]
        lock.save(update_fields=["revoked_at", "revoked_reason", "updated_at"])
        AuthenticationEvent.objects.create(account=lock.account, event_type="phone_lock_ended", success=True,
                                           device=lock.device, details={"reason": reason, "lock": str(lock.id)})
        ended += 1
    return ended


def end_for_account(account, reason: str) -> int:
    return revoke(PhoneLock.objects.filter(account=account), reason)


def end_for_device(device, reason: str) -> int:
    return revoke(PhoneLock.objects.filter(device=device), reason)


def end_for_sessions(sessions, reason: str = "signed out remotely") -> int:
    """Sessions someone else (or another phone) ended: the phones they were on need the password again."""
    ids = {s.device_id for s in sessions if s.device_id}
    return revoke(PhoneLock.objects.filter(device_id__in=ids), reason) if ids else 0


# ---- challenges --------------------------------------------------------------------------------------------------


def _issue(purpose: str, **bound) -> dict:
    challenge_id, value = secrets.token_urlsafe(24), secrets.token_urlsafe(32)
    cache.set(_CACHE + challenge_id, {"value": value, "purpose": purpose, **bound}, CHALLENGE_SECONDS)
    return {"challenge_id": challenge_id, "challenge": value, "expires_in": CHALLENGE_SECONDS}


def _take(challenge_id: str, purpose: str) -> dict:
    """The challenge's record, once: of two requests with the same challenge only one gets it, and one made for another
    purpose is spent and refused."""
    name = _CACHE + str(challenge_id or "")[:64]
    data = cache.get(name)
    if not data or not cache.delete(name) or data.get("purpose") != purpose:
        raise PermissionDeniedError(NOT_NOW)
    return data


def message(purpose: str, lock: PhoneLock | None, value: str, *, app: str = "", account_id="", device_id="",
            public_key: str = "") -> bytes:
    """What the phone signs. It names the purpose, the app, the person, the phone and the lock, so a signature made
    for one thing can't be used for another."""
    parts = ["fos-phone-lock", purpose, lock.app if lock else app, str(lock.account_id if lock else account_id),
             str(lock.device_id if lock else device_id), str(lock.id) if lock else public_key, value]
    return "\n".join(parts).encode()


def _signature(value) -> bytes:
    try:
        return proof._b64(str(value or ""))
    except ValueError:
        return b""


def _check_signature(key: str, signature, data: bytes) -> bool:
    from .familyai import _verify

    raw = _signature(signature)
    return bool(raw) and _verify(key, raw, data)


# ---- rate limit and records -------------------------------------------------------------------------------------


def _meta(request) -> tuple[str | None, str]:
    from .services import _client_meta

    return _client_meta(request)


def _event(lock, kind: str, request, success: bool, **details) -> None:
    ip, ua = _meta(request)
    AuthenticationEvent.objects.create(account=lock.account, event_type=kind, success=success, device=lock.device,
                                       ip_address=ip, user_agent=ua, details={"lock": str(lock.id), **details})


def _refuse_if_blocked(lock, request) -> None:
    """Five wrong or unsigned tries in 15 minutes (since the last good one) pause the lock for this phone. The
    password still works, and wrong tries here never count against the password."""
    since = timezone.now() - FAILURE_WINDOW
    last_good = AuthenticationEvent.objects.filter(
        account=lock.account, device=lock.device, event_type__in=["phone_lock_signin", "phone_lock_unlock"],
        created_at__gte=since).order_by("-created_at").first()
    if last_good is not None:
        since = last_good.created_at
    failed = AuthenticationEvent.objects.filter(account=lock.account, device=lock.device,
                                                event_type="phone_lock_failed", created_at__gte=since).count()
    if failed >= MAX_FAILURES:
        raise TooManyAttemptsError("Too many tries. Use your password, or try again later.",
                                   details={"retry_after_minutes": int(FAILURE_WINDOW.total_seconds() // 60)})


def _fail(lock, request, why: str):
    _event(lock, "phone_lock_failed", request, False, why=why)
    raise PermissionDeniedError(NOT_NOW)


# ---- is this lock still good? -----------------------------------------------------------------------------------


def _gone() -> PermissionDeniedError:
    """Tells the app to forget its copy of the lock."""
    return PermissionDeniedError(REFUSED, details={"forget": True})


def _must_be_usable(lock: PhoneLock, request) -> None:
    """Every rule that ends or pauses a lock. Raises; the password is the way in."""
    account, device = lock.account, lock.device
    if lock.revoked_at is not None or not account.is_active or account.must_change_password:
        raise _gone()
    if device.status != RegisteredDevice.Status.AUTHORISED:
        end_for_device(device, "phone no longer approved")
        raise _gone()
    if not hmac.compare_digest(lock.password_stamp, stamp(account)):
        revoke([lock], "password changed")
        raise _gone()
    if timezone.now() - lock.password_proved_at > datetime.timedelta(days=max_days()):
        raise _gone()
    _refuse_if_blocked(lock, request)


def _lock_for_phone(lock_id, device_fingerprint: str) -> PhoneLock:
    """The lock a phone names, only when it also knows the phone's own private number. Anything else gets one answer."""
    from .models import hash_token

    try:
        lock = PhoneLock.objects.select_related("account", "account__person", "device").filter(id=lock_id).first()
    except (ValueError, TypeError):
        lock = None
    fp = (device_fingerprint or "").strip()
    if lock is None or not fp or not hmac.compare_digest(lock.device.device_fingerprint_hash, hash_token(fp)):
        raise PermissionDeniedError(REFUSED, details={"forget": True})
    return lock


# ---- turning it on and off ---------------------------------------------------------------------------------------


def _session(request) -> AuthSession:
    session = getattr(request, "auth_session", None)
    if session is None or session.surface not in APPS or session.device_id is None:
        raise PermissionDeniedError("This isn't available here.")
    return session


def _confirmed_password(request, session, password: str, otp_code: str) -> None:
    """The password again (and the authenticator code when two-step is on). Wrong tries count against the password
    like any other, so this can't be used to guess it."""
    from django.contrib.auth import authenticate

    from . import services

    account = session.account
    ip, ua = _meta(request)
    services._refuse_if_locked_out(username=account.username, ip=ip, ua=ua)
    if not password or authenticate(request, username=account.username, password=password) is None:
        AuthenticationEvent.objects.create(account=None, event_type="login_failed", success=False, ip_address=ip,
                                           user_agent=ua, details={"username": account.username})
        raise PermissionDeniedError("Password is incorrect.")
    authenticator = services._confirmed_totp(account)
    if authenticator is not None:
        if not (otp_code or "").strip():
            raise MfaRequiredError("Enter the code from your authenticator app or a recovery code.")
        if services._verify_second_factor(account=account, authenticator=authenticator, code=otp_code) is None:
            AuthenticationEvent.objects.create(account=account, event_type="mfa_failed", success=False,
                                               ip_address=ip, user_agent=ua, details={"username": account.username})
            raise PermissionDeniedError("Invalid authenticator or recovery code.")


def _new_key(public_key: str) -> str:
    key = proof.parse_public_key(public_key)
    if not key.startswith("p256:"):
        raise ValidationPlatformError("This phone's lock can't be used.")
    return key


def start_enrol(*, request, password: str, public_key: str, otp_code: str = "") -> dict:
    """The password (and code) first; only then does the phone get a challenge to sign with the new key. The reply says
    exactly what to sign."""
    session = _session(request)
    if session.device.status != RegisteredDevice.Status.AUTHORISED:
        raise PermissionDeniedError("This isn't available here.")
    key = _new_key(public_key)
    _confirmed_password(request, session, password, otp_code)
    out = _issue("enrol", session=str(session.id), account=str(session.account_id), device=str(session.device_id),
                 app=session.surface, key=key)
    out["message"] = message("enrol", None, out["challenge"], app=session.surface, account_id=session.account_id,
                             device_id=session.device_id, public_key=key).decode()
    return out


def enable(*, request, challenge_id: str, public_key: str, signature: str, protection: str = "") -> PhoneLock:
    session = _session(request)
    data = _take(challenge_id, "enrol")
    if data["session"] != str(session.id) or data["account"] != str(session.account_id):
        raise PermissionDeniedError(NOT_NOW)
    key = _new_key(public_key)
    if data["key"] != key:
        raise PermissionDeniedError(NOT_NOW)
    signed = message("enrol", None, data["value"], app=session.surface, account_id=session.account_id,
                     device_id=session.device_id, public_key=key)
    if not _check_signature(key, signature, signed):
        raise PermissionDeniedError(NOT_NOW)
    account, device = session.account, session.device
    ended = PhoneLock.objects.filter(device=device, app=session.surface, revoked_at__isnull=True)
    revoke(ended, "replaced")
    lock = PhoneLock.objects.create(
        account=account, device=device, app=session.surface, public_key=key,
        protection=protection if protection in PROTECTIONS else "", password_stamp=stamp(account))
    ip, ua = _meta(request)
    AuthenticationEvent.objects.create(account=account, event_type="phone_lock_on", success=True, device=device,
                                       session=session, ip_address=ip, user_agent=ua, details={"lock": str(lock.id)})
    record_audit(department="D13", action="auth.phone_lock_on",
                 summary=f"{account.username} turned on the phone's lock for {device.device_label}.", actor=account,
                 family_group=session.family_group, object_type="PhoneLock", object_id=str(lock.id), ip_address=ip,
                 request_id=getattr(request, "request_id", ""))
    _tell_on(account, device, session)
    return lock


def _tell_on(account, device, session) -> None:
    from apps.platform.notifications.models import Notification
    from apps.platform.notifications.services import create_notification

    create_notification(
        recipient=account, department="D13", tag=Notification.Tag.SECURITY, priority="high",
        title="Phone lock turned on",
        body=f"{device.device_label or 'Your phone'} can now sign you in with its own lock. "
             "If this wasn't you, change your password now.",
        locked_preview="Security update", source_object_type="AuthSession", source_object_id=str(session.id),
        app="circle" if getattr(account, "realm", "family") == "outside" else "family")


def disable(*, request) -> int:
    """Turning it off needs nothing: it only makes the account harder to open."""
    session = _session(request)
    ended = revoke(PhoneLock.objects.filter(device=session.device, app=session.surface), "turned off")
    if ended:
        ip, ua = _meta(request)
        record_audit(department="D13", action="auth.phone_lock_off",
                     summary=f"{session.account.username} turned off the phone's lock for {session.device.device_label}.",
                     actor=session.account, family_group=session.family_group, object_type="RegisteredDevice",
                     object_id=str(session.device_id), ip_address=ip, request_id=getattr(request, "request_id", ""))
    return ended


def current(session) -> PhoneLock | None:
    if session is None or session.device_id is None:
        return None
    return PhoneLock.objects.filter(device=session.device, app=session.surface, account=session.account,
                                    revoked_at__isnull=True).first()


def status(session) -> dict:
    lock = current(session)
    ok = False
    if lock is not None:
        ok = (hmac.compare_digest(lock.password_stamp, stamp(session.account))
              and timezone.now() - lock.password_proved_at <= datetime.timedelta(days=max_days()))
    return {"enabled": lock is not None, "usable": ok, "lock_id": str(lock.id) if lock else None,
            "since": lock.created_at if lock else None, "last_used_at": lock.last_used_at if lock else None,
            "password_needed_after_days": max_days()}


def for_device(device) -> dict | None:
    """What the device list says: turned on since, last used."""
    lock = device.phone_locks.filter(revoked_at__isnull=True).first()
    return None if lock is None else {"since": lock.created_at, "last_used_at": lock.last_used_at}


# ---- signing in --------------------------------------------------------------------------------------------------


def sign_in_challenge(*, request, lock_id, device_fingerprint: str) -> dict:
    lock = _lock_for_phone(lock_id, device_fingerprint)
    _must_be_usable(lock, request)
    from . import services

    out = _issue("signin", lock=str(lock.id))
    out["message"] = message("signin", lock, out["challenge"]).decode()
    # So the phone can ask for the code before it shows the lock prompt, not after.
    out["needs_code"] = services._confirmed_totp(lock.account) is not None
    return out


def sign_in(*, request, challenge_id: str, signature: str, device_fingerprint: str, proof_key: str,
            device_label: str = "", otp_code: str = "", family_group_id=None, surface: str = "") -> tuple[AuthSession, str]:
    from . import services

    data = _take(challenge_id, "signin")
    lock = _lock_for_phone(data["lock"], device_fingerprint)
    _must_be_usable(lock, request)
    if surface != lock.app:  # an outsider lock never opens the family app, nor the other way round
        _fail(lock, request, "other app")
    if not _check_signature(lock.public_key, signature, message("signin", lock, data["value"])):
        _fail(lock, request, "bad signature")
    account = lock.account
    if not proof_key and proof.required():
        raise ValidationPlatformError("Update the app to sign in.")
    proof_key = proof.parse_public_key(proof_key) if proof_key else ""
    methods = ["phone_lock"]
    authenticator = services._confirmed_totp(account)
    if authenticator is not None:  # two-step is never weaker than with the password
        if not (otp_code or "").strip():
            raise MfaRequiredError("Enter the code from your authenticator app or a recovery code.")
        second = services._verify_second_factor(account=account, authenticator=authenticator, code=otp_code)
        if second is None:
            _fail(lock, request, "bad code")
        methods.append(second)
    from apps.surfaces.sessions import resolve_surface

    ip, ua = _meta(request)
    session, token = services.open_session(
        request=request, account=account, methods=methods, device_fingerprint=device_fingerprint,
        device_label=device_label, family_group_id=family_group_id, surface=resolve_surface(account=account, requested=surface),
        proof_key=proof_key, ip=ip, ua=ua, how="phone_lock")
    lock.last_used_at = timezone.now()
    lock.save(update_fields=["last_used_at", "updated_at"])
    _event(lock, "phone_lock_signin", request, True, session=str(session.id))
    return session, token


# ---- unlocking a quiet session -----------------------------------------------------------------------------------


def unlock_challenge(*, request) -> dict:
    session = _session(request)
    lock = current(session)
    if lock is None:
        raise _gone()
    _must_be_usable(lock, request)
    out = _issue("unlock", lock=str(lock.id), session=str(session.id))
    out["message"] = message("unlock", lock, out["challenge"]).decode()
    return out


def unlock(*, request, challenge_id: str, signature: str) -> AuthSession:
    session = _session(request)
    data = _take(challenge_id, "unlock")
    lock = current(session)
    if lock is None or data["lock"] != str(lock.id) or data["session"] != str(session.id):
        raise PermissionDeniedError(NOT_NOW)
    _must_be_usable(lock, request)
    if not _check_signature(lock.public_key, signature, message("unlock", lock, data["value"])):
        _fail(lock, request, "bad signature")
    session.unlock_after_reauth()  # no step-up and no password time: the sensitive acts still ask for the password
    lock.last_used_at = timezone.now()
    lock.save(update_fields=["last_used_at", "updated_at"])
    _event(lock, "phone_lock_unlock", request, True, session=str(session.id))
    return session
