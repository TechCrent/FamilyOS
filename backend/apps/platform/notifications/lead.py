"""When a reminder comes: the day before, 2 hours before, 10 minutes before and at the time itself,
unless someone chose other times. Something with only a date is reminded the day before and that morning.

Times are kept as whole minutes before. None means nobody chose, so the usual times apply; [] means none at all."""

from __future__ import annotations

import datetime

from apps.platform.common.exceptions import ValidationPlatformError

DAY = 1440
USUAL = (DAY, 120, 10, 0)
USUAL_DAYS = (DAY, 0)  # for something with only a date
CHOICES = (10080, 2880, DAY, 180, 120, 60, 30, 15, 10, 0)
MOST = 5
FURTHEST = 40320  # four weeks
MORNING = datetime.time(8, 0)
# These two come through quiet hours, for reminders the person set themselves.
THROUGH_QUIET = 10


def clean(minutes) -> list[int] | None:
    """A chosen list, longest first; None goes back to the usual times."""
    if minutes is None:
        return None
    if not isinstance(minutes, list) or not all(isinstance(m, int) and not isinstance(m, bool) and 0 <= m <= FURTHEST for m in minutes):
        raise ValidationPlatformError("Each reminder is 0 to 40320 minutes (four weeks) before.")
    if len(set(minutes)) > MOST:
        raise ValidationPlatformError(f"Up to {MOST} reminders.")
    return sorted(set(minutes), reverse=True)


def times(chosen, *, dated: bool = False) -> list[int]:
    if chosen is None:
        return list(USUAL_DAYS if dated else USUAL)
    return list(chosen)


def _span(m: int) -> str:
    for size, word in ((10080, "week"), (DAY, "day"), (60, "hour"), (1, "minute")):
        if m % size == 0:
            return f"{m // size} {word}{'' if m == size else 's'}"
    return f"{m} minutes"


def before(m: int, *, dated: bool = False) -> str:
    """"10 minutes before", "at the time"."""
    if m == 0:
        return "that morning" if dated else "at the time"
    return f"{_span(m)} before"


def ahead(m: int, *, dated: bool = False) -> str:
    """"in 10 minutes", "now"."""
    if m == 0:
        return "today" if dated else "now"
    return "tomorrow" if dated and m == DAY else f"in {_span(m)}"


def said(minutes, *, dated: bool = False) -> str:
    words = [before(m, dated=dated) for m in minutes]
    return "None" if not words else words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


def due_at(start: datetime.datetime, m: int, *, dated: bool = False) -> datetime.datetime:
    """When the reminder `m` minutes before `start` comes. With only a date, whole days before come in the morning.
    `start` is in the zone it's meant in."""
    if dated and m % DAY == 0:
        day = start.date() - datetime.timedelta(days=m // DAY)
        return datetime.datetime.combine(day, MORNING, tzinfo=start.tzinfo)
    return (start.astimezone(datetime.timezone.utc) - datetime.timedelta(minutes=m)).astimezone(start.tzinfo)


def comes_now(due: datetime.datetime, m: int, now: datetime.datetime, *, dated: bool = False) -> bool:
    """Due, and not so late (after the server was down) that what it says would be wrong."""
    late = 240 if dated else 15 if m == 0 else min(30, max(1, m * 4 // 5))
    return due <= now < due + datetime.timedelta(minutes=late)
