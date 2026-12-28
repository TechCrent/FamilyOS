"""The daily limit for people who also have the Android app, where the family sets one (ADR 0007)."""

from __future__ import annotations

import datetime

from django.db.models import F
from django.utils import timezone

from .models import WebAccess, WebDayUse, WebSettings

COUNT_EVERY = 15  # seconds: a busy page doesn't write to the database on every request


def has_phone_app(account) -> bool:
    from apps.platform.authn.models import RegisteredDevice

    return RegisteredDevice.objects.filter(
        account=account, status=RegisteredDevice.Status.AUTHORISED, web_links__isnull=True).exists()


def daily_seconds(account) -> int | None:
    """Seconds allowed today, or None for no limit."""
    if not has_phone_app(account):
        return None
    own = WebAccess.objects.filter(account=account).values_list("daily_minutes", flat=True).first()
    minutes = own if own is not None else WebSettings.current().daily_minutes
    return None if minutes is None else minutes * 60


def used_today(account) -> int:
    return WebDayUse.objects.filter(account=account, day=timezone.localdate()).values_list("seconds", flat=True).first() or 0


def status(account) -> dict | None:
    allowed = daily_seconds(account)
    if allowed is None:
        return None
    return {"allowed_seconds": allowed, "left_seconds": max(0, allowed - used_today(account))}


def count_use(account, *, longest_gap: int) -> None:
    """Add the time since this person last did something, in any browser. A gap longer than the lock time was not use.
    The update only goes through if nobody else counted the same stretch first, so nothing is counted twice."""
    now = timezone.now()
    day = timezone.localdate()
    row, created = WebDayUse.objects.get_or_create(account=account, day=day, defaults={"counted_to": now})
    if created:
        return
    gap = (now - row.counted_to).total_seconds()
    if gap < COUNT_EVERY:
        return
    WebDayUse.objects.filter(pk=row.pk, counted_to=row.counted_to).update(
        seconds=F("seconds") + (int(gap) if gap <= longest_gap else 0), counted_to=now)


def forget_old(keep_days: int = 31) -> int:
    return WebDayUse.objects.filter(day__lt=timezone.localdate() - datetime.timedelta(days=keep_days)).delete()[0]
