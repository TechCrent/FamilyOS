"""The asking person's own time zone (their saved notification preference), so a time they type or say, and the times
shown back, are theirs and not the server's (UTC). For someone who lives on UTC nothing changes.

`in_zone(account)` makes Django's own current zone theirs while it runs, which is what `moment`, `when`, `local`, the
tools' `localtime`/`localdate` and every date check read."""

from __future__ import annotations

import contextlib
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.utils import timezone


def zone_of(account) -> ZoneInfo:
    """Their saved zone; UTC when none, unknown or no account."""
    if account is None:
        return ZoneInfo("UTC")
    from apps.platform.notifications.services import _local_zone, get_or_create_preferences

    try:
        return _local_zone(get_or_create_preferences(account=account))
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def in_zone(account):
    return timezone.override(zone_of(account))


def run_in_zone(fn):
    """For a function that takes `account=`: runs it in that person's zone."""
    import functools

    @functools.wraps(fn)
    def inner(*args, **kwargs):
        with contextlib.ExitStack() as stack:
            stack.enter_context(in_zone(kwargs.get("account")))
            return fn(*args, **kwargs)

    return inner


def now_line(account) -> str:
    """"(Now: Saturday 26 December 2026, 14:05, Africa/Nairobi.)": what the model sees of the date, in their zone."""
    zone = zone_of(account)
    now = timezone.now().astimezone(zone)
    return f"(Now: {now:%A %d %B %Y, %H:%M}, {zone.key}.)"
