"""D13 §4.2 password reset and account recovery.

"Password reset must not become a mechanism for bypassing account ownership
verification." So:

Self-service reset
  - Asked for by username. The answer is the same whether or not the account
    exists or has an email, so it can't be used to discover accounts.
  - A single-use link (256-bit token, only its hash stored, 30 minutes) goes to
    the account's verified email addresses only.
  - If the account uses an authenticator, completing the reset also needs its
    code (or a recovery code): owning the mailbox alone isn't enough.
  - It changes the password only. Every session ends; devices are not trusted
    by it; the person is told by email and in the app.
  - Rate limited per username and per IP.

Assisted recovery (no email, lost authenticator, lost devices)
  - A security officer (d13.recovery.assist) or the console starts it, recording
    how they checked who the person is, then a one-time code (24 hours, 5 tries)
    is issued to hand over in person. The console alone is enough: it may issue a code it started. An officer in the family
    still needs someone else (another officer or the console) to issue it.
  - Completing it sets the password, optionally removes the authenticator,
    ends every session and asks the console to approve the phone it's
    completed on.
  - Nobody starts, issues or completes their own; everything is audited, and
    every officer and the person are told (by email too).
"""

from __future__ import annotations

import datetime
import hashlib
import secrets

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.authz.services import has_active_membership, has_permission
from apps.platform.common.exceptions import PermissionDeniedError, TooManyAttemptsError, ValidationPlatformError
from apps.platform.identity.models import UserAccount, clean_password

from .models import AssistedRecovery, AuthenticationEvent, AuthSession, PasswordReset

PERM_ASSIST = "d13.recovery.assist"
GENERIC_REQUEST_ANSWER = (
    "If that account has a verified email address, a reset link is on its way. It expires in "
    "{minutes} minutes. No email on the account? Ask the family to help you get back in."
)
VERIFICATION_METHODS = {"in_person", "video_call", "known_family_member", "other"}


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _meta(request):
    if request is None:
        return None, ""
    from apps.platform.common.net import client_ip

    ip = client_ip(request)
    return ip, (request.META.get("HTTP_USER_AGENT") or "")[:512]


def _new_password(account, password: str):
    password = clean_password(password)
    try:
        validate_password(password, user=account)
    except DjangoValidationError as exc:
        raise ValidationPlatformError(" ".join(exc.messages)) from exc


def _end_sessions(account) -> int:
    from . import phone_lock

    phone_lock.end_for_account(account, "password reset")  # the password is asked for again on every phone
    ended = 0
    for session in AuthSession.objects.filter(account=account, is_active=True):
        session.revoke()
        ended += 1
    return ended


def _tell(account, subject: str, text: str, title: str):
    """Tell the person by every verified email and in the app."""
    from apps.platform.notifications.channels import ChannelError, send_security_email
    from apps.platform.notifications.contacts import usable
    from apps.platform.notifications.email_design import Mail
    from apps.platform.notifications.services import create_notification

    mail = Mail.from_plain(text, heading=title, tone="security", brand="circle" if account.realm == "outside" else "family")
    for contact in usable(account, "email"):
        try:
            send_security_email(contact.address, subject, text, mail=mail)
        except ChannelError:
            pass  # the in-app notice and audit record still stand
    create_notification(recipient=account, department="D13", title=title, body=text, priority="high",
                        locked_preview="Security notice", metadata={"emailed_directly": True})


# --- self-service reset ---------------------------------------------------------------


def request_reset(*, request, username: str) -> str:
    ip, ua = _meta(request)
    username = (username or "").strip()
    minutes = settings.PASSWORD_RESET_MINUTES
    answer = GENERIC_REQUEST_ANSWER.format(minutes=minutes)
    account = UserAccount.objects.filter(username=username, is_active=True).first() if username else None
    if account is not None:
        username = account.username  # an old username shares the current one's hourly limit
    hour_ago = timezone.now() - datetime.timedelta(hours=1)
    recent = AuthenticationEvent.objects.filter(event_type="password_reset_requested", created_at__gte=hour_ago)
    if ip and recent.filter(ip_address=ip).count() >= settings.PASSWORD_RESET_PER_IP_HOUR:
        raise TooManyAttemptsError("Too many reset requests from here. Try again later.")
    over_user_limit = recent.filter(details__username=username).count() >= settings.PASSWORD_RESET_PER_USER_HOUR
    AuthenticationEvent.objects.create(account=None, event_type="password_reset_requested", success=True, ip_address=ip,
                                       user_agent=ua, details={"username": username})
    if over_user_limit:
        return answer  # same answer; nothing more is sent
    if account is None:
        return answer
    from apps.platform.notifications.channels import app_url
    from apps.platform.notifications.contacts import usable

    emails = usable(account, "email")
    if not emails:
        return answer
    token = secrets.token_urlsafe(32)
    PasswordReset.objects.create(account=account, token_hash=_hash(token), ip_address=ip,
                                 expires_at=timezone.now() + datetime.timedelta(minutes=minutes))
    link = app_url(f"/reset#token={token}")  # a fragment never reaches any server or log
    text = (f"Someone asked to reset the password for {account.username}.\n\nTo choose a new password within {minutes} "
            f"minutes, copy this link and paste it into the app, under Forgot your password? › I already have a link. "
            f"On a computer you can open it instead:\n{link}\n\nIf it wasn't you, ignore this email: your password stays "
            "the same. The link works once.")
    from apps.platform.notifications.email_design import Mail

    mail = Mail(heading="Choose a new password", brand="circle" if account.realm == "outside" else "family", tone="security",
                paragraphs=[f"Someone asked to reset the password for {account.username}.",
                            f"The link works once and lasts {minutes} minutes."],
                button_label="Choose a new password", button_url=link, preheader="Your password reset link.",
                after=["On a phone? Press and hold the button, copy the link, and paste it in the app under "
                       "Forgot your password? › I already have a link.",
                       "Wasn't you? Ignore this email. Your password stays the same."])
    for contact in emails:
        _send_later(contact.address, "reset your password", text, mail.to_dict())
    record_audit(department="D13", action="auth.password_reset_requested", summary=f"Password reset link sent for {account.username}",
                 actor=None, object_type="UserAccount", object_id=str(account.id), metadata={"ip": ip or ""})
    return answer


def _send_later(address: str, subject: str, text: str, mail: dict | None = None) -> None:
    """Security email via the worker, so a reset request for a real account
    takes as long to answer as one for a made-up name (review finding)."""
    from apps.platform.notifications.tasks import send_security_email_task

    def go():
        try:
            send_security_email_task.apply_async(args=[address, subject, text, mail], retry=False)
        except Exception:  # noqa: BLE001 - no broker: send inline rather than lose it
            send_security_email_task(address, subject, text, mail)

    transaction.on_commit(go)


def check_reset_token(token: str) -> dict:
    """What the reset page needs to know before asking for a new password."""
    reset = _live_reset(token)
    from .services import _confirmed_totp

    return {"valid": True, "username": reset.account.username, "needs_code": _confirmed_totp(reset.account) is not None}


def _live_reset(token: str) -> PasswordReset:
    reset = PasswordReset.objects.select_related("account").filter(token_hash=_hash(token or "")).first()
    if reset is None or reset.used_at or reset.expires_at < timezone.now() or not reset.account.is_active:
        raise ValidationPlatformError("This reset link has expired or was already used. Ask for a new one.")
    return reset


def complete_reset(*, request, token: str, new_password: str, code: str = "") -> UserAccount:
    from .services import _confirmed_totp, _refuse_if_locked_out, _verify_second_factor

    ip, ua = _meta(request)
    with transaction.atomic():
        reset = _live_reset(token)
        reset = PasswordReset.objects.select_for_update().get(pk=reset.pk)
        account = reset.account
        _refuse_if_locked_out(username=account.username, ip=ip, ua=ua)
        totp = _confirmed_totp(account)
        if totp is not None and _verify_second_factor(account=account, authenticator=totp, code=code or "") is None:
            mfa_failed = True
        else:
            mfa_failed = False
            _new_password(account, new_password)
    if mfa_failed:
        # Recorded outside the transaction so it counts towards the lockout.
        AuthenticationEvent.objects.create(account=account, event_type="mfa_failed", success=False, ip_address=ip,
                                           user_agent=ua, details={"username": account.username, "during": "password_reset"})
        raise ValidationPlatformError("This account uses an authenticator: enter its current code, or a recovery code.")
    with transaction.atomic():
        reset = PasswordReset.objects.select_for_update().get(pk=reset.pk)
        if reset.used_at:
            raise ValidationPlatformError("This reset link has expired or was already used. Ask for a new one.")
        account.set_password(new_password)
        account.must_change_password = False
        account.save(update_fields=["password", "must_change_password"])
        reset.used_at = timezone.now()
        reset.save(update_fields=["used_at", "updated_at"])
        PasswordReset.objects.filter(account=account, used_at__isnull=True).update(used_at=timezone.now())
        ended = _end_sessions(account)
        AuthenticationEvent.objects.create(account=account, event_type="password_reset", success=True, ip_address=ip,
                                           user_agent=ua, details={"sessions_ended": ended, "second_factor": totp is not None})
        record_audit(department="D13", action="auth.password_reset", summary=f"{account.username} reset their password by email link",
                     actor=account, object_type="UserAccount", object_id=str(account.id), after={"sessions_ended": ended})
    _tell(account, "your password was changed",
          f"The password for {account.username} was just reset, and every signed-in session was ended.\n\n"
          "If this wasn't you, contact a family security officer immediately.", "Your password was reset")
    return account


# --- assisted recovery -------------------------------------------------------------------


def _officer(account, family_group):
    if not (has_active_membership(person=account.person, family_group=family_group)
            and has_permission(account=account, family_group=family_group, permission_code=PERM_ASSIST)):
        raise PermissionDeniedError("Only family security officers can handle assisted recovery.")


def officers(family_group, exclude=()):
    from apps.platform.authz.models import RoleAssignment

    ids = {getattr(x, "id", x) for x in exclude}
    accounts = {ra.account for ra in RoleAssignment.objects.filter(
        family_group=family_group, role__permissions__code=PERM_ASSIST).select_related("account")}
    return [a for a in accounts if a.id not in ids and a.is_active
            and has_permission(account=a, family_group=family_group, permission_code=PERM_ASSIST)]


def start_assisted(*, actor, family_group, username: str, verification_method: str, verification_notes: str,
                   reset_authenticator: bool = False) -> AssistedRecovery:
    _officer(actor, family_group)
    target = UserAccount.objects.filter(username=(username or "").strip()).first()
    if target is not None and _circle_of(target, family_group):
        # A Circle person with no confirmed email is recovered by the console alone.
        from apps.surfaces.console import manages_family

        if not manages_family(actor, family_group):
            raise PermissionDeniedError("Only the console recovers a Circle account.")
    elif target is None or not has_active_membership(person=target.person, family_group=family_group):
        raise ValidationPlatformError("No member of this family or its Circle has that username.")
    if target.id == actor.id:
        raise PermissionDeniedError("You can't recover your own account; another officer must.")
    if getattr(target, "is_console_holder", False):
        raise PermissionDeniedError("The console account isn't recovered this way.")
    if verification_method not in VERIFICATION_METHODS:
        raise ValidationPlatformError("Say how you confirmed who they are: in person, video call, known family member, or other.")
    if len((verification_notes or "").strip()) < 15:
        raise ValidationPlatformError("Record what you checked to confirm it's really them (at least a sentence).")
    if AssistedRecovery.objects.filter(account=target, status__in=[AssistedRecovery.Status.PENDING, AssistedRecovery.Status.APPROVED]).exists():
        raise ValidationPlatformError("A recovery for that account is already in progress.")
    rec = AssistedRecovery.objects.create(account=target, family_group=family_group, initiated_by=actor,
                                          verification_method=verification_method, verification_notes=verification_notes.strip(),
                                          reset_authenticator=bool(reset_authenticator))
    record_audit(department="D13", action="auth.assisted_recovery_started", summary=f"{actor.username} started recovery of {target.username}",
                 actor=actor, family_group=family_group, object_type="UserAccount", object_id=str(target.id),
                 metadata={"method": verification_method, "reset_authenticator": rec.reset_authenticator})
    _tell(target, "an account recovery was started",
          f"{actor.username} started an assisted recovery of your account {target.username}. Nothing changes until it's "
          "completed with a one-time code handed to you in person.\n\nIf you didn't ask for this, tell the family administrator now.",
          "Account recovery started for your account")
    from apps.platform.notifications.services import create_notification

    for officer in officers(family_group, exclude=[actor, target]):
        create_notification(recipient=officer, department="D13", family_group=family_group, priority="high",
                            title=f"Account recovery started: {target.username}",
                            body=f"Started by {actor.username}. Nothing for you to do unless you think it's wrong.",
                            locked_preview="Security notice", channels=["in_app", "email", "push"])
    return rec


def _circle_of(account, family_group) -> bool:
    from apps.departments.circle.models import CircleProfile

    return (getattr(account, "realm", "family") == "outside" and account.is_active
            and CircleProfile.objects.filter(account=account, family_group=family_group).exists())


def may_issue(actor, recovery: AssistedRecovery) -> bool:
    if actor.id == recovery.account_id:
        return False
    return actor.id != recovery.initiated_by_id or bool(getattr(actor, "is_console_holder", False))


def approve_assisted(*, actor, recovery: AssistedRecovery) -> str:
    """Issues the one-time code - shown once, to be handed over in person. Never the account owner. The console alone
    is enough, so it may issue a code it started; an officer in the family still needs someone else."""
    _officer(actor, recovery.family_group)
    if actor.id == recovery.account_id:
        raise PermissionDeniedError("You can't recover your own account.")
    if not may_issue(actor, recovery):
        raise PermissionDeniedError("Someone else has to issue the code for a recovery you started.")
    with transaction.atomic():
        recovery = AssistedRecovery.objects.select_for_update().get(pk=recovery.pk)
        if recovery.status != AssistedRecovery.Status.PENDING:
            raise ValidationPlatformError("This recovery isn't waiting for approval.")
        code = "-".join(secrets.token_hex(2).upper() for _ in range(4))  # e.g. 3F2A-9C1B-77D0-A4E5
        recovery.status, recovery.approved_by, recovery.approved_at = AssistedRecovery.Status.APPROVED, actor, timezone.now()
        recovery.code_hash = _hash(code)
        recovery.expires_at = timezone.now() + datetime.timedelta(hours=settings.ASSISTED_RECOVERY_HOURS)
        recovery.save()
    record_audit(department="D13", action="auth.assisted_recovery_approved", summary=f"{actor.username} approved recovery of {recovery.account.username}",
                 actor=actor, family_group=recovery.family_group, object_type="UserAccount", object_id=str(recovery.account_id))
    return code


def cancel_assisted(*, actor, recovery: AssistedRecovery, reason: str) -> AssistedRecovery:
    _officer(actor, recovery.family_group)
    if recovery.status not in (AssistedRecovery.Status.PENDING, AssistedRecovery.Status.APPROVED):
        raise ValidationPlatformError("This recovery has already ended.")
    if not (reason or "").strip():
        raise ValidationPlatformError("Say why it's being cancelled.")
    recovery.status, recovery.cancelled_reason, recovery.code_hash = AssistedRecovery.Status.CANCELLED, reason.strip(), ""
    recovery.save()
    record_audit(department="D13", action="auth.assisted_recovery_cancelled", summary=f"{actor.username} cancelled recovery of {recovery.account.username}: {reason}",
                 actor=actor, family_group=recovery.family_group, object_type="UserAccount", object_id=str(recovery.account_id))
    return recovery


def complete_assisted(*, request, username: str, code: str, new_password: str, device_fingerprint: str = "",
                      device_label: str = "") -> UserAccount:
    ip, ua = _meta(request)
    # The password rules first, the same for every username, so a short password isn't answered as a wrong code.
    try:
        validate_password(clean_password(new_password))
    except DjangoValidationError as exc:
        raise ValidationPlatformError(" ".join(exc.messages)) from exc
    account = UserAccount.objects.filter(username=(username or "").strip(), is_active=True).first()
    wrong = ValidationPlatformError("That recovery code isn't valid for this account, or has expired.")
    if account is None:
        raise wrong
    with transaction.atomic():
        recovery = AssistedRecovery.objects.select_for_update().filter(account=account, status=AssistedRecovery.Status.APPROVED).first()
        if recovery is None:
            raise wrong
        expired = bool(recovery.expires_at and recovery.expires_at < timezone.now())
        if expired:
            AssistedRecovery.objects.filter(pk=recovery.pk).update(status=AssistedRecovery.Status.EXPIRED, code_hash="")
        code_ok = not expired and recovery.code_hash == _hash((code or "").strip().upper())
        if not code_ok and not expired:
            recovery.failed_attempts += 1
            if recovery.failed_attempts >= 5:
                recovery.status, recovery.code_hash = AssistedRecovery.Status.CANCELLED, ""
                recovery.cancelled_reason = "Too many wrong codes"
            recovery.save(update_fields=["failed_attempts", "status", "code_hash", "cancelled_reason", "updated_at"])
            AuthenticationEvent.objects.create(account=account, event_type="recovery_code_failed", success=False, ip_address=ip,
                                               user_agent=ua, details={"username": account.username})
    if not code_ok:
        raise wrong  # after the block, so the failed try (or the expiry) is kept
    with transaction.atomic():
        recovery = AssistedRecovery.objects.select_for_update().get(pk=recovery.pk)
        if recovery.status != AssistedRecovery.Status.APPROVED:
            raise wrong
        _new_password(account, new_password)
        account.set_password(new_password)
        account.must_change_password = False
        account.save(update_fields=["password", "must_change_password"])
        if recovery.reset_authenticator:
            from .models import MfaRecoveryCode, TotpAuthenticator

            TotpAuthenticator.objects.filter(account=account).delete()
            MfaRecoveryCode.objects.filter(account=account).delete()
        ended = _end_sessions(account)
        if device_fingerprint:
            _trust_recovered_device(account, device_fingerprint, device_label, request)
        recovery.status, recovery.completed_at, recovery.code_hash = AssistedRecovery.Status.USED, timezone.now(), ""
        recovery.save()
        AuthenticationEvent.objects.create(account=account, event_type="assisted_recovery_completed", success=True, ip_address=ip,
                                           user_agent=ua, details={"sessions_ended": ended, "authenticator_removed": recovery.reset_authenticator})
        record_audit(department="D13", action="auth.assisted_recovery_completed", summary=f"{account.username} completed assisted recovery",
                     actor=account, family_group=recovery.family_group, object_type="UserAccount", object_id=str(account.id),
                     after={"sessions_ended": ended, "authenticator_removed": recovery.reset_authenticator})
    _tell(account, "your account was recovered",
          f"{account.username} was recovered with the help of family security officers "
          f"({', '.join(dict.fromkeys(a.username for a in (recovery.initiated_by, recovery.approved_by) if a))}). "
          "Every other session was ended."
          + (" Your authenticator app was removed; set it up again under Security." if recovery.reset_authenticator else ""),
          "Your account was recovered")
    from apps.platform.notifications.services import create_notification

    for officer in officers(recovery.family_group, exclude=[account]):
        create_notification(recipient=officer, department="D13", family_group=recovery.family_group,
                            title=f"Recovery completed: {account.username}", locked_preview="Security notice")
    return account


def _trust_recovered_device(account, fingerprint: str, label: str, request):
    """The phone the person completes recovery on. The recovery code proves who they are; the console still approves
    the phone, unless it already had. The console's own recovered computer is trusted."""
    from . import device_names
    from .models import RegisteredDevice, hash_token
    from .one_app import refuse_other_app, remember_phone
    from .services import _tell_console_new_device, console_must_approve

    phone = refuse_other_app(request, account)
    device, _ = RegisteredDevice.objects.get_or_create(
        account=account, device_fingerprint_hash=hash_token(fingerprint.strip()),
        defaults={"device_label": device_names.from_request(request) or (label or "").strip()[:255] or "Recovered device",
                  "platform": (request.META.get("HTTP_X_DEVICE_PLATFORM", "") if request else "")[:64]},
    )
    remember_phone(device, phone)
    if device.status == RegisteredDevice.Status.AUTHORISED:
        return
    if console_must_approve(account):
        device.status = RegisteredDevice.Status.PENDING  # a revoked phone may ask again after a recovery
        device.save(update_fields=["status", "updated_at"])
        _tell_console_new_device(account, device)
        return
    device.mark_authorised(method="assisted_recovery")
    record_audit(department="D13", action="auth.device_authorised",
                 summary=f"Device {device.device_label} authorised for {account.username} (assisted recovery).",
                 actor=account, object_type="RegisteredDevice", object_id=str(device.id))


def expire_recoveries() -> int:
    return AssistedRecovery.objects.filter(status=AssistedRecovery.Status.APPROVED, expires_at__lt=timezone.now()).update(
        status=AssistedRecovery.Status.EXPIRED, code_hash="")
