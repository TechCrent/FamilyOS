"""The console's Security tab.

Everyone's phones, sessions, sign-in protection and sign-in alerts. These are security
matters, not private records, so the console sees them without a grant. It never sees
passwords, codes or vault contents.

- Ending sessions, revoking phones and unlocking accounts need the console's password
  each time, from a phone the console already trusts.
- The steward is treated like any member here: their family-app sessions and phones can
  be ended or revoked. The console account's own sessions and phones are separate and
  never appear in these lists (they're on "This console"), so this can't lock the console out.
- Every action is logged and tells the person, with a Security notification.
"""

from __future__ import annotations

import datetime

from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import two_step
from .models import AuthenticationEvent, AuthSession, RegisteredDevice

ALERT_KINDS = {
    "login_failed": "Wrong password",
    "mfa_failed": "Wrong two-step code",
    "recovery_code_failed": "Wrong backup code",
    "login_locked_out": "Locked out after repeated failures",
    "device_registered": "Signed in on a new phone",
    "login_device_pending": "New phone waiting for approval",
    "password_reset_requested": "Asked to reset the password",
    "password_reset": "Password was reset",
    "surface_refused": "Tried to sign in to the wrong app",
    "lockout_cleared": "Lockout cleared by the family affairs manager",
    "login_new_device": "Signed in on a device not used before",
    "login_new_network": "Signed in from a network not used before",
    "failures_alerted": "Told about several wrong attempts",
    "not_me_reported": "Said a sign-in wasn't them",
}
PROBLEMS = {"login_failed", "mfa_failed", "recovery_code_failed", "login_locked_out", "surface_refused", "not_me_reported"}


def _holder(account):
    from .services import _require_console_holder

    _require_console_holder(account)


def _guard(holder, password, request):
    from .services import _require_authorised_session, _require_password

    _holder(holder)
    _require_authorised_session(request)
    _require_password(holder, password, request)


def _is_steward(holder, account) -> bool:
    from apps.surfaces.console import same_human

    return account is not None and account.id != holder.id and same_human(holder, account)


def _family_accounts(person_ids=None):
    from apps.platform.identity.models import UserAccount

    qs = UserAccount.objects.filter(is_console_holder=False).select_related("person")
    if person_ids is not None:
        qs = qs.filter(person_id__in=person_ids)
    return qs


def _name(account) -> str:
    person = getattr(account, "person", None)
    return person.display_name if person else account.username


def _tell(account, title, body=""):
    from apps.platform.notifications.models import Notification
    from apps.platform.notifications.services import create_notification

    create_notification(recipient=account, department="D13", tag=Notification.Tag.SECURITY, priority="high",
                        title=title[:255], body=body, locked_preview="Security update",
                        source_object_type="UserAccount", source_object_id=str(account.id))


def _audit(holder, action, summary, obj_type, obj_id, after=None):
    record_audit(department="D13", action=f"auth.console_{action}", summary=summary, actor=holder,
                 object_type=obj_type, object_id=str(obj_id), after=after)


# ---------------------------------------------------------------- sessions

def sessions(*, holder, person_ids=None, surface: str = "") -> list[dict]:
    _holder(holder)
    qs = AuthSession.objects.filter(is_active=True, account__is_console_holder=False).select_related("account__person", "device")
    if person_ids is not None:
        qs = qs.filter(account__person_id__in=person_ids)
    if surface:
        qs = qs.filter(surface=surface)
    return [
        {
            "id": str(s.id), "person_id": str(s.account.person_id) if s.account.person_id else None,
            "name": _name(s.account), "username": s.account.username, "surface": s.surface,
            "device": s.device.device_label if s.device_id else None, "started_at": s.created_at,
            "last_active_at": s.last_activity_at, "locked": s.is_locked, "ip_address": s.ip_address,
            "steward": _is_steward(holder, s.account),
        }
        for s in qs.order_by("-last_activity_at")[:500]
    ]


def _end(holder, session: AuthSession, why: str):
    from . import phone_lock

    session.revoke()
    phone_lock.end_for_sessions([session])  # the phone asks for the password before it signs in again
    AuthenticationEvent.objects.create(account=session.account, event_type="session_revoked", success=True, session=session,
                                       details={"by": "console", "why": why})


def end_session(*, holder, session_id, password: str, request) -> None:
    _guard(holder, password, request)
    session = AuthSession.objects.select_related("account__person", "device").filter(id=session_id, is_active=True).first()
    if session is None or session.account.is_console_holder:
        raise ValidationPlatformError("Session not found.")
    where = session.device.device_label if session.device_id else "a device"
    _end(holder, session, "one")
    _audit(holder, "session_ended", f"Ended {_name(session.account)}'s session on {where}.", "AuthSession", session.id)
    _tell(session.account, f"The family affairs manager signed you out on {where}",
          "If you didn't expect this, sign in again and check your phones under Me, then Security.")


def end_all_sessions(*, holder, person_id, password: str, request) -> int:
    _guard(holder, password, request)
    account = _family_accounts([person_id]).first()
    if account is None:
        raise ValidationPlatformError("No app account for that person.")
    live = list(AuthSession.objects.filter(account=account, is_active=True))
    for s in live:
        _end(holder, s, "all")
    _audit(holder, "sessions_ended", f"Ended all of {_name(account)}'s sessions ({len(live)}).", "UserAccount", account.id)
    if live:
        _tell(account, "The family affairs manager signed you out everywhere", "Sign in again on your phone to carry on.")
    return len(live)


# ---------------------------------------------------------------- phones

def guard_device_revoke(holder, device: RegisteredDevice) -> None:
    """Called before the console revokes someone's phone. The console's own phones are
    revoked from "This console", never from the family list."""
    if getattr(holder, "is_console_holder", False) and device.account.is_console_holder:
        raise PermissionDeniedError("The console's own phones are managed under This console.")


# ---------------------------------------------------------------- sign-in protection

def protection(*, holder, person_ids=None) -> list[dict]:
    from apps.platform.authz.authority import is_minor

    from .models import MfaRecoveryCode, TotpAuthenticator

    _holder(holder)
    rows = []
    now = timezone.now()
    from apps.departments.families.models import FamilyMembership

    members = FamilyMembership.objects.filter(status=FamilyMembership.MembershipStatus.ACTIVE, is_archived=False).values_list("person_id", flat=True)
    for account in _family_accounts(person_ids).filter(is_active=True, realm="family", person_id__in=members).order_by("person__legal_name"):
        person = account.person
        child = bool(person and is_minor(person))
        totp = TotpAuthenticator.objects.filter(account=account).first()
        on = bool(totp and totp.is_confirmed)
        last_password = AuthenticationEvent.objects.filter(
            account=account, event_type__in=["password_changed", "password_reset"]).order_by("-created_at").first()
        due = account.two_step_due_at
        state = "on" if on else "exempt" if child or not two_step.applies(account) else (
            "overdue" if due and due <= now else "due" if due else "not_set")
        rows.append({
            "person_id": str(account.person_id) if account.person_id else None, "name": _name(account),
            "username": account.username, "child": child, "two_step": state, "due_at": due,
            "backup_codes_left": MfaRecoveryCode.objects.filter(account=account, used_at__isnull=True).count() if on else 0,
            # None when it has never been changed: the join date isn't a password change.
            "password_changed_at": last_password.created_at if last_password else None,
            "phones": RegisteredDevice.objects.filter(account=account, status=RegisteredDevice.Status.AUTHORISED).count(),
        })
    return rows


def nudge(*, holder, person_id) -> dict:
    _holder(holder)
    account = _family_accounts([person_id]).filter(is_active=True).first()
    if account is None:
        raise ValidationPlatformError("No app account for that person.")
    if not two_step.applies(account):
        raise ValidationPlatformError("Two-step sign-in isn't required for them.")
    if two_step.is_on(account):
        raise ValidationPlatformError("They already have two-step sign-in on.")
    two_step.ensure_deadline(account, notify=False)
    two_step.remind(account, by=holder)
    _audit(holder, "two_step_reminder", f"Reminded {_name(account)} to turn on two-step sign-in.", "UserAccount", account.id)
    return {"due_at": account.two_step_due_at}


# ---------------------------------------------------------------- sign-in alerts

def alerts(*, holder, person_ids=None, days: int = 30, problems_only: bool = False) -> list[dict]:
    _holder(holder)
    since = timezone.now() - datetime.timedelta(days=max(1, min(int(days or 30), 365)))
    qs = AuthenticationEvent.objects.filter(created_at__gte=since, event_type__in=list(ALERT_KINDS)).select_related(
        "account__person", "device").order_by("-created_at")
    if problems_only:
        qs = qs.filter(event_type__in=list(PROBLEMS))
    accounts = {a.username.lower(): a for a in _family_accounts()}
    # The console's own sign-ins stay on "This console", even failed ones with no account attached.
    from apps.platform.identity.models import UserAccount

    console_names = {u.lower() for u in UserAccount.objects.filter(is_console_holder=True).values_list("username", flat=True)}
    wanted = None if person_ids is None else {str(p) for p in person_ids}
    out = []
    from .services import is_locked_out

    locked: dict[str, bool] = {}
    for e in qs[:2000]:
        account = e.account or accounts.get(str((e.details or {}).get("username", "")).lower())
        if account is not None and account.is_console_holder:
            continue
        if account is None and str((e.details or {}).get("username", "")).lower() in console_names:
            continue
        pid = str(account.person_id) if account and account.person_id else None
        if wanted is not None and pid not in wanted:
            continue
        out.append({
            "id": str(e.id), "kind": e.event_type, "label": ALERT_KINDS[e.event_type], "problem": e.event_type in PROBLEMS,
            "person_id": pid, "name": _name(account) if account else None,
            "username": account.username if account else (e.details or {}).get("username"),
            "device": e.device.device_label if e.device_id else None, "ip_address": e.ip_address, "at": e.created_at,
        })
        if e.event_type == "login_locked_out":
            name = out[-1]["username"] or ""
            if name not in locked:
                locked[name] = bool(name) and is_locked_out(name)
            out[-1]["still_locked"] = locked[name]
        if len(out) >= 300:
            break
    return out


def unlock(*, holder, person_id, password: str, request) -> None:
    _guard(holder, password, request)
    account = _family_accounts([person_id]).first()
    if account is None:
        raise ValidationPlatformError("No app account for that person.")
    from .services import is_locked_out

    if not is_locked_out(account.username):
        raise ValidationPlatformError("They aren't locked out now: the lockout has ended or was already cleared.")
    AuthenticationEvent.objects.create(account=account, event_type="lockout_cleared", success=True,
                                       details={"username": account.username, "by": "console"})
    _audit(holder, "lockout_cleared", f"Cleared the sign-in lockout for {_name(account)}.", "UserAccount", account.id)
    _tell(account, "You can sign in again", "The family affairs manager cleared the lockout after failed sign-ins.")
