"""Writing iCalendar (RFC 5545) text: escaping, line folding, dates and time zones.

Nothing here knows about the family's data; feed_build.py decides what goes in.
"""

from __future__ import annotations

import datetime
import re
from zoneinfo import ZoneInfo

UTC = datetime.timezone.utc
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
FOLD_AT = 75  # octets per line, not counting the line break


def text(value) -> str:
    """A TEXT value: backslash, semicolon, comma and line breaks escaped; other control characters dropped."""
    value = _CONTROL.sub("", str(value or "")).replace("\r\n", "\n").replace("\r", "\n")
    return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def fold(line: str) -> str:
    """Lines over 75 octets continue on the next line after a space. Never splits a multi-byte character."""
    if len(line.encode("utf-8")) <= FOLD_AT:
        return line
    out, current, size = [], "", 0
    for ch in line:
        width = len(ch.encode("utf-8"))
        limit = FOLD_AT if not out else FOLD_AT - 1  # continuation lines start with a space
        if size + width > limit:
            out.append(current)
            current, size = "", 0
        current += ch
        size += width
    out.append(current)
    return "\r\n ".join(out)


def render(lines: list[str]) -> str:
    return "".join(fold(line) + "\r\n" for line in lines)


def utc_stamp(value: datetime.datetime) -> str:
    return value.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def local_stamp(value: datetime.datetime, tz: str) -> str:
    return value.astimezone(ZoneInfo(tz)).strftime("%Y%m%dT%H%M%S")


def day_stamp(value: datetime.date) -> str:
    return value.strftime("%Y%m%d")


def when(name: str, value: datetime.datetime, *, all_day: bool, tz: str, zoned: bool, zones: set) -> str:
    """One DTSTART/DTEND/RECURRENCE-ID/EXDATE line. An all-day value is a date in the event's own zone; a repeating
    event keeps its local time (TZID, so daylight saving moves it correctly); anything else is in UTC."""
    if all_day:
        return f"{name};VALUE=DATE:{day_stamp(value.astimezone(ZoneInfo(tz)).date())}"
    if zoned:
        zones.add(tz)
        return f"{name};TZID={tz}:{local_stamp(value, tz)}"
    return f"{name}:{utc_stamp(value)}"


def until(value: datetime.date, *, all_day: bool, tz: str, start: datetime.datetime) -> str:
    """The last day of a repeat. For a timed event it is the end of that local day in UTC; a DATE for all-day."""
    if all_day:
        return day_stamp(value)
    end = datetime.datetime.combine(value, datetime.time(23, 59, 59), tzinfo=ZoneInfo(tz))
    return utc_stamp(end)


def _offset(value: datetime.timedelta) -> str:
    total = int(value.total_seconds())
    sign = "+" if total >= 0 else "-"
    total = abs(total)
    return f"{sign}{total // 3600:02d}{total % 3600 // 60:02d}"


def vtimezone(name: str, years: range) -> list[str]:
    """A VTIMEZONE listing every change of offset in `years`, as plain one-off onsets (valid, and every calendar app can
    read it). Apps that know the name use their own rules anyway."""
    zone = ZoneInfo(name)
    first = datetime.datetime(years.start, 1, 1, tzinfo=UTC)
    last = datetime.datetime(years.stop, 1, 1, tzinfo=UTC)
    state = first.astimezone(zone)
    lines = ["BEGIN:VTIMEZONE", f"TZID:{name}"]

    def part(kind, onset_local, before, after, label):
        lines.extend([f"BEGIN:{kind}", f"DTSTART:{onset_local:%Y%m%dT%H%M%S}", f"TZOFFSETFROM:{_offset(before)}",
                      f"TZOFFSETTO:{_offset(after)}", f"TZNAME:{text(label)}", f"END:{kind}"])

    kind = "DAYLIGHT" if state.dst() else "STANDARD"
    part(kind, datetime.datetime(1970, 1, 1), state.utcoffset(), state.utcoffset(), state.tzname())
    cursor = first
    while cursor < last:
        nxt = cursor + datetime.timedelta(hours=6)
        before, after = cursor.astimezone(zone), nxt.astimezone(zone)
        if before.utcoffset() != after.utcoffset():
            # The change happened inside this 6-hour step; find the hour.
            step = cursor
            while step.astimezone(zone).utcoffset() == before.utcoffset():
                step += datetime.timedelta(minutes=15)
            now = step.astimezone(zone)
            onset = (step + before.utcoffset()).replace(tzinfo=None)
            part("DAYLIGHT" if now.dst() else "STANDARD", onset, before.utcoffset(), now.utcoffset(), now.tzname())
        cursor = nxt
    lines.append("END:VTIMEZONE")
    return lines
