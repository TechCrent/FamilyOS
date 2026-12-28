"""What a family event looks like as a Google event, and the other way: Google's copy read back as plain fields.

The same reader (`fields_of`) is used on what we send and on what Google returns, so "did the person really change it?"
is a simple comparison that cannot loop.
"""

from __future__ import annotations

import datetime
import hashlib
import json
from zoneinfo import ZoneInfo

from . import feed_build
from .services import S

PROPERTY = "fos"  # in extendedProperties.private: marks a Google event as made from a family event
TITLE_MAX, TEXT_MAX, PLACE_MAX = 255, 8000, 500


def _zone(event) -> ZoneInfo:
    try:
        return ZoneInfo(event.timezone or "UTC")
    except (KeyError, ValueError):
        return ZoneInfo("UTC")


def _when(event, moment, *, all_day: bool) -> dict:
    local = moment.astimezone(_zone(event))
    if all_day:
        return {"date": local.date().isoformat()}
    return {"dateTime": local.isoformat(), "timeZone": event.timezone or "UTC"}


def _exdate(event, moment) -> str:
    local = moment.astimezone(_zone(event))
    if event.all_day:
        return f"EXDATE;VALUE=DATE:{local:%Y%m%d}"
    return f"EXDATE;TZID={event.timezone or 'UTC'}:{local:%Y%m%dT%H%M%S}"


def status_of(event) -> str:
    return "tentative" if event.is_tentative or event.status in (S.PROPOSED, S.PENDING) else "confirmed"


def _base(event, *, full: bool, title: str, location: str, start, end) -> dict:
    out = {
        "summary": title if full else feed_build.BUSY,
        "start": _when(event, start, all_day=event.all_day), "end": _when(event, end, all_day=event.all_day),
        "status": status_of(event), "transparency": "opaque", "visibility": "default" if full else "private",
        "reminders": {"useDefault": False}, "extendedProperties": {"private": {PROPERTY: str(event.id)}},
        "description": (event.description if full else "")[:TEXT_MAX],
        "location": location[:PLACE_MAX] if full else "",
    }
    return out


def main_payload(event, *, full: bool) -> dict:
    out = _base(event, full=full, title=event.title, location=event.location, start=event.starts_at, end=event.ends_at)
    if event.repeats:
        lines = [feed_build._rrule(event)]
        for x in event.exceptions.all():
            if x.original_start is not None:  # cancelled or changed: the master skips that day
                lines.append(_exdate(event, x.original_start))
        out["recurrence"] = lines
    return out


def occurrence_payloads(event, *, full: bool) -> dict:
    """{key: payload} for each changed or added repeat that is not cancelled: they are sent as ordinary one-off events."""
    out: dict = {}
    for x in event.exceptions.all():
        if x.cancelled:
            continue
        start = x.starts_at or x.original_start
        if start is None:
            continue
        end = x.ends_at or (start + (event.ends_at - event.starts_at))
        payload = _base(event, full=full, title=x.title or event.title, location=x.location or event.location, start=start, end=end)
        out[x.id.hex] = payload
    return out


def google_id(event, key: str) -> str:
    """Google's rules: a to v and 0 to 9 only, 5 to 1024 long. Hex of our ids fits; "o" starts a repeat's own event."""
    return event.id.hex if key == "main" else "o" + key


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


# --- reading a Google event (ours or theirs) as plain fields --------------------------------------------------------------


def _moment(part: dict):
    if "date" in part:
        return "date", str(part["date"])
    raw = str(part.get("dateTime", ""))
    try:
        parsed = datetime.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return "", ""
    if parsed.tzinfo is None:
        zone = ZoneInfo(part.get("timeZone") or "UTC") if part.get("timeZone") else datetime.UTC
        parsed = parsed.replace(tzinfo=zone)
    return "time", parsed.astimezone(datetime.UTC).isoformat()


def fields_of(item: dict) -> dict:
    kind, start = _moment(item.get("start") or {})
    _, end = _moment(item.get("end") or {})
    return {"title": str(item.get("summary") or "").strip(), "description": str(item.get("description") or "").strip(),
            "location": str(item.get("location") or "").strip(), "all_day": kind == "date", "start": start, "end": end}


def fields_digest(item: dict) -> str:
    return digest(fields_of(item))
