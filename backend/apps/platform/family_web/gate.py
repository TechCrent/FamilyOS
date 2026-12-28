"""Checks made on every request from the web version, once its session is known (called by authentication.py)."""

from __future__ import annotations

from django.utils import timezone
from rest_framework import exceptions

from apps.platform.common.exceptions import WebTimeUpError

from . import allowed, limits
from .models import WebAccess, WebSettings

SURFACE = "family_web"
LOCK_SECONDS = 10 * 60
LONGEST_HOURS = 12
SHARED_LOCK_SECONDS = 5 * 60
SHARED_LONGEST_HOURS = 1
SIGNED_OUT = "You've been signed out. Sign in again."
TIME_UP = "You've used today's time on the web. You can carry on in the app on your phone."


def is_shared(session) -> bool:
    """A session on a shared computer is the only kind given an hour or less."""
    return bool(session.expires_at) and (session.expires_at - session.created_at).total_seconds() <= SHARED_LONGEST_HOURS * 3600 + 60


def lock_seconds(session) -> int:
    return SHARED_LOCK_SECONDS if is_shared(session) else LOCK_SECONDS


def is_allowed(account) -> bool:
    return bool(account.is_active and getattr(account, "realm", "family") == "family" and not account.is_console_holder
                and WebSettings.current().is_open and WebAccess.objects.filter(account=account, enabled=True).exists())


def check(session, path: str) -> None:
    if session.expires_at is None or session.expires_at <= timezone.now() or not is_allowed(session.account):
        session.revoke()
        raise exceptions.AuthenticationFailed(SIGNED_OUT)
    if not allowed.may_call(path):
        raise exceptions.PermissionDenied("This isn't available on the web.")


def check_time(session, path: str, *, in_use: bool) -> None:
    """Count this moment as use, then refuse if today's time is gone."""
    allowed_seconds = limits.daily_seconds(session.account)
    if allowed_seconds is None:
        return
    if in_use:
        limits.count_use(session.account, longest_gap=lock_seconds(session))
    if limits.used_today(session.account) >= allowed_seconds and not allowed.works_after_time_up(path):
        raise WebTimeUpError(TIME_UP)
