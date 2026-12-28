"""Connecting and disconnecting the optional Google Calendar link (the sync itself is google_sync.py).

How a connection is made, and why it is safe:
 1. The signed-in app asks to start (after a fresh password check). We keep a random `state`, bound to the account, the
    family and that very session, plus a `claim` secret that only goes back to that app. The app opens Google in the
    phone's browser, which has no session of ours.
 2. Google sends the browser to our fixed address with the `state`. It works once, within ten minutes; the result is
    only parked, encrypted, as pending. Nobody is connected yet, so a stranger who finishes someone's flow, or gets
    someone to finish theirs, gains nothing.
 3. The app that started it sends the `claim`, from the same session. Only then does the connection become active.
"""

from __future__ import annotations

import datetime
import hashlib
import secrets

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.authz.services import has_active_membership
from apps.platform.common import crypto
from apps.platform.common.exceptions import (
    PermissionDeniedError,
    ValidationPlatformError,
)

from . import google_api as api
from .google_models import (
    REFRESH_PURPOSE,
    VERIFIER_PURPOSE,
    GoogleAuthState,
    GoogleCalendarLink,
    GoogleEventMap,
)
from .services import _at_least, visible_calendars

STATE_MINUTES = 10
CLAIM_MINUTES = 10
STARTS_PER_HOUR = 10
CALENDAR_NAME = "Family"
NOT_AVAILABLE = "Google Calendar is not set up."
TRY_AGAIN = "That did not work. Start again."


class GooglePending(ValidationPlatformError):
    """The person has not finished in Google yet: the app asks again in a moment."""

    code = "google_pending"


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _require(account, family_group) -> None:
    if not api.configured():
        raise PermissionDeniedError(NOT_AVAILABLE)
    if account.realm != "family" or not has_active_membership(person=account.person, family_group=family_group):
        raise PermissionDeniedError("Only family members can do this.")


def get_link(account, family_group) -> GoogleCalendarLink | None:
    return GoogleCalendarLink.objects.filter(account=account, family_group=family_group).first()


def addable_calendars(account, family_group) -> list:
    """The calendars this person may add events to: the only ones a new Google event may land on."""
    return [c for c, level in visible_calendars(account=account, family_group=family_group) if _at_least(level, "edit")]


def status(account, family_group) -> dict:
    if not api.configured():
        return {"available": False}
    link = get_link(account, family_group)
    on = link is not None and link.status != GoogleCalendarLink.Status.STOPPED
    state = "off" if not on else ("needs_reconnect" if link.status == GoogleCalendarLink.Status.NEEDS_RECONNECT else "on")
    default = link.default_calendar if on and link.default_calendar and not link.default_calendar.is_archived else None
    return {
        "available": True, "state": state, "last_synced_at": link.last_synced_at if on else None,
        "problem": bool(on and state == "on" and link.failures),
        "default_calendar": {"id": str(default.id), "name": default.name} if default else None,
        "calendars": [{"id": str(c.id), "name": c.name} for c in addable_calendars(account, family_group)] if on else [],
    }


def _audit(account, family_group, action, summary, link_id) -> None:
    record_audit(department="D08", action=action, summary=summary, actor=account, family_group=family_group,
                 object_type="GoogleCalendarLink", object_id=str(link_id), metadata={})


# --- 1. start ---------------------------------------------------------------------------------------------------------------


def start(*, account, family_group, session, request) -> dict:
    _require(account, family_group)
    key = f"gcal-start-{account.id}"
    cache.add(key, 0, timeout=3600)
    try:
        used = cache.incr(key)
    except ValueError:
        used = 1
        cache.set(key, 1, timeout=3600)
    if used > STARTS_PER_HOUR:
        raise ValidationPlatformError("Too many tries. Wait a while and try again.")
    GoogleAuthState.objects.filter(expires_at__lt=timezone.now() - datetime.timedelta(hours=1)).delete()
    state, claim, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(32), api.new_verifier()
    redirect = api.redirect_uri(request)
    GoogleAuthState.objects.create(
        account=account, family_group=family_group, session=session, state_hash=_hash(state), claim_hash=_hash(claim),
        verifier_encrypted=crypto.encrypt(verifier, VERIFIER_PURPOSE), redirect_uri=redirect,
        expires_at=timezone.now() + datetime.timedelta(minutes=STATE_MINUTES))
    return {"url": api.auth_url(state=state, verifier=verifier, redirect=redirect), "claim": claim,
            "expires_in": STATE_MINUTES * 60}


# --- 2. Google comes back (no sign-in: the browser has none) ---------------------------------------------------------


def finish_callback(*, state: str, code: str) -> None:
    """Park what Google sent. Silent about every outcome: the page the person sees is the same either way."""
    now = timezone.now()
    row = GoogleAuthState.objects.filter(state_hash=_hash(state or ""), used_at__isnull=True, expires_at__gt=now).first()
    if row is None:
        return
    # Single use: whoever flips this first, once, is the only one who goes on.
    if not GoogleAuthState.objects.filter(pk=row.pk, used_at__isnull=True).update(used_at=now):
        return
    if not code:
        GoogleAuthState.objects.filter(pk=row.pk).update(result="failed")
        return
    try:
        refresh = api.exchange_code(code=code, verifier=crypto.decrypt(row.verifier_encrypted, VERIFIER_PURPOSE), redirect=row.redirect_uri)
    except api.GoogleError:
        GoogleAuthState.objects.filter(pk=row.pk).update(result="failed")
        return
    GoogleAuthState.objects.filter(pk=row.pk).update(
        result="ok", verifier_encrypted="", pending_refresh_encrypted=crypto.encrypt(refresh, REFRESH_PURPOSE),
        pending_until=now + datetime.timedelta(minutes=CLAIM_MINUTES))


# --- 3. the app claims it ---------------------------------------------------------------------------------------------------


def _claimable(account, family_group, session, claim: str) -> GoogleAuthState:
    now = timezone.now()
    row = GoogleAuthState.objects.filter(claim_hash=_hash(claim or ""), claimed_at__isnull=True).first()
    if (row is None or row.account_id != account.id or row.family_group_id != family_group.id
            or row.session_id != getattr(session, "id", None)):
        raise PermissionDeniedError(TRY_AGAIN)
    if row.used_at is None:
        if row.expires_at < now:
            raise ValidationPlatformError(TRY_AGAIN)
        raise GooglePending("Not finished yet. Finish in Google, then come back.")
    if row.result != "ok" or row.pending_until is None or row.pending_until < now:
        raise ValidationPlatformError(TRY_AGAIN)
    return row


def claim(*, account, family_group, session, claim: str) -> GoogleCalendarLink:
    _require(account, family_group)
    row = _claimable(account, family_group, session, claim)
    if not GoogleAuthState.objects.filter(pk=row.pk, claimed_at__isnull=True).update(claimed_at=timezone.now()):
        raise PermissionDeniedError(TRY_AGAIN)
    refresh = crypto.decrypt(row.pending_refresh_encrypted, REFRESH_PURPOSE)
    GoogleAuthState.objects.filter(pk=row.pk).update(pending_refresh_encrypted="")
    link = get_link(account, family_group) or GoogleCalendarLink(account=account, family_group=family_group)
    api.forget_access_token(link.id)
    try:
        calendar_id = _calendar_for(link, refresh)
    except api.GoogleError as exc:
        api.revoke(refresh)
        raise ValidationPlatformError("Could not reach Google. Try again.") from exc
    with transaction.atomic():
        link.refresh_token_encrypted = crypto.encrypt(refresh, REFRESH_PURPOSE)
        link.google_calendar_id = calendar_id
        link.status = GoogleCalendarLink.Status.ACTIVE
        link.failures, link.last_error = 0, ""
        link.connected_at, link.next_sync_at = timezone.now(), timezone.now()
        link.save()
    api.forget_access_token(link.id)
    _audit(account, family_group, "calendar.google_connected", "Connected a Google calendar", link.id)
    return link


def _calendar_for(link: GoogleCalendarLink, refresh: str) -> str:
    """Keep the Family calendar already made if it is still there, otherwise make it (and start the copying afresh)."""
    if not link._state.adding and link.google_calendar_id:
        try:
            api.call(link, refresh, "GET", f"/calendars/{link.google_calendar_id}")
            return link.google_calendar_id
        except api.NotFound:
            pass
        except api.InvalidGrant:
            raise
    if not link._state.adding:
        GoogleEventMap.objects.filter(link=link).delete()
        link.sync_token = ""
    made = api.call(link, refresh, "POST", "/calendars", body={"summary": CALENDAR_NAME, "description": "Your family calendar."})
    return str(made["id"])


# --- choices and ending it ----------------------------------------------------------------------------------------------


def set_default_calendar(*, account, family_group, calendar_id) -> GoogleCalendarLink:
    link = get_link(account, family_group)
    if link is None or link.status == GoogleCalendarLink.Status.STOPPED:
        raise ValidationPlatformError("Connect Google Calendar first.")
    if calendar_id in (None, ""):
        link.default_calendar = None
    else:
        chosen = next((c for c in addable_calendars(account, family_group) if str(c.id) == str(calendar_id)), None)
        if chosen is None:
            raise ValidationPlatformError("Choose a calendar you can add events to.")
        link.default_calendar = chosen
    link.save(update_fields=["default_calendar", "updated_at"])
    return link


def disconnect(*, account, family_group, remove_calendar: bool = False) -> None:
    link = get_link(account, family_group)
    if link is None:
        return
    end_link(link, remove_calendar=remove_calendar)
    _audit(account, family_group, "calendar.google_disconnected", "Disconnected a Google calendar", link.id)


def end_link(link: GoogleCalendarLink, *, remove_calendar: bool = False) -> None:
    """Withdraw our permission at Google, then forget the token and every mapping. Google being unreachable doesn't
    stop the person leaving: our side is always cleared."""
    token = ""
    if link.refresh_token_encrypted:
        try:
            token = crypto.decrypt(link.refresh_token_encrypted, REFRESH_PURPOSE)
        except Exception:  # noqa: BLE001 - an unreadable token is as good as none
            token = ""
    if token and remove_calendar and link.google_calendar_id:
        try:
            api.call(link, token, "DELETE", f"/calendars/{link.google_calendar_id}")
        except api.GoogleError:
            pass
    if token:
        api.revoke(token)
    api.forget_access_token(link.id)
    GoogleEventMap.objects.filter(link=link).delete()
    link.delete()
    GoogleAuthState.objects.filter(account=link.account, family_group=link.family_group).delete()


def stop_for_good(link: GoogleCalendarLink) -> None:
    """The person left, was suspended or can no longer sign in: stop copying and let go of the permission."""
    end_link(link)
