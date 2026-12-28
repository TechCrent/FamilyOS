"""Getting in to the web version (ADR 0007).

First time: a one-time code, then a six-digit number read out to the console, then a passkey. After that the passkey
alone, in a browser the console has approved.
"""

from __future__ import annotations

import datetime
import hmac
import secrets

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.authn import proof
from apps.platform.authn.models import AuthenticationEvent, AuthSession, RegisteredDevice, hash_token
from apps.platform.authn.services import _client_meta, _refuse_if_locked_out, easy_handoff
from apps.platform.common.exceptions import DevicePendingError, PermissionDeniedError, ValidationPlatformError

from . import gate, limits, passkeys
from .models import WebAccess, WebCode, WebLink, WebPasskey, WebRecoveryCode, WebSettings

CODE_HOURS = 24
LINK_HOURS = 24
MAX_BROWSERS = 3
MAX_WAITING = 3
MAX_WRONG_NUMBERS = 5
UNUSED_DAYS = 60
RECOVERY_CODES = 10
WRONG_CODE = "That username and code don't match, or the code has expired."
NOT_FOUND = "That request has expired. Start again."


def _event(kind, *, request, account=None, success=True, **extra):
    ip, ua = _client_meta(request)
    AuthenticationEvent.objects.create(account=account, event_type=kind, success=success, ip_address=ip, user_agent=ua, **extra)


def _audit(action, summary, *, actor, account):
    record_audit(department="D13", action=f"family_web.{action}", summary=summary, actor=actor,
                 object_type="UserAccount", object_id=str(account.id))


# ---- The console --------------------------------------------------------------------------------


def set_settings(*, holder, is_open=None, daily_minutes=...) -> WebSettings:
    row = WebSettings.current()
    if is_open and not settings.DEBUG and not settings.FAMILY_WEB_ORIGIN.startswith("https://"):
        raise ValidationPlatformError("Set the web version's https address on the server first (FAMILY_WEB_ORIGIN).")
    if is_open is not None:
        row.is_open = bool(is_open)
    if daily_minutes is not ...:
        row.daily_minutes = None if daily_minutes is None else _minutes(daily_minutes)
    row.save()
    if not row.is_open:
        _end_sessions(AuthSession.objects.filter(surface=gate.SURFACE, is_active=True))
    record_audit(department="D13", action="family_web.settings", actor=holder, object_type="WebSettings", object_id="1",
                 summary=f"Web version {'on' if row.is_open else 'off'}, {_limit_words(row.daily_minutes)}.")
    return row


def _limit_words(minutes) -> str:
    return "no daily limit" if minutes is None else f"{minutes} minutes a day for people with the Android app"


def _minutes(value) -> int:
    try:
        minutes = int(value)
    except (TypeError, ValueError) as exc:
        raise ValidationPlatformError("Enter the time as a number.") from exc
    if not 0 <= minutes <= 24 * 60:
        raise ValidationPlatformError("The daily time must be between 0 and 24 hours.")
    return minutes


def _end_sessions(sessions) -> None:
    for session in sessions:
        session.revoke()


def set_access(*, holder, account, enabled=None, daily_minutes=..., ) -> WebAccess:
    from apps.platform.authz.authority import is_minor

    if account.is_console_holder or account.realm != "family" or not account.is_active:
        raise ValidationPlatformError("Only family members can use the web version.")
    if enabled and is_minor(account.person):
        raise ValidationPlatformError("The web version isn't open to under-18s yet.")
    row, _ = WebAccess.objects.get_or_create(account=account)
    if enabled is not None:
        row.enabled = bool(enabled)
    if daily_minutes is not ...:
        row.daily_minutes = None if daily_minutes is None else _minutes(daily_minutes)
    row.save()
    if not row.enabled:
        _end_sessions(AuthSession.objects.filter(account=account, surface=gate.SURFACE, is_active=True))
        WebCode.objects.filter(account=account, used_at__isnull=True).update(used_at=timezone.now())
    limit = "the usual limit" if row.daily_minutes is None else f"{row.daily_minutes} minutes a day"
    _audit("access", f"Web version {'on' if row.enabled else 'off'} for {account.username}, {limit}.", actor=holder, account=account)
    return row


def issue_code(*, holder, account) -> str:
    """A new code; any earlier one stops working."""
    if not WebAccess.objects.filter(account=account, enabled=True).exists():
        raise ValidationPlatformError("Switch on the web version for them first.")
    code = easy_handoff()
    with transaction.atomic():
        WebCode.objects.filter(account=account, used_at__isnull=True).update(used_at=timezone.now())
        WebCode.objects.create(account=account, code_hash=make_password(code),
                               expires_at=timezone.now() + datetime.timedelta(hours=CODE_HOURS))
    _audit("code", f"One-time web code made for {account.username}.", actor=holder, account=account)
    return code


def waiting_links():
    return (WebLink.objects.filter(status=WebLink.Status.WAITING, expires_at__gt=timezone.now())
            .select_related("device__account__person").order_by("created_at"))


def decide(*, holder, link_id, approve: bool, number: str = "") -> WebLink:
    """Approve needs the six digits the member reads out, so a request from someone else can't be waved through."""
    wrong = False
    with transaction.atomic():
        link = WebLink.objects.select_for_update().filter(id=link_id).first()
        if link is None or link.status != WebLink.Status.WAITING or not link.is_live:
            raise ValidationPlatformError("That request isn't waiting any more.")
        device = RegisteredDevice.objects.select_related("account__person").get(id=link.device_id)
        if approve and not hmac.compare_digest(str(number).strip().encode(), link.number.encode()):
            wrong = True
            link.wrong_numbers += 1
            approve = False
        if approve:
            others = _browsers(device.account).exclude(id=device.id).count()
            if others >= MAX_BROWSERS:
                raise ValidationPlatformError(f"They already have {MAX_BROWSERS} browsers. Remove one first.")
            link.status = WebLink.Status.APPROVED
            device.mark_authorised(method="web_number")
        elif not wrong or link.wrong_numbers >= MAX_WRONG_NUMBERS:
            link.status = WebLink.Status.REFUSED
            device.revoke("Refused by the console")
        link.save(update_fields=["status", "wrong_numbers", "updated_at"])
    if link.status != WebLink.Status.WAITING:
        _settle_notices(device)
        _audit("browser", f"Browser {device.device_label} {link.status} for {device.account.username}.",
               actor=holder, account=device.account)
    if wrong:
        raise ValidationPlatformError("That isn't the number on their screen. Ask them to read it again.")
    return link


def _browsers(account):
    return RegisteredDevice.objects.filter(account=account, status=RegisteredDevice.Status.AUTHORISED,
                                           web_links__isnull=False).distinct()


def _settle_notices(device) -> None:
    from apps.platform.notifications.models import Notification

    Notification.objects.filter(source_object_type="RegisteredDevice", source_object_id=str(device.id), read_at__isnull=True,
                                recipient__is_console_holder=True).update(status=Notification.Status.READ, read_at=timezone.now())


def _tell_console(device) -> None:
    from apps.platform.identity.models import UserAccount
    from apps.platform.notifications.services import create_notification

    who = device.account.person.display_name
    for holder in UserAccount.objects.filter(is_console_holder=True, is_active=True):
        create_notification(recipient=holder, department="D13", title=f"{who}'s browser is waiting for approval",
                            body=f"{device.device_label}. Ask {who} for the six-digit number on their screen.",
                            locked_preview="A browser is waiting for approval", source_object_type="RegisteredDevice",
                            source_object_id=str(device.id), tag="security", app="family")


# ---- The member ---------------------------------------------------------------------------------


def _account(username: str):
    from apps.platform.identity.models import UserAccount

    account = UserAccount.objects.select_related("person").filter(username__iexact=username).first()
    return account if account is not None and gate.is_allowed(account) else None


def start(*, request, username, code, purpose, **browser) -> tuple[WebLink, str]:
    """Begin with the console's one-time code, or a recovery code when every passkey is lost. Someone unknown, someone
    without web access and a wrong code all get the same answer."""
    username = (username or "").strip()
    code = (code or "").strip().lower()
    ip, ua = _client_meta(request)
    _refuse_if_locked_out(username=username, ip=ip, ua=ua)
    account = _account(username)
    recover = purpose == WebLink.Purpose.RECOVER
    with transaction.atomic():
        right = _use_recovery_code(account, code) if recover else _use_code(account, code)
        if right:
            # Made in the same step: if it can't be, the code isn't spent.
            return _ask(request=request, account=account, purpose=purpose, **browser)
    _event("login_failed", request=request, success=False, details={"username": username})
    raise PermissionDeniedError(WRONG_CODE)


def _use_code(account, code: str) -> bool:
    row = None
    if account is not None:
        row = WebCode.objects.select_for_update().filter(account=account, used_at__isnull=True, expires_at__gt=timezone.now()).first()
    # Checked against something either way, so the time taken doesn't say whether the person exists.
    right = check_password(code, row.code_hash if row else make_password("no such code"))
    if row is None or not right:
        return False
    row.used_at = timezone.now()
    row.save(update_fields=["used_at", "updated_at"])
    return True


def _use_recovery_code(account, code: str) -> bool:
    return account is not None and WebRecoveryCode.objects.filter(
        account=account, code_hash=hash_token(code), used_at__isnull=True).update(used_at=timezone.now()) == 1


def _fingerprint_hash(fingerprint: str) -> str:
    fingerprint = (fingerprint or "").strip()
    if len(fingerprint) < 16:
        raise ValidationPlatformError("This browser can't be used. Try another one.")
    return hash_token(f"family-web:{fingerprint}")


def _ask(*, request, account, purpose, fingerprint, label, proof_key, shared=False) -> tuple[WebLink, str]:
    key = proof.parse_public_key(proof_key)
    ip, _ = _client_meta(request)
    waiting = WebLink.objects.filter(device__account=account, status=WebLink.Status.WAITING, expires_at__gt=timezone.now())
    device, _ = RegisteredDevice.objects.get_or_create(
        account=account, device_fingerprint_hash=_fingerprint_hash(fingerprint),
        defaults={"device_label": (label or "").strip()[:255] or "Web browser", "platform": "web"})
    waiting.filter(device=device).update(status=WebLink.Status.REFUSED)
    if waiting.count() >= MAX_WAITING:
        raise PermissionDeniedError("Too many browsers are waiting for approval. Ask the family administrator to settle them first.")
    if device.status != RegisteredDevice.Status.PENDING:
        device.status = RegisteredDevice.Status.PENDING
        device.save(update_fields=["status", "updated_at"])
        _end_sessions(AuthSession.objects.filter(device=device, is_active=True))
    token = secrets.token_urlsafe(32)
    link = WebLink.objects.create(
        device=device, purpose=purpose, token_hash=hash_token(token), number=f"{secrets.randbelow(1_000_000):06d}",
        proof_key=key, shared_computer=bool(shared), ip_address=ip,
        expires_at=timezone.now() + datetime.timedelta(hours=LINK_HOURS))
    _event("device_registered", request=request, account=account, device=device)
    _tell_console(device)
    return link, token


def link_for(token: str, *, lock: bool = False) -> WebLink:
    links = WebLink.objects.select_for_update() if lock else WebLink.objects.select_related("device__account__person")
    link = links.filter(token_hash=hash_token(str(token or ""))).first()
    if link is None:
        raise PermissionDeniedError(NOT_FOUND)
    return link


def link_status(token: str) -> str:
    link = link_for(token)
    return link.status if link.is_live or link.status == WebLink.Status.REFUSED else "expired"


def _ready_link(token: str, *, lock: bool = False) -> WebLink:
    """An approved request that may make a passkey. A new browser of someone who has one signs in with it instead."""
    link = link_for(token, lock=lock)
    if (link.status != WebLink.Status.APPROVED or not link.is_live or link.purpose == WebLink.Purpose.BROWSER
            or link.device.status != RegisteredDevice.Status.AUTHORISED or not gate.is_allowed(link.device.account)):
        raise PermissionDeniedError(NOT_FOUND)
    return link


def first_passkey_options(token: str) -> dict:
    link = _ready_link(token)
    return passkeys.registration_options(link.device.account, purpose=f"link:{link.id}")


def first_passkey(*, request, token, challenge_id, credential, label) -> tuple[AuthSession, str, list[str]]:
    with transaction.atomic():
        link = _ready_link(token, lock=True)
        account = link.device.account
        if link.purpose == WebLink.Purpose.RECOVER:
            # Every passkey was lost, so none of the old ones may work again, nor any browser still open.
            WebPasskey.objects.filter(account=account).delete()
            _end_sessions(AuthSession.objects.filter(account=account, surface=gate.SURFACE, is_active=True))
        passkeys.register(account, challenge_id=challenge_id, credential=credential, label=label, purpose=f"link:{link.id}")
        link.status = WebLink.Status.USED
        link.save(update_fields=["status", "updated_at"])
        codes = new_recovery_codes(account)
        session, raw = _open_session(request=request, account=account, device=link.device, proof_key=link.proof_key,
                                     shared=link.shared_computer)
    return session, raw, codes


def new_recovery_codes(account) -> list[str]:
    codes = [f"{easy_handoff()}-{easy_handoff()}" for _ in range(RECOVERY_CODES)]
    WebRecoveryCode.objects.filter(account=account).delete()
    WebRecoveryCode.objects.bulk_create(WebRecoveryCode(account=account, code_hash=hash_token(c)) for c in codes)
    return codes


def sign_in(*, request, challenge_id, credential, fingerprint, label, proof_key, shared=False) -> tuple[AuthSession, str]:
    passkey = passkeys.verify(challenge_id=challenge_id, credential=credential, purpose="sign-in")
    account = passkey.account
    if not gate.is_allowed(account):
        _event("surface_refused", request=request, account=account, success=False)
        raise PermissionDeniedError(passkeys.FAILED)
    key = proof.parse_public_key(proof_key)
    device = RegisteredDevice.objects.filter(account=account, device_fingerprint_hash=_fingerprint_hash(fingerprint)).first()
    stale = timezone.now() - datetime.timedelta(days=UNUSED_DAYS)
    if (device is None or device.status != RegisteredDevice.Status.AUTHORISED
            or (device.last_seen_at or device.authorised_at or device.created_at) < stale):
        with transaction.atomic():
            link, token = _ask(request=request, account=account, purpose=WebLink.Purpose.BROWSER, fingerprint=fingerprint,
                               label=label, proof_key=proof_key, shared=shared)
        raise DevicePendingError("The family administrator has to approve this browser.",
                                 details={"link_token": token, "number": link.number})
    return _open_session(request=request, account=account, device=device, proof_key=key, shared=shared)


def _open_session(*, request, account, device, proof_key, shared) -> tuple[AuthSession, str]:
    from apps.departments.families.models import FamilyMembership
    from apps.platform.authn.signin_alerts import after_login

    ip, ua = _client_meta(request)
    families = list(FamilyMembership.objects.filter(
        person=account.person, status=FamilyMembership.MembershipStatus.ACTIVE, is_archived=False).select_related("family_group")[:2])
    session, raw = AuthSession.issue(account=account, device=device, user_agent=ua, ip_address=ip, auth_methods=["passkey"],
                                     family_group=families[0].family_group if len(families) == 1 else None,
                                     surface=gate.SURFACE, proof_key=proof_key)
    hours = gate.SHARED_LONGEST_HOURS if shared else gate.LONGEST_HOURS
    session.expires_at = session.created_at + datetime.timedelta(hours=hours)
    session.step_up_at = timezone.now()
    session.save(update_fields=["expires_at", "step_up_at", "updated_at"])
    device.last_seen_at = timezone.now()
    device.save(update_fields=["last_seen_at", "updated_at"])
    _event("login_success", request=request, account=account, device=device, session=session)
    type(account).objects.filter(pk=account.pk).update(last_login=session.created_at)
    _audit("login", f"User {account.username} signed in on the web.", actor=account, account=account)
    after_login(account=account, session=session, device=device, ip=ip)
    return session, raw


def confirm(*, request, challenge_id, credential) -> AuthSession:
    """The passkey again: opens a locked session, and counts as a fresh check for risky actions."""
    session = request.auth_session
    try:
        passkeys.verify(challenge_id=challenge_id, credential=credential, purpose=f"session:{session.id}", account=session.account)
    except PermissionDeniedError:
        _event("reauth_failed", request=request, account=session.account, success=False, session=session)
        raise
    session.unlock_after_reauth()
    session.step_up_at = timezone.now()
    session.save(update_fields=["step_up_at", "updated_at"])
    _event("reauth_success", request=request, account=session.account, session=session)
    return session


def remove_passkey(*, account, passkey_id) -> None:
    with transaction.atomic():
        mine = list(WebPasskey.objects.select_for_update().filter(account=account))
        found = next((p for p in mine if str(p.id) == str(passkey_id)), None)
        if found is None:
            raise ValidationPlatformError("Passkey not found.")
        if len(mine) == 1:
            raise ValidationPlatformError("This is your only passkey. Add another one first.")
        found.delete()
    _audit("passkey_removed", f"User {account.username} removed a passkey.", actor=account, account=account)


def people() -> list[dict]:
    """For the console: every family account and its web access."""
    from apps.platform.identity.models import UserAccount

    accounts = (UserAccount.objects.filter(realm="family", is_active=True, is_console_holder=False)
                .select_related("person", "web_access").order_by("person__legal_name"))
    return [_person(a) for a in accounts]


def _person(account) -> dict:
    access = getattr(account, "web_access", None)
    row = {"account_id": str(account.id), "person_id": str(account.person_id), "name": account.person.display_name,
           "username": account.username, "enabled": bool(access and access.enabled),
           "daily_minutes": access.daily_minutes if access else None, "has_phone_app": limits.has_phone_app(account)}
    if row["enabled"]:
        row |= {"used_seconds_today": limits.used_today(account), "passkeys": account.web_passkeys.count(),
                "browsers": _browsers(account).count()}
    return row
