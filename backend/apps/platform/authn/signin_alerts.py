"""Sign-in alerts.

- A person is told when their account signs in from a device or a network it hasn't used before. The very
  first sign-in of an account tells nobody. "Network" means the first three parts of an IPv4 address (or the
  first three groups of an IPv6 one): the app never claims a place it doesn't know.
- A person is told when several wrong passwords or codes are tried on their account, once per lockout window.
- "This wasn't me" ends the session the notice was about and asks the person to change their password.
The console's Security tab lists these events with the other sign-in alerts. The console account is a person
here too: it is told about its own new sign-ins.
"""
from __future__ import annotations

import datetime
import ipaddress

from django.conf import settings
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.common.exceptions import ValidationPlatformError

from .models import AuthenticationEvent, AuthSession

import functools
import logging

logger = logging.getLogger(__name__)


def _never_breaks_sign_in(fn):
    """A problem telling someone about a sign-in must never turn a sign-in (or its refusal) into an error."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception:  # noqa: BLE001
            logger.exception("Sign-in alert failed")
            return []
    return wrapper

LOOKBACK_DAYS = 180


def network_of(ip: str | None) -> str:
    if not ip:
        return ""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return ""
    prefix = 24 if addr.version == 4 else 48
    return str(ipaddress.ip_network(f"{addr}/{prefix}", strict=False))


def _tell(account, title: str, body: str, session=None) -> None:
    from apps.platform.notifications.models import Notification
    from apps.platform.notifications.services import create_notification

    create_notification(recipient=account, department="D13", tag=Notification.Tag.SECURITY, priority="high",
                        title=title[:255], body=body, locked_preview="Security update",
                        source_object_type="AuthSession" if session else "UserAccount",
                        source_object_id=str(session.id) if session else str(account.id))


@_never_breaks_sign_in
def after_login(*, account, session, device, ip: str | None) -> list[str]:
    """Called after a successful sign-in. Returns the kinds noticed ("new_device", "new_network")."""
    since = timezone.now() - datetime.timedelta(days=LOOKBACK_DAYS)
    earlier = AuthenticationEvent.objects.filter(account=account, event_type="login_success", created_at__gte=since) \
        .exclude(session=session)
    if not AuthenticationEvent.objects.filter(account=account, event_type="login_success").exclude(session=session).exists():
        return []  # the account's first sign-in ever
    kinds = []
    if device is not None and not earlier.filter(device=device).exists():
        kinds.append("new_device")
    net = network_of(ip)
    if net and not any(network_of(e) == net for e in earlier.values_list("ip_address", flat=True)):
        kinds.append("new_network")
    if not kinds:
        return []
    for kind in kinds:
        AuthenticationEvent.objects.create(account=account, event_type=f"login_{kind}", success=True, session=session,
                                           device=device, ip_address=ip, details={"network": net})
    label = (device.device_label if device and device.device_label else "a device")
    where = {("new_device",): f"on {label}, a device it hasn't used before",
             ("new_network",): f"on {label}, from a network it hasn't used before",
             ("new_device", "new_network"): f"on {label}, a device and network it hasn't used before"}[tuple(kinds)]
    when = timezone.localtime(session.created_at)
    _tell(account, "New sign-in to your account",
          f"Your account signed in {where}, on {when:%d %b %Y at %H:%M}. If this wasn't you, open it and choose "
          "\"This wasn't me\".", session=session)
    return kinds


@_never_breaks_sign_in
def after_failure(*, username: str) -> None:
    """Called after a wrong password or code. Tells the account's owner once the threshold is reached."""
    from apps.platform.identity.models import UserAccount

    threshold = int(getattr(settings, "LOGIN_ALERT_AFTER_FAILURES", 3))
    window = datetime.timedelta(minutes=getattr(settings, "LOGIN_LOCKOUT_MINUTES", 15))
    since = timezone.now() - window
    failures = AuthenticationEvent.objects.filter(event_type__in=["login_failed", "mfa_failed"], created_at__gte=since,
                                                  details__username=username).count()
    if failures < threshold:
        return
    account = UserAccount.objects.filter(username=username, is_active=True).first()
    if account is None:
        return
    if AuthenticationEvent.objects.filter(account=account, event_type="failures_alerted", created_at__gte=since).exists():
        return
    AuthenticationEvent.objects.create(account=account, event_type="failures_alerted", success=False,
                                       details={"username": username, "failures": failures})
    _tell(account, "Several wrong sign-in attempts",
          f"{failures} wrong passwords or codes were tried on your account in the last "
          f"{int(window.total_seconds() // 60)} minutes. If that wasn't you, change your password.")


def tell_step_up_lockout(account, session) -> None:
    try:
        _tell(account, "Signed out after wrong passwords",
              "Someone using your account got the password or code wrong too many times while confirming a "
              "sensitive action, so that session was signed out. If that wasn't you, change your password.",
              session=session)
    except Exception:  # noqa: BLE001
        logger.exception("Step-up lockout alert failed")


def recent_new_sign_ins(account) -> set[str]:
    """Ids of the account's sessions flagged as new sign-ins in the last 7 days."""
    since = timezone.now() - datetime.timedelta(days=7)
    return {str(s) for s in AuthenticationEvent.objects.filter(
        account=account, event_type__in=["login_new_device", "login_new_network"], created_at__gte=since,
    ).values_list("session_id", flat=True) if s}


def not_me(*, account, session_id, request=None) -> AuthSession:
    """End a session the person says wasn't them; their other sessions stay. They're asked to change the password."""
    session = AuthSession.objects.filter(id=session_id, account=account).first()
    if session is None:
        raise ValidationPlatformError("Session not found.")
    current = getattr(request, "auth_session", None) if request is not None else None
    if current is not None and current.id == session.id:
        raise ValidationPlatformError("That's this session. Sign out instead, or end it from another device.")
    if session.is_active:
        session.revoke()
    from . import phone_lock

    phone_lock.end_for_sessions([session])
    # The device is revoked too, so the password alone can't sign in from it again. Never the
    # device this request comes from, and never the console's own: it revokes those with its password.
    device = session.device
    device_revoked = False
    if (device is not None and device.status != device.Status.REVOKED and not account.is_console_holder
            and not (current is not None and current.device_id == device.id)):
        device.revoke(reason="The account holder said this sign-in wasn't them.")
        for other in AuthSession.objects.filter(account=account, device=device, is_active=True):
            other.revoke()
        device_revoked = True
    AuthenticationEvent.objects.create(account=account, event_type="not_me_reported", success=False, session=session,
                                       device=device, ip_address=session.ip_address)
    record_audit(department="D13", action="auth.not_me_reported",
                 summary=f"{account.username} said a sign-in wasn't them; that session was ended"
                         + (" and its device revoked." if device_revoked else "."),
                 actor=account, object_type="AuthSession", object_id=str(session.id))
    _tell_console_not_me(account, device if device_revoked else None)
    return session


def _tell_console_not_me(account, device) -> None:
    from apps.platform.identity.models import UserAccount
    from apps.platform.notifications.services import create_notification

    who = (account.person.display_name if account.person_id else "") or account.username
    what = f"{device.device_label or 'That device'} was revoked; approving it again needs you." if device else "That session was ended."
    for holder in UserAccount.objects.filter(is_console_holder=True, is_active=True).exclude(id=account.id):
        create_notification(recipient=holder, department="D13", title=f"{who} said a sign-in wasn't them", body=what,
                            locked_preview="Security update", source_object_type="UserAccount", source_object_id=str(account.id),
                            tag="security", priority="high")
