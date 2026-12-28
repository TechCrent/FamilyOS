from __future__ import annotations

import datetime
import secrets

from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.common import crypto
from apps.platform.common.exceptions import (
    DevicePendingError,
    MfaRequiredError,
    PermissionDeniedError,
    TooManyAttemptsError,
    ValidationPlatformError,
)
from apps.departments.families.models import FamilyMembership

from apps.platform.identity.models import clean_password
from apps.surfaces.sessions import resolve_surface

from . import device_names, totp
from .models import (
    AuthenticationEvent,
    AuthSession,
    EnrolmentReveal,
    MfaRecoveryCode,
    RegisteredDevice,
    TotpAuthenticator,
    hash_token,
)

RECOVERY_CODE_COUNT = 10
# Associated data for authenticator seeds (apps.platform.common.crypto); registered in apps.py.
TOTP_PURPOSE = "authn.totp_seed"
ENROLMENT_PURPOSE = "authn.enrolment_password"
_EASY_WORDS = (
    "amber", "brook", "cedar", "daisy", "elm", "fern", "glen", "harbor",
    "ivory", "kite", "lake", "maple", "north", "oak", "pearl", "quartz",
    "river", "stone", "tide", "umber", "violet", "willow", "yarn", "zephyr",
)
_HANDOFF_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"


def _client_meta(request) -> tuple[str | None, str]:
    from apps.platform.common.net import client_ip

    ip = client_ip(request)
    ua = request.META.get("HTTP_USER_AGENT", "")[:512]
    return ip, ua


def login_with_password(
    *,
    request,
    username: str,
    password: str,
    device_label: str = "",
    device_fingerprint: str = "",
    family_group_id: str | None = None,
    otp_code: str = "",
    surface: str | None = None,
    proof_key: str = "",
) -> tuple[AuthSession, str]:
    """Sign in. In order (D13 §4-§5):

    1. Refuse while the username is locked out after repeated failures.
    2. Check the password.
    3. Require a device identifier, accounts are used only from registered,
       authorised devices.
    4. If the account has an authenticator, require its code (or a recovery code).
    5. Check the device: the console approves every member's phone before it
       is used, the first one included. The console's own first computer is
       trusted, and its later ones need an authenticator code or approval from
       a console that is already signed in.
    """
    username = (username or "").strip()
    if not password:
        raise ValidationPlatformError("A password credential is mandatory before account sign-in.")

    ip, ua = _client_meta(request)
    _refuse_if_locked_out(username=username, ip=ip, ua=ua)
    account = authenticate(request, username=username, password=password)
    if account is None or not account.is_active:
        AuthenticationEvent.objects.create(
            account=None,
            event_type="login_failed",
            success=False,
            ip_address=ip,
            user_agent=ua,
            details={"username": username},
        )
        from .signin_alerts import after_failure

        after_failure(username=username)
        raise PermissionDeniedError("Invalid username or password.")

    if not (device_fingerprint or "").strip():
        raise ValidationPlatformError(
            "A device identifier is required. Accounts can only be used from registered devices."
        )
    # Every session is tied to a key on its device (§3b); older apps without one must update.
    from . import proof

    if proof_key:
        proof_key = proof.parse_public_key(proof_key)
    elif proof.required():
        raise ValidationPlatformError("Update the app to sign in.")

    try:
        session_surface = resolve_surface(account=account, requested=surface)
    except PermissionDeniedError:
        AuthenticationEvent.objects.create(
            account=account,
            event_type="surface_refused",
            success=False,
            ip_address=ip,
            user_agent=ua,
            details={"username": username, "surface": surface},
        )
        raise

    methods = ["password"]
    authenticator = _confirmed_totp(account)
    if authenticator is not None:
        if not (otp_code or "").strip():
            raise MfaRequiredError("Enter the code from your authenticator app or a recovery code.")
        method = _verify_second_factor(account=account, authenticator=authenticator, code=otp_code)
        if method is None:
            AuthenticationEvent.objects.create(
                account=account,
                event_type="mfa_failed",
                success=False,
                ip_address=ip,
                user_agent=ua,
                details={"username": username},
            )
            from .signin_alerts import after_failure

            after_failure(username=username)
            raise PermissionDeniedError("Invalid authenticator or recovery code.")
        methods.append(method)

    return open_session(
        request=request, account=account, methods=methods, device_fingerprint=device_fingerprint,
        device_label=device_label, family_group_id=family_group_id, surface=session_surface,
        proof_key=proof_key, ip=ip, ua=ua,
    )


def open_session(
    *, request, account, methods: list[str], device_fingerprint: str, device_label: str, family_group_id,
    surface: str, proof_key: str, ip, ua: str, how: str = "password",
) -> tuple[AuthSession, str]:
    """The part of a sign-in after the person has proved who they are, whichever way (password or phone lock):
    the device check, the family, the session, and the records and notices that follow."""
    device = _trust_device(
        request=request,
        account=account,
        fingerprint=device_fingerprint,
        label=device_label,
        second_factor_used=len(methods) > 1,
        ip=ip,
        ua=ua,
    )
    if how == "password":
        from . import phone_lock

        phone_lock.password_proved(account, device)

    family_group = None
    if family_group_id:
        membership = FamilyMembership.objects.filter(
            person=account.person,
            family_group_id=family_group_id,
            status=FamilyMembership.MembershipStatus.ACTIVE,
            is_archived=False,
        ).select_related("family_group").first()
        if membership is None:
            raise PermissionDeniedError("No active membership in the requested family group.")
        family_group = membership.family_group
    else:
        # Convenience: if the account has exactly one active membership, bind it.
        # Multiple memberships still require explicit family_group_id / client selection.
        sole = list(
            FamilyMembership.objects.filter(
                person=account.person,
                status=FamilyMembership.MembershipStatus.ACTIVE,
                is_archived=False,
            ).select_related("family_group")[:2]
        )
        if len(sole) == 1:
            family_group = sole[0].family_group
        elif getattr(account, "realm", "family") == "outside":
            # A Family Circle account isn't a family member: it works in the family its Circle
            # profile belongs to.
            profile = getattr(account, "circle_profile", None)
            family_group = profile.family_group if profile is not None else None

    session, raw_token = AuthSession.issue(
        account=account,
        device=device,
        family_group=family_group,
        user_agent=ua,
        ip_address=ip,
        auth_methods=methods,
        surface=surface,
        proof_key=proof_key,
    )
    AuthenticationEvent.objects.create(
        account=account,
        event_type="login_success",
        success=True,
        device=device,
        session=session,
        ip_address=ip,
        user_agent=ua,
        details={} if how == "password" else {"how": how},
    )
    # The console's Circle directory shows when each person last signed in.
    type(account).objects.filter(pk=account.pk).update(last_login=session.created_at)
    account.last_login = session.created_at
    record_audit(
        department="D13",
        action="auth.login" if how == "password" else f"auth.login_{how}",
        summary=f"User {account.username} signed in." if how == "password" else f"User {account.username} signed in with the phone's lock.",
        actor=account,
        family_group=family_group,
        object_type="AuthSession",
        object_id=str(session.id),
        request_id=getattr(request, "request_id", ""),
        ip_address=ip,
    )
    # Tell the person about a sign-in from a device or network their account hasn't used (R2).
    from .signin_alerts import after_login

    after_login(account=account, session=session, device=device, ip=ip)
    # Adults must turn on two-step sign-in; the first sign-in without it starts their deadline.
    from . import two_step

    two_step.ensure_deadline(account)
    return session, raw_token


def reauthenticate(*, request, password: str) -> AuthSession:
    session = getattr(request, "auth_session", None)
    if session is None:
        raise PermissionDeniedError("No active session to unlock.")
    if not password:
        raise ValidationPlatformError("Password is required to unlock the session.")
    account = authenticate(request, username=session.account.username, password=password)
    ip, ua = _client_meta(request)
    if account is None or account.id != session.account_id:
        AuthenticationEvent.objects.create(
            account=session.account,
            event_type="reauth_failed",
            success=False,
            session=session,
            ip_address=ip,
            user_agent=ua,
        )
        raise PermissionDeniedError("Reauthentication failed.")
    session.unlock_after_reauth()
    from . import phone_lock

    phone_lock.password_proved(account, session.device)
    if session.surface == AuthSession.Surface.FAMILYAI:  # the password fallback for the phone's lock (C79)
        session.step_up_at = timezone.now()
        session.save(update_fields=["step_up_at", "updated_at"])
    account.last_reauth_at = timezone.now()
    account.save(update_fields=["last_reauth_at"])
    AuthenticationEvent.objects.create(
        account=account,
        event_type="reauth_success",
        success=True,
        session=session,
        ip_address=ip,
        user_agent=ua,
    )
    record_audit(
        department="D13",
        action="auth.reauthenticate",
        summary=f"User {account.username} unlocked idle session.",
        actor=account,
        family_group=session.family_group,
        object_type="AuthSession",
        object_id=str(session.id),
        request_id=getattr(request, "request_id", ""),
        ip_address=ip,
    )
    return session


def logout(*, request) -> None:
    session = getattr(request, "auth_session", None)
    if session is None:
        return
    session.revoke()
    if session.surface == AuthSession.Surface.FAMILY_WEB and session.device_id:
        from apps.platform.family_web import push as web_push

        web_push.switch_off(device=session.device)
    # Searches are forgotten on sign-out.
    from apps.platform.search.services import clear_history

    clear_history(account=session.account)
    AuthenticationEvent.objects.create(
        account=session.account,
        event_type="logout",
        success=True,
        session=session,
        ip_address=_client_meta(request)[0],
        user_agent=request.META.get("HTTP_USER_AGENT", "")[:512],
    )


def list_devices(*, account, realm: str | None = None) -> list[RegisteredDevice]:
    if realm and getattr(account, "realm", "family") != realm:
        raise PermissionDeniedError("That device list is for a different sign-in.")
    return list(
        RegisteredDevice.objects.filter(account=account).order_by("-last_seen_at", "-created_at")
    )


def revoke_device(*, account, device_id, reason: str = "", password: str = "", request=None) -> RegisteredDevice:
    """Revoke a device.

    A person can revoke their own already-authorised phone. Revoking someone
    else's phone is the console holder's office, from their own authorised
    device, with their own password.
    """
    try:
        device = RegisteredDevice.objects.get(id=device_id)
    except RegisteredDevice.DoesNotExist as exc:
        raise ValidationPlatformError("Device not found.") from exc
    owner = device.account
    if owner.id != account.id:
        if not getattr(account, "is_console_holder", False):
            raise ValidationPlatformError("Device not found.")
        _require_authorised_session(request)
        _require_password(account, password, request)
    elif getattr(account, "is_console_holder", False):
        # The console's own devices too: an open console page can't lock it out.
        _require_password(account, password, request)
    if device.status == RegisteredDevice.Status.REVOKED:
        return device
    if owner.id != account.id:
        from .console_security import guard_device_revoke

        guard_device_revoke(account, device)
    was_waiting = device.status == RegisteredDevice.Status.PENDING
    device.revoke(reason=reason or "Revoked by account holder.")
    from . import phone_lock

    phone_lock.end_for_device(device, "phone removed")
    if was_waiting and owner.id != account.id:
        _tell_owner_decision(device, False, account)
    elif owner.id != account.id:
        _tell_owner_revoked(device, account, reason)
    for bound_session in AuthSession.objects.filter(
        account=owner, device=device, is_active=True
    ):
        bound_session.revoke()
    AuthenticationEvent.objects.create(
        account=owner,
        event_type="device_revoked",
        success=True,
        device=device,
        details={"reason": device.revoke_reason, "by": account.username},
    )
    record_audit(
        department="D13",
        action="auth.device_revoke",
        summary=f"User {account.username} revoked device {device.device_label}.",
        actor=account,
        object_type="RegisteredDevice",
        object_id=str(device.id),
    )
    from .signals import device_revoked

    device_revoked.send(sender=RegisteredDevice, account=owner, device=device)
    return device

MAX_PENDING_DEVICES = 3

# ---- Failed-login protection (D13 §4.2) ----------------------------------------


def _lockout_window() -> datetime.timedelta:
    return datetime.timedelta(minutes=getattr(settings, "LOGIN_LOCKOUT_MINUTES", 15))


def is_locked_out(username: str, *, ip: str | None = None, limit: int | None = None) -> bool:
    """True while too many failed attempts on this username fall inside the window since the last clearing.
    `ip` counts only the tries from that address; `limit` replaces the usual number."""
    limit = limit or getattr(settings, "LOGIN_MAX_FAILURES", 5)
    since = timezone.now() - _lockout_window()
    cleared = AuthenticationEvent.objects.filter(
        event_type="lockout_cleared", created_at__gte=since, details__username=username
    ).order_by("-created_at").first()
    if cleared is not None:
        since = cleared.created_at
    failures = AuthenticationEvent.objects.filter(
        event_type__in=["login_failed", "mfa_failed"], created_at__gte=since, details__username=username,
    )
    if ip:
        failures = failures.filter(ip_address=ip)
    return failures.count() >= limit


def _refuse_if_locked_out(*, username: str, ip, ua) -> None:
    """After too many failed attempts on a username within the window, refuse
    further attempts until the window passes. Applies whether or not the next
    password is right, so it can't be used to test passwords. The console can clear a
    lockout; failures before that no longer count."""
    if is_locked_out(username):
        AuthenticationEvent.objects.create(
            account=None,
            event_type="login_locked_out",
            success=False,
            ip_address=ip,
            user_agent=ua,
            details={"username": username},
        )
        raise TooManyAttemptsError(
            "Too many failed sign-in attempts. Try again later.",
            details={"retry_after_minutes": int(_lockout_window().total_seconds() // 60)},
        )


# ---- Devices (D13 §5) ------------------------------------------------------------


def console_must_approve(account) -> bool:
    """The console approves every phone, the first included and whatever codes were given.
    The console's own account is the exception, or nobody could ever sign in to approve anything; so is a family
    with no active console, which has nobody to ask."""
    from apps.platform.identity.models import UserAccount

    if account.is_console_holder:
        return False
    return UserAccount.objects.filter(is_console_holder=True, is_active=True).exclude(id=account.id).exists()


def _trust_device(*, request, account, fingerprint, label, second_factor_used, ip, ua):
    from .one_app import refuse_other_app, remember_phone

    phone = refuse_other_app(request, account)
    console_decides = console_must_approve(account)
    fingerprint_hash = hash_token(fingerprint.strip())
    device = RegisteredDevice.objects.filter(
        account=account, device_fingerprint_hash=fingerprint_hash
    ).first()
    if device is not None and device.web_links.exists():
        # A browser approved for the web version is not an approved phone (ADR 0007).
        raise PermissionDeniedError("This device can't be used to sign in here.")
    created = device is None
    if device is None and RegisteredDevice.objects.filter(account=account, status=RegisteredDevice.Status.PENDING).count() \
            >= MAX_PENDING_DEVICES:
        # Someone with the password can't fill the console's queue and inbox.
        raise PermissionDeniedError(f"{MAX_PENDING_DEVICES} phones are already waiting for approval on this account. "
                                    "Ask the family administrator to approve or refuse them first.")
    if device is None:
        has_trusted_device = RegisteredDevice.objects.filter(
            account=account,
            status__in=[RegisteredDevice.Status.AUTHORISED, RegisteredDevice.Status.REVOKED],
        ).exists()
        device = RegisteredDevice.objects.create(
            account=account,
            device_fingerprint_hash=fingerprint_hash,
            device_label=device_names.from_request(request) or (label or "").strip() or "Unnamed device",
            platform=request.META.get("HTTP_X_DEVICE_PLATFORM", ""),
            status=RegisteredDevice.Status.PENDING,
        )
        AuthenticationEvent.objects.create(
            account=account,
            event_type="device_registered",
            success=True,
            device=device,
            ip_address=ip,
            user_agent=ua,
        )
        if not has_trusted_device and not console_decides:
            # Bootstrap: the console's very first device is trusted on its
            # first password sign-in, or nobody could ever sign in.
            device.mark_authorised(method="first_device")
            _audit_device(account, device, "authorised", "first device of the account")
    elif not device.platform and request.META.get("HTTP_X_DEVICE_PLATFORM"):
        # Devices registered before apps sent their platform get it once;
        # after that it never changes (D12 design §11a: it is a claim).
        device.platform = request.META["HTTP_X_DEVICE_PLATFORM"][:64]
        device.save(update_fields=["platform", "updated_at"])

    device_names.refresh(device, request)
    remember_phone(device, phone)
    if device.status == RegisteredDevice.Status.REVOKED:
        AuthenticationEvent.objects.create(
            account=account,
            event_type="login_revoked_device",
            success=False,
            device=device,
            ip_address=ip,
            user_agent=ua,
        )
        raise PermissionDeniedError(
            "This device has been revoked. The console holder has to approve it again."
        )
    if device.status == RegisteredDevice.Status.SUSPENDED:
        raise PermissionDeniedError("This device is suspended.")
    if device.status == RegisteredDevice.Status.PENDING:
        if second_factor_used and not console_decides:
            device.mark_authorised(method="totp")
            _audit_device(account, device, "authorised", "authenticator code at sign-in")
        else:
            AuthenticationEvent.objects.create(
                account=account,
                event_type="login_device_pending",
                success=False,
                device=device,
                ip_address=ip,
                user_agent=ua,
            )
            if created:
                # Announced once, however often the person tries again.
                _tell_console_new_device(account, device)
            raise DevicePendingError(
                "This is a new device. The console holder has to approve it.",
                details={"device_id": str(device.id)},
            )

    device.last_seen_at = timezone.now()
    device.save(update_fields=["last_seen_at", "updated_at"])
    return device


def _person_name(account) -> str:
    person = getattr(account, "person", None)
    return (person.display_name if person is not None else "") or account.username


def _tell_console_new_device(account, device):
    """The console holder hears about every phone waiting for approval."""
    from apps.platform.identity.models import UserAccount
    from apps.platform.notifications.services import create_notification

    from .one_app import earlier_install

    who = _person_name(account)
    same = " Same phone, reinstalled." if earlier_install(device) is not None else ""
    for holder in UserAccount.objects.filter(is_console_holder=True, is_active=True).exclude(id=account.id):
        create_notification(recipient=holder, department="D13", title=f"{who}'s new phone is waiting for approval",
                            body=f"{device.device_label or 'A new device'}.{same} Approve it under Security, Devices.",
                            locked_preview="A phone is waiting for approval", source_object_type="RegisteredDevice",
                            source_object_id=str(device.id), tag="security",
                            app="circle" if getattr(account, "realm", "family") == "outside" else "family")


def _tell_owner_revoked(device, by, reason: str):
    """The person hears that one of their approved phones was signed out and why."""
    from apps.platform.notifications.services import create_notification
    from apps.surfaces.console import actor_label

    name = device.device_label or "One of your phones"
    body = f"{name}, by {actor_label(by)}." + (f" Reason: {reason.strip()}" if (reason or "").strip() else "")
    create_notification(recipient=device.account, department="D13", title="A phone was signed out of your account", body=body,
                        locked_preview="About your phone", source_object_type="RegisteredDevice", source_object_id=str(device.id),
                        tag="security")


def _tell_owner_decision(device, approved: bool, by):
    """The person hears that their phone was approved, or not (§2). The console's "waiting"
    notices about it are settled at the same time, so they don't stay unread."""
    from apps.platform.notifications.models import Notification
    from apps.platform.notifications.services import create_notification
    from apps.surfaces.console import actor_label

    Notification.objects.filter(
        source_object_type="RegisteredDevice", source_object_id=str(device.id), read_at__isnull=True,
        recipient__is_console_holder=True,
    ).update(status=Notification.Status.READ, read_at=timezone.now())

    name = device.device_label or "Your new phone"
    title = "Your new phone was approved" if approved else "Your new phone wasn't approved"
    body = f"{name}, by {actor_label(by)}." + (" You can sign in on it now." if approved else "")
    create_notification(recipient=device.account, department="D13", title=title, body=body, locked_preview="About your phone",
                        source_object_type="RegisteredDevice", source_object_id=str(device.id), tag="security")


def device_status(*, device_id, fingerprint) -> str:
    """Whether a phone waiting for approval has been approved (§2). It takes the phone's own private
    number and the id the server gave it at sign-in; anything else answers "unknown", so it can't
    be used to ask about another phone or person."""
    import uuid

    try:
        uid = uuid.UUID(str(device_id))
    except ValueError:
        return "unknown"
    if not fingerprint or not str(fingerprint).strip():
        return "unknown"
    device = RegisteredDevice.objects.filter(id=uid, device_fingerprint_hash=hash_token(str(fingerprint).strip())).first()
    if device is None:
        return "unknown"
    return {RegisteredDevice.Status.AUTHORISED: "approved", RegisteredDevice.Status.PENDING: "waiting"}.get(device.status, "refused")


def _audit_device(account, device, verb, how):
    record_audit(
        department="D13",
        action=f"auth.device_{verb}",
        summary=f"Device {device.device_label} {verb} for {account.username} ({how}).",
        actor=account,
        object_type="RegisteredDevice",
        object_id=str(device.id),
    )


def _require_password(account, password, request=None):
    session = getattr(request, "auth_session", None)
    if session is not None and session.surface == AuthSession.Surface.FAMILY_WEB:
        # People on the web have no password there: a recent passkey check stands in for it (ADR 0007).
        from apps.platform.family_web.actions import require_fresh

        return require_fresh(session)
    if not password or authenticate(request, username=account.username, password=password) is None:
        raise PermissionDeniedError("Password is incorrect.")


def _require_authorised_session(request):
    current = getattr(request, "auth_session", None)
    if (
        current is None
        or current.device is None
        or current.device.status != RegisteredDevice.Status.AUTHORISED
    ):
        raise PermissionDeniedError("Use a device the console already trusts.")
    return current


def authorise_device(*, request, account, device_id, password: str, replace_old: bool = False) -> RegisteredDevice:
    """The console holder approves a phone or computer, with their own password,
    from their own authorised device.

    Nobody approves their own pending device, with one exception: the console holder may approve a new device of the console account
    from a *different*, already-authorised console session. Otherwise a new computer
    could never reach the console without an authenticator app.
    """
    current = _require_authorised_session(request)
    _require_password(account, password, request)
    try:
        device = RegisteredDevice.objects.get(id=device_id)
    except RegisteredDevice.DoesNotExist as exc:
        raise ValidationPlatformError("Device not found.") from exc
    if not getattr(account, "is_console_holder", False):
        raise PermissionDeniedError("Only the console holder can approve a phone.")
    own = device.account_id == account.id
    if own:
        here = getattr(current, "device", None)
        if here is None or here.id == device.id or here.status != RegisteredDevice.Status.AUTHORISED:
            raise PermissionDeniedError("Approve a new console device from another console that's already signed in.")
    if device.status == RegisteredDevice.Status.AUTHORISED:
        return device
    if device.web_links.exists():
        raise ValidationPlatformError("Approve a browser with the six-digit number on its screen, under Web version.")
    old = None
    if replace_old:
        from .one_app import earlier_install

        old = earlier_install(device)
        if old is not None and getattr(current, "device_id", None) == old.id:
            old = None  # never retire the phone this approval is being made from
    device.mark_authorised(method="approved_by_own_console" if own else "approved_by_console")
    if old is not None:
        _retire_replaced(old, device, account)
    AuthenticationEvent.objects.create(
        account=device.account,
        event_type="device_authorised",
        success=True,
        device=device,
        session=current,
        details={"approved_by": account.username, "own_device": own},
    )
    _audit_device(
        device.account,
        device,
        "authorised",
        f"approved by console holder {account.username}" + (" from another signed-in console" if own else ""),
    )
    if not own:
        _tell_owner_decision(device, True, account)
    return device


def _retire_replaced(old, new, by) -> None:
    """The phone was reinstalled: the old entry goes, its sessions and phone lock end. Nothing else is tied to an
    install: the vault keys, push address and phone lock belong to the app on the phone and are made again by the new
    install, which is why nothing is copied across."""
    from . import phone_lock

    old.revoke(reason="Replaced by the same phone, reinstalled.")
    phone_lock.end_for_device(old, "phone reinstalled")
    for session in AuthSession.objects.filter(account=old.account, device=old, is_active=True):
        session.revoke()
    AuthenticationEvent.objects.create(
        account=old.account, event_type="device_revoked", success=True, device=old,
        details={"reason": old.revoke_reason, "by": by.username, "replaced_by": str(new.id)},
    )
    _audit_device(old.account, old, "revoked", f"replaced by the same phone reinstalled, approved by {by.username}")


# ---- Multi-factor authentication (D13 §4.3) -------------------------------------


def _confirmed_totp(account):
    authenticator = TotpAuthenticator.objects.filter(account=account).first()
    return authenticator if authenticator and authenticator.is_confirmed else None


def _verify_second_factor(*, account, authenticator, code: str) -> str | None:
    """Return "totp" or "recovery_code" if the code is valid, else None."""
    secret = crypto.decrypt(authenticator.secret_encrypted, TOTP_PURPOSE)
    step = totp.verify(secret, code, last_used_step=authenticator.last_used_step)
    if step is not None:
        # Conditional update so two simultaneous requests can't both use it.
        updated = TotpAuthenticator.objects.filter(
            id=authenticator.id, last_used_step__lt=step
        ).update(last_used_step=step)
        return "totp" if updated else None
    normalised = (code or "").strip().replace("-", "").replace(" ", "").lower()
    if not normalised:
        return None
    used = MfaRecoveryCode.objects.filter(
        account=account, code_hash=hash_token(normalised), used_at__isnull=True
    ).update(used_at=timezone.now())
    if used:
        record_audit(
            department="D13",
            action="auth.mfa_recovery_code_used",
            summary=f"{account.username} signed in with a recovery code.",
            actor=account,
            object_type="UserAccount",
            object_id=str(account.id),
        )
        return "recovery_code"
    return None


def mfa_status(*, account) -> dict:
    from .two_step import applies, must_set_up_now

    authenticator = TotpAuthenticator.objects.filter(account=account).first()
    return {
        # Past their deadline: until it's on, nothing else opens.
        "blocking": must_set_up_now(account),
        # Whether this person must have it (adults in the family); under-18s and Circle may choose.
        "required": applies(account),
        "totp_enabled": bool(authenticator and authenticator.is_confirmed),
        "totp_pending_confirmation": bool(authenticator and not authenticator.is_confirmed),
        "recovery_codes_remaining": MfaRecoveryCode.objects.filter(
            account=account, used_at__isnull=True
        ).count(),
    }


def start_totp_setup(*, request, account, password: str) -> dict:
    """Begin authenticator setup. Returns the secret and the otpauth:// link for
    a QR code. Nothing changes at sign-in until the setup is confirmed."""
    _require_password(account, password, request)
    if _confirmed_totp(account) is not None:
        raise ValidationPlatformError("An authenticator is already set up. Turn it off first.")
    secret = totp.new_secret()
    TotpAuthenticator.objects.update_or_create(
        account=account,
        defaults={
            "secret_encrypted": crypto.encrypt(secret, TOTP_PURPOSE),
            "confirmed_at": None,
            "last_used_step": 0,
        },
    )
    return {
        "secret": secret,
        "otpauth_uri": totp.provisioning_uri(secret, account_name=account.username),
    }


def _new_recovery_codes(account) -> list[str]:
    MfaRecoveryCode.objects.filter(account=account).delete()
    codes = []
    for _ in range(RECOVERY_CODE_COUNT):
        raw = secrets.token_hex(5)  # 10 hex characters
        codes.append(f"{raw[:5]}-{raw[5:]}")
        MfaRecoveryCode.objects.create(account=account, code_hash=hash_token(raw))
    return codes


@transaction.atomic
def confirm_totp_setup(*, account, code: str) -> list[str]:
    """Prove the authenticator works; turns MFA on. Returns recovery codes,
    shown once and stored only as hashes."""
    authenticator = TotpAuthenticator.objects.filter(account=account).first()
    if authenticator is None or authenticator.is_confirmed:
        raise ValidationPlatformError("There is no authenticator setup waiting for confirmation.")
    step = totp.verify(crypto.decrypt(authenticator.secret_encrypted, TOTP_PURPOSE), code)
    if step is None:
        raise ValidationPlatformError(
            "That code is not valid. Check the device clock and try again."
        )
    authenticator.confirmed_at = timezone.now()
    authenticator.last_used_step = step
    authenticator.save(update_fields=["confirmed_at", "last_used_step", "updated_at"])
    codes = _new_recovery_codes(account)
    record_audit(
        department="D13",
        action="auth.mfa_enabled",
        summary=f"{account.username} turned on authenticator sign-in.",
        actor=account,
        object_type="UserAccount",
        object_id=str(account.id),
    )
    from . import two_step

    two_step.turned_on(account)
    return codes


def _require_second_factor(account, code):
    authenticator = _confirmed_totp(account)
    if authenticator is None:
        raise ValidationPlatformError("No authenticator is set up.")
    if _verify_second_factor(account=account, authenticator=authenticator, code=code) is None:
        raise PermissionDeniedError("Invalid authenticator or recovery code.")


def step_up(*, request, password: str, code: str = "") -> AuthSession:
    """Re-prove identity for a sensitive operation (D12 design §5.5): the
    password, plus a second-factor code when MFA is on. Marks the session."""
    session = getattr(request, "auth_session", None)
    if session is None:
        raise PermissionDeniedError("No active session.")
    account = session.account
    ip, ua = _client_meta(request)
    try:
        _require_password(account, password, request)
        if _confirmed_totp(account) is not None:
            _require_second_factor(account, code)
    except (PermissionDeniedError, ValidationPlatformError):
        AuthenticationEvent.objects.create(
            account=account, event_type="step_up_failed", success=False, session=session,
            ip_address=ip, user_agent=ua,
        )
        # Guessing is limited (R1 review): too many wrong tries end the session, and the owner is told.
        window = timezone.now() - datetime.timedelta(minutes=getattr(settings, "LOGIN_LOCKOUT_MINUTES", 15))
        tries = AuthenticationEvent.objects.filter(session=session, event_type="step_up_failed", created_at__gte=window).count()
        if tries >= int(getattr(settings, "STEP_UP_MAX_FAILURES", 5)):
            session.revoke()
            from .signin_alerts import tell_step_up_lockout

            tell_step_up_lockout(account, session)
            raise PermissionDeniedError("Too many wrong tries. You've been signed out; sign in again.")
        raise
    session.step_up_at = timezone.now()
    session.save(update_fields=["step_up_at", "updated_at"])
    AuthenticationEvent.objects.create(
        account=account, event_type="step_up", success=True, session=session, ip_address=ip, user_agent=ua,
    )
    return session


@transaction.atomic
def disable_totp(*, request, account, password: str, code: str) -> None:
    _require_password(account, password, request)
    from . import two_step

    if two_step.applies(account):
        raise ValidationPlatformError("Two-step sign-in is required for every adult in the family, so it can't be turned off.")
    _require_second_factor(account, code)
    TotpAuthenticator.objects.filter(account=account).delete()
    MfaRecoveryCode.objects.filter(account=account).delete()
    record_audit(
        department="D13",
        action="auth.mfa_disabled",
        summary=f"{account.username} turned off authenticator sign-in.",
        actor=account,
        object_type="UserAccount",
        object_id=str(account.id),
    )


def regenerate_recovery_codes(*, request, account, password: str, code: str) -> list[str]:
    _require_password(account, password, request)
    _require_second_factor(account, code)
    codes = _new_recovery_codes(account)
    record_audit(
        department="D13",
        action="auth.mfa_recovery_codes_regenerated",
        summary=f"{account.username} replaced their recovery codes.",
        actor=account,
        object_type="UserAccount",
        object_id=str(account.id),
    )
    return codes


# ---- Password change (D13 §4.2) ---------------------------------------------------


@transaction.atomic
def change_password(*, request, account, current_password: str, new_password: str) -> int:
    """Change the password and sign out every other session. Returns how many
    other sessions were ended."""
    _require_password(account, current_password, request)
    new_password = clean_password(new_password)
    if clean_password(current_password) == new_password:
        raise ValidationPlatformError("The new password must be different.")
    try:
        validate_password(new_password, user=account)
    except DjangoValidationError as exc:
        raise ValidationPlatformError(" ".join(exc.messages)) from exc
    account.set_password(new_password)
    account.must_change_password = False
    account.save(update_fields=["password", "must_change_password"])
    from . import phone_lock

    phone_lock.end_for_account(account, "password changed")  # every phone asks for the new password once
    current = getattr(request, "auth_session", None)
    others = AuthSession.objects.filter(account=account, is_active=True)
    if current is not None:
        others = others.exclude(id=current.id)
    ended = 0
    for other in others:
        other.revoke()
        ended += 1
    AuthenticationEvent.objects.create(
        account=account,
        event_type="password_changed",
        success=True,
        session=current,
        details={"other_sessions_ended": ended},
    )
    record_audit(
        department="D13",
        action="auth.password_changed",
        summary=f"{account.username} changed their password.",
        actor=account,
        object_type="UserAccount",
        object_id=str(account.id),
        after={"other_sessions_ended": ended},
    )
    return ended


# ---- Sessions (D13 §6) -------------------------------------------------------------


def list_sessions(*, account):
    return (
        AuthSession.objects.filter(account=account, is_active=True)
        .select_related("device")
        .order_by("-last_activity_at")
    )


def end_other_sessions(*, account, password: str, request) -> int:
    """Sign out every other session of your own, with your password (old console sessions pile up)."""
    _require_password(account, password, request)
    current = getattr(request, "auth_session", None)
    others = AuthSession.objects.filter(account=account, is_active=True)
    if current is not None:
        others = others.exclude(id=current.id)
    ended = 0
    from . import phone_lock

    for session in others:
        session.revoke()
        phone_lock.end_for_sessions([session])
        ended += 1
    if ended:
        AuthenticationEvent.objects.create(account=account, event_type="session_revoked", success=True, session=current)
        record_audit(department="D13", action="auth.other_sessions_ended",
                     summary=f"{account.username} signed out {ended} other session{'' if ended == 1 else 's'}.",
                     actor=account, object_type="UserAccount", object_id=str(account.id))
    return ended


def revoke_session(*, account, session_id) -> AuthSession:
    """Remote logout of one of your own sessions."""
    try:
        session = AuthSession.objects.get(id=session_id, account=account)
    except AuthSession.DoesNotExist as exc:
        raise ValidationPlatformError("Session not found.") from exc
    if session.is_active:
        session.revoke()
        from . import phone_lock

        phone_lock.end_for_sessions([session])
        AuthenticationEvent.objects.create(
            account=account, event_type="session_revoked", success=True, session=session
        )
        record_audit(
            department="D13",
            action="auth.session_revoked",
            summary=f"{account.username} ended a session remotely.",
            actor=account,
            object_type="AuthSession",
            object_id=str(session.id),
        )
    return session


# ---- Console office -------------------------------------------------------------


def easy_password() -> str:
    """Three short words and a digit. Easy to type on a phone."""
    words = secrets.SystemRandom().sample(_EASY_WORDS, 3)
    return f"{words[0]}-{words[1]}-{words[2]}-{secrets.randbelow(10)}"


def easy_handoff() -> str:
    raw = "".join(secrets.choice(_HANDOFF_ALPHABET) for _ in range(8))
    return f"{raw[:4]}-{raw[4:]}"


def _require_console_holder(account):
    if not getattr(account, "is_console_holder", False) or not account.is_active:
        raise PermissionDeniedError("The console office only.")


def create_member_account(
    *,
    holder,
    username: str,
    legal_name: str,
    date_of_birth,
    realm: str = "family",
    family_group_id: str | None = None,
    person_id: str | None = None,
    confirm_duplicate: bool = False,
):
    """Create an account. The response path returns a handoff code, never the password.

    With person_id the account goes to someone already in the family: their recorded name and
    birth date are used, and nobody is added to the tree. Otherwise a new person is made, after a warning if the
    family already has someone like them.
    """
    from apps.departments.families.models import FamilyGroup
    from apps.departments.families.services import possible_duplicates

    from .usernames import is_taken
    from apps.platform.identity.models import Person, UserAccount

    _require_console_holder(holder)
    username = (username or "").strip()
    legal_name = (legal_name or "").strip()
    realm = (realm or "family").strip()
    date_of_birth = date_of_birth or None
    if person_id:
        if not username:
            raise ValidationPlatformError("A username is required.")
        if realm != "family":
            raise ValidationPlatformError("Someone in the family signs in with the family app.")
    elif not username or not legal_name or date_of_birth is None:
        raise ValidationPlatformError("Username, legal name, and date of birth are required.")
    if realm not in ("family", "outside"):
        raise ValidationPlatformError("Realm must be family or outside.")
    if isinstance(date_of_birth, str):
        try:
            date_of_birth = datetime.date.fromisoformat(date_of_birth)
        except ValueError as exc:
            raise ValidationPlatformError("Date of birth must be YYYY-MM-DD.") from exc
    if date_of_birth and date_of_birth > timezone.localdate():
        raise ValidationPlatformError("Date of birth cannot be in the future.")
    if is_taken(username):
        raise ValidationPlatformError("That username is already in use.")
    password = easy_password()
    handoff = easy_handoff()
    with transaction.atomic():
        family = None
        if family_group_id and realm == "family":
            try:
                family = FamilyGroup.objects.get(id=family_group_id)
            except (FamilyGroup.DoesNotExist, ValueError, DjangoValidationError) as exc:
                raise ValidationPlatformError("Family group not found.") from exc
        if person_id:
            person = _person_without_account(family, person_id, date_of_birth)
        else:
            alike = [] if family is None or confirm_duplicate else possible_duplicates(
                family, legal_name=legal_name, date_of_birth=date_of_birth)
            if alike:
                err = ValidationPlatformError(
                    "This may be someone already in the family: " + ", ".join(p.display_name for p in alike[:5])
                    + ". If it is, choose them under Already on the family tree instead.")
                err.code = "possible_duplicate"
                raise err
            person = Person.objects.create(legal_name=legal_name, date_of_birth=date_of_birth)
        account = UserAccount.objects.create_user(
            username=username, password=password, person=person
        )
        account.realm = realm
        account.save(update_fields=["realm", "updated_at"])
        EnrolmentReveal.objects.create(
            account=account,
            code_hash=make_password(handoff),
            password_encrypted=crypto.encrypt(password, ENROLMENT_PURPOSE),
        )
        if family is not None and not person_id:
            membership = FamilyMembership.objects.create(
                family_group=family,
                person=person,
                status=FamilyMembership.MembershipStatus.ACTIVE,
                requested_by=holder,
                needs_confirmation=True,
            )
            from apps.departments.families.confirmations import ask_family
            from apps.departments.families.services import _index_member

            _index_member(membership)
            ask_family(membership, skip=[account.id])  # they hear about everyone waiting, below
        record_audit(
            department="D13",
            action="auth.console_account",
            summary=f"Console created account {account.username}" + (f" for {person.display_name}." if person_id else "."),
            actor=holder,
            family_group=family,
            object_type="UserAccount",
            object_id=str(account.id),
            after={"username": account.username, "realm": realm, "existing_person": bool(person_id)},
        )
        if family is not None:
            from apps.departments.families.confirmations import welcome

            welcome(account, family)
    return account, handoff


def email_handoff(*, account, address: str, handoff: str) -> bool:
    """Send a new person their username and one-time sign-in code. The password is never emailed, the code works once,
    and the console still approves the phone. Says whether it went; the console has the code too."""
    from apps.platform.notifications import channels

    circle = account.realm == "outside"
    app = settings.CIRCLE_APP_NAME if circle else "FamilyOS"
    link = "I have a sign-in code" if circle else "I have a handoff code"
    from apps.platform.notifications.email_design import Mail

    mail = Mail(
        heading=f"Your {app} account is ready", brand="circle" if circle else "family", tone="security",
        paragraphs=[f"Hello {account.person.display_name},",
                    f"In the app, tap \"{link}\" and enter your username and the one-time code below. "
                    "You'll be shown your password once, so keep it safe."],
        facts=[("Username", account.username)], code=handoff, code_label="Your one-time code",
        after=["The code works once. Don't share it with anyone.", "Weren't expecting this? Ignore this email."],
        preheader=f"Your {app} account is ready.")
    try:
        channels.send_email(address.strip(), f"Your {app} account", mail=mail)
    except channels.ChannelError:
        return False
    return True


def _person_without_account(family, person_id, date_of_birth):
    """Someone living and active in this family with no account yet, locked so two accounts can't be made at once.
    A birth date already recorded stands; one given here only fills a gap, as an account needs an age."""
    from apps.platform.identity.models import Person, UserAccount

    try:
        person = Person.objects.select_for_update().get(
            id=person_id, is_archived=False,
            id__in=FamilyMembership.objects.filter(
                family_group=family, status=FamilyMembership.MembershipStatus.ACTIVE).values("person_id"))
    except (Person.DoesNotExist, ValueError, DjangoValidationError) as exc:
        raise ValidationPlatformError("Choose an active member of the family.") from exc
    if person.is_deceased:
        raise ValidationPlatformError("Someone who has died can't have an account.")
    if UserAccount.objects.filter(person=person).exists():
        raise ValidationPlatformError(f"{person.display_name} already has an account.")
    if person.date_of_birth is None:
        if date_of_birth is None:
            raise ValidationPlatformError("Their date of birth is needed for an account.")
        person.date_of_birth, person.birth_date_precision = date_of_birth, "exact"
        person.save(update_fields=["date_of_birth", "birth_date_precision", "updated_at"])
    return person


def reveal_enrolment(*, username: str, handoff_code: str) -> str:
    """Return the sealed password once. A second call returns nothing."""
    from apps.platform.identity.models import UserAccount

    account = UserAccount.objects.filter(username__iexact=(username or "").strip()).first()
    if account is None:
        raise PermissionDeniedError("That handoff is not valid.")
    seal = (
        EnrolmentReveal.objects.filter(account=account, revealed_at__isnull=True)
        .order_by("-created_at")
        .first()
    )
    if seal is None:
        if EnrolmentReveal.objects.filter(account=account, revealed_at__isnull=False).exists():
            return ""
        raise PermissionDeniedError("That handoff is not valid.")
    if not seal.code_hash or not check_password(handoff_code or "", seal.code_hash):
        raise PermissionDeniedError("That handoff is not valid.")
    password = crypto.decrypt(seal.password_encrypted, ENROLMENT_PURPOSE)
    seal.password_encrypted = ""
    seal.code_hash = ""
    seal.revealed_at = timezone.now()
    seal.save(update_fields=["password_encrypted", "code_hash", "revealed_at", "updated_at"])
    return password


def device_sync(*, request, fingerprint: str) -> dict:
    """Say whether this install is known. Never opens a session and never lists people."""
    fingerprint = (fingerprint or "").strip()
    if not fingerprint:
        raise ValidationPlatformError("A device identifier is required.")
    ip, ua = _client_meta(request)
    limit = getattr(settings, "LOGIN_MAX_FAILURES", 5)
    since = timezone.now() - _lockout_window()
    calls = AuthenticationEvent.objects.filter(
        event_type="device_sync", created_at__gte=since, ip_address=ip
    ).count()
    if calls >= limit:
        raise TooManyAttemptsError(
            "Too many sync attempts. Try again later.",
            details={"retry_after_minutes": int(_lockout_window().total_seconds() // 60)},
        )
    AuthenticationEvent.objects.create(
        account=None,
        event_type="device_sync",
        success=True,
        ip_address=ip,
        user_agent=ua,
    )
    matches = list(
        RegisteredDevice.objects.filter(device_fingerprint_hash=hash_token(fingerprint))
        .select_related("account__person")
    )
    known = [
        device
        for device in matches
        if device.status in (RegisteredDevice.Status.AUTHORISED, RegisteredDevice.Status.PENDING)
    ]
    if len(known) != 1:
        return {"state": "unknown"}
    device = known[0]
    person = device.account.person
    name = person.preferred_name or person.legal_name
    if device.status == RegisteredDevice.Status.AUTHORISED:
        return {"state": "allowed", "name": name}
    # The phone itself asked (it holds the private number), so it may watch for its own approval.
    return {"state": "waiting", "name": name, "device_id": str(device.id)}


CONSOLE_AUDIT_ACTIONS = (
    "auth.console_account",
    "auth.console_successors",
    "auth.console_retired",
    "auth.console_transfer",
    "auth.console_declined",
    "auth.console_steward_unavailable",
    "auth.device_authorised",
    "auth.device_revoke",
)


def list_devices_by_person(*, holder, person_ids=None):
    """Every phone, grouped by the person it belongs to. person_ids narrows it."""
    _require_console_holder(holder)
    devices = (
        RegisteredDevice.objects.select_related("account__person")
        .order_by("account__username", "-last_seen_at", "-created_at")
    )
    if person_ids is not None:
        devices = devices.filter(account__person_id__in=person_ids)
    # The console's own phones are on its own Security tab, not in the family's list.
    devices = devices.exclude(account__is_console_holder=True)
    groups: dict = {}
    for device in devices:
        account = device.account
        row = groups.get(account.id)
        if row is None:
            person = account.person
            from apps.surfaces.console import same_human

            row = {
                "username": account.username,
                "person_id": str(account.person_id) if account.person_id else None,
                "steward": account.id != holder.id and same_human(holder, account),
                "name": person.preferred_name or person.legal_name,
                "realm": account.realm,
                "devices": [],
            }
            groups[account.id] = row
        row["devices"].append(device)
    people = []
    for row in groups.values():
        row["count"] = len(row["devices"])
        people.append(row)
    people.sort(key=lambda row: row["name"].lower())
    return people


def list_console_audit(*, holder):
    """Read-only office trace. There is no way to delete these rows."""
    from apps.platform.audit.models import AuditRecord

    _require_console_holder(holder)
    return list(
        AuditRecord.objects.filter(action__in=CONSOLE_AUDIT_ACTIONS)
        .select_related("actor")
        .order_by("-created_at")[:200]
    )


MAX_SUCCESSORS = 3


def set_successor_line(*, holder, person_ids: list[str]) -> list:
    """The 1st, 2nd and 3rd successors, chosen from the family's members.

    Each must be a living member with a family app account, not recorded as
    incapacitated, and not the steward. If one declines, isn't available or has
    died, the next in line steps in.
    """
    from apps.departments.families.life_status import is_unavailable
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import ConsoleOffice, ConsoleSuccessor, Person, UserAccount

    _require_console_holder(holder)
    office, _created = ConsoleOffice.objects.get_or_create(holder=holder)
    cleaned = []
    for raw in person_ids:
        value = str(raw or "").strip()
        if value and value not in cleaned:
            cleaned.append(value)
    if len(cleaned) > MAX_SUCCESSORS:
        raise ValidationPlatformError(f"Choose up to {MAX_SUCCESSORS} successors: a 1st, 2nd and 3rd.")
    accounts = []
    for value in cleaned:
        try:
            person = Person.objects.filter(id=value).first()
        except (ValueError, DjangoValidationError):
            person = None
        if person is None or not FamilyMembership.objects.filter(
            person=person, status=FamilyMembership.MembershipStatus.ACTIVE, is_archived=False
        ).exists():
            raise ValidationPlatformError("Choose successors from the family's members.")
        if office.steward_id and person.id == office.steward_id:
            raise ValidationPlatformError("The steward can't be their own successor.")
        if is_unavailable(person):
            raise ValidationPlatformError(f"{person.display_name} is recorded as deceased or incapacitated.")
        account = UserAccount.objects.filter(person=person, is_active=True, realm="family", is_console_holder=False).first()
        if account is None:
            raise ValidationPlatformError(f"{person.display_name} has no family app account yet.")
        accounts.append(account)
    with transaction.atomic():
        office.successors.all().delete()
        for position, account in enumerate(accounts):
            ConsoleSuccessor.objects.create(office=office, account=account, position=position)
        record_audit(
            department="D13",
            action="auth.console_successors",
            summary=f"{holder.username} set the console successor line.",
            actor=holder,
            object_type="ConsoleOffice",
            object_id=str(office.id),
            after={"successors": [{"position": i + 1, "person_id": str(a.person_id)} for i, a in enumerate(accounts)]},
        )
    return accounts


def successor_line(*, holder) -> list[dict]:
    from apps.departments.families.life_status import is_unavailable
    from apps.platform.identity.models import ConsoleOffice

    _require_console_holder(holder)
    office = ConsoleOffice.objects.filter(holder=holder).first()
    if office is None:
        return []
    return [
        {
            "position": row.position + 1,
            "person_id": str(row.account.person_id),
            "name": row.account.person.display_name,
            "available": row.account.is_active and not is_unavailable(row.account.person) and row.declined_at is None,
            "declined": row.declined_at is not None,
        }
        for row in office.successors.select_related("account__person").order_by("position")
    ]


NOTHING_TO_TAKE_OVER = "There is nothing for you to take over."


def next_successor(office):
    """The first successor in line who can take over: their family account is active,
    they haven't declined, and they aren't recorded as deceased or incapacitated."""
    from apps.departments.families.life_status import is_unavailable

    for row in office.successors.select_related("account__person").order_by("position"):
        if row.account.is_active and row.declined_at is None and not is_unavailable(row.account.person):
            return row
    return None


def decline_console(*, account, password: str, request) -> None:
    """The told successor says no; the next in line is told. Refusals read the same as transfer's."""
    from apps.platform.identity.models import ConsoleOffice

    office = ConsoleOffice.objects.select_related("holder").first()
    row = next_successor(office) if office is not None and not office.holder.is_active else None
    if row is None or row.account_id != account.id or not account.is_active:
        raise PermissionDeniedError(NOTHING_TO_TAKE_OVER)
    _require_password(account, password, request)
    row.declined_at = timezone.now()
    row.save(update_fields=["declined_at", "updated_at"])
    record_audit(
        department="D13",
        action="auth.console_declined",
        summary="A successor declined the console office.",
        actor=account,
        object_type="ConsoleOffice",
        object_id=str(office.id),
    )
    tell_next_successor(office)


def on_life_status_changed(person) -> None:
    """A confirmed death or incapacity of the steward ends their time in office (§10).

    Their console account is marked inactive, exactly as a retirement, and the next
    successor in line is told.
    """
    from apps.departments.families.life_status import is_unavailable
    from apps.platform.identity.models import ConsoleOffice

    if not is_unavailable(person):
        return
    for office in ConsoleOffice.objects.select_related("holder").filter(steward=person, holder__is_active=True):
        holder = office.holder
        holder.is_active = False
        holder.save(update_fields=["is_active", "updated_at"])
        record_audit(
            department="D13",
            action="auth.console_steward_unavailable",
            summary="The steward was recorded as deceased or incapacitated; the console office passes on.",
            actor=None,
            object_type="ConsoleOffice",
            object_id=str(office.id),
        )
        tell_next_successor(office)


def transfer_console(*, account, password: str, request) -> dict:
    """Hand the office to the next named successor once the holder is inactive.

    ADR 0003 S14: every refusal reads the same, so nobody can learn whether
    they are in the line. The successor's family account is never promoted:
    a new console account is created for them, with them as steward, and its
    password is returned once.
    """
    from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

    office = ConsoleOffice.objects.select_related("holder").first()
    row = next_successor(office) if office is not None and not office.holder.is_active else None
    if row is None or row.account_id != account.id or not account.is_active:
        raise PermissionDeniedError(NOTHING_TO_TAKE_OVER)
    _require_password(account, password, request)
    previous = office.holder
    steward = account.person
    from .usernames import is_taken

    base = f"console-{account.username}"
    username = base
    n = 1
    while is_taken(username):
        n += 1
        username = f"{base}-{n}"
    new_password = easy_password()
    with transaction.atomic():
        console_person = Person.objects.create(
            legal_name="Family affairs manager",
            date_of_birth=steward.date_of_birth,
        )
        console = UserAccount.objects.create_user(
            username=username,
            password=new_password,
            person=console_person,
            is_staff=True,
            is_console_holder=True,
        )
        previous.is_console_holder = False
        previous.save(update_fields=["is_console_holder", "updated_at"])
        office.holder = console
        office.steward = steward
        office.save(update_fields=["holder", "steward", "updated_at"])
        row.delete()
        record_audit(
            department="D13",
            action="auth.console_transfer",
            summary=f"Console office moved from {previous.username} to {console.username}.",
            actor=console,
            object_type="ConsoleOffice",
            object_id=str(office.id),
            before={"holder": previous.username},
            after={"holder": console.username, "steward_person_id": str(steward.id)},
        )
    return {"username": console.username, "password": new_password}


def retire_console_holder():
    """Mark the current holder inactive. The office flag and both passwords stay."""
    from apps.platform.identity.models import ConsoleOffice

    office = ConsoleOffice.objects.select_related("holder").first()
    if office is None:
        raise ValidationPlatformError("There is no console holder.")
    holder = office.holder
    if not holder.is_active:
        raise ValidationPlatformError("The console holder is already inactive.")
    holder.is_active = False
    holder.save(update_fields=["is_active", "updated_at"])
    record_audit(
        department="D13",
        action="auth.console_retired",
        summary=f"Console holder {holder.username} was marked inactive.",
        actor=holder,
        object_type="ConsoleOffice",
        object_id=str(office.id),
    )
    tell_next_successor(office)
    return holder


def tell_next_successor(office) -> None:
    """The conditions are met: tell the next successor, and nobody else, in the family app."""
    from apps.platform.notifications.services import create_notification

    row = next_successor(office)
    if row is None:
        return
    create_notification(
        recipient=row.account,
        department="D13",
        title="You have been named to manage the family's affairs",
        body=(
            "The family console is waiting for you. Confirm with your password to take it over; "
            "a separate console account will be created for you."
        ),
        priority="high",
        requires_acknowledgement=True,
        locked_preview="Important notice",
        source_object_type="ConsoleOffice",
        source_object_id=str(office.id),
    )
