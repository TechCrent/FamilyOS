"""How something repeats: every day, week, month or year, or every few of them; on chosen weekdays; until a last day or
for good. One rule for tasks and reminders. Events have their own dates (calendars/planning.py), which also
skip a month without the day; here a month without the day uses its last one, so nothing due is left out."""

from __future__ import annotations

import calendar
import datetime

from .exceptions import ValidationPlatformError

FREQUENCIES = ("daily", "weekly", "monthly", "yearly")
MOST_APART = 52
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
UNITS = {"daily": "day", "weekly": "week", "monthly": "month", "yearly": "year"}


def _day(value) -> datetime.date | None:
    if not value:
        return None
    if isinstance(value, datetime.date):
        return value
    try:
        return datetime.date.fromisoformat(str(value))
    except ValueError as exc:
        raise ValidationPlatformError("Give the last day as a date.") from exc


def clean(*, first: datetime.date, frequency, interval=1, weekdays=None, until=None) -> dict:
    """{frequency, interval, weekdays, until} from what was sent, or a plain reason it can't be used."""
    if frequency not in FREQUENCIES:
        raise ValidationPlatformError("Choose daily, weekly, monthly or yearly.")
    try:
        every = int(interval or 1)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValidationPlatformError(f"Repeat every 1 to {MOST_APART} periods.") from exc
    if not 1 <= every <= MOST_APART:
        raise ValidationPlatformError(f"Repeat every 1 to {MOST_APART} periods.")
    days = weekdays or []
    if not isinstance(days, (list, tuple)) or any(type(d) is not int or not 0 <= d <= 6 for d in days):
        raise ValidationPlatformError("Choose the days of the week.")
    if days and frequency != "weekly":
        raise ValidationPlatformError("Days of the week are for something that repeats every week.")
    last = _day(until)
    if last is not None and last < first:
        raise ValidationPlatformError("The last day can't be before the first.")
    return {"frequency": frequency, "interval": every, "weekdays": sorted(set(days)), "until": last}


def _months(first: datetime.date, months: int) -> datetime.date:
    y, m = divmod(first.month - 1 + months, 12)
    year, month = first.year + y, m + 1
    return first.replace(year=year, month=month, day=min(first.day, calendar.monthrange(year, month)[1]))


def next_after(*, first: datetime.date, after: datetime.date, frequency: str, interval: int = 1, weekdays=None,
               until: datetime.date | None = None) -> datetime.date | None:
    """The first day it falls on after `after`. None once the last day has passed. `first` itself always counts, even
    when it isn't one of the chosen weekdays."""
    if after < first:
        found = first
    elif frequency == "daily":
        found = first + datetime.timedelta(days=((after - first).days // interval + 1) * interval)
    elif frequency == "weekly":
        days = sorted(set(weekdays or [first.weekday()]))
        monday = first - datetime.timedelta(days=first.weekday())
        week = (after - monday).days // 7 // interval * interval
        found = next(d for w in (week, week + interval) for d in (monday + datetime.timedelta(weeks=w, days=x) for x in days) if d > after)
    else:
        step = interval * (12 if frequency == "yearly" else 1)
        n = max(((after.year - first.year) * 12 + after.month - first.month) // step, 0)
        while _months(first, n * step) <= after:
            n += 1
        found = _months(first, n * step)
    return None if until is not None and found > until else found


def said(*, frequency: str, interval: int = 1, weekdays=None, until: datetime.date | None = None) -> str:
    """In words: "Every week on Mon, Wed, until 3 Mar 2027"."""
    unit = UNITS[frequency]
    text = f"Every {unit}" if interval == 1 else f"Every {interval} {unit}s"
    if weekdays:
        text += " on " + ", ".join(DAYS[d] for d in sorted(set(weekdays)))
    if until is not None:
        text += f", until {until.day} {until:%b %Y}"
    return text
