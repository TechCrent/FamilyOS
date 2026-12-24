"""Stage 7b: the person's call history on their own phone (ADR 0005,
addition C19-C22). With "Read my calls" on, the AI asks for the calls it needs (tools/calls.py: dates, and a name or
number and the kind of call); the FamilyAI app reads its call log, keeps only the matching calls and asks the same
question again with them. The whole log never leaves the phone.

The calls are used for that one answer and never stored or remembered. The answer keeps, for each call it used,
who and when (so the person can see which call it was)."""

from __future__ import annotations

import datetime
import re

from django.utils import timezone

from apps.platform.common.exceptions import ValidationPlatformError

from .providers import Source

MAX_CALLS = 50
MAX_DAYS = 93
KIND = "PhoneCall"
KINDS = {"incoming", "outgoing", "missed", "rejected", "any"}


def _clean(value, limit: int) -> str:
    return re.sub(r"[\x00-\x1f\x7f]", " ", str(value or ""))[:limit].strip()


def _minutes(seconds) -> str:
    try:
        s = max(int(seconds), 0)
    except (TypeError, ValueError):
        return ""
    return f"{s // 60} min {s % 60} s" if s >= 60 else f"{s} s"


def sources_from(raw) -> list[Source]:
    """The calls as sources C1, C2..., newest first as the phone sent them."""
    if raw in (None, ""):
        return []
    if not isinstance(raw, list):
        raise ValidationPlatformError("The calls couldn't be read.")
    out = []
    for item in raw[:MAX_CALLS]:
        if not isinstance(item, dict):
            continue
        name, number = _clean(item.get("name"), 60), _clean(item.get("number"), 30)
        kind = item.get("kind") if item.get("kind") in KINDS - {"any"} else "other"
        if not (name or number):
            name = "Unknown number"
        try:
            at = timezone.localtime(datetime.datetime.fromtimestamp(int(item.get("at")) / 1000, tz=datetime.timezone.utc))
            when = f"{at:%a %d %b %Y %H:%M}"
        except (TypeError, ValueError, OverflowError, OSError):
            when = "unknown time"
        who = f"{name} ({number})" if name and number else (name or number)
        took = _minutes(item.get("seconds")) if kind in {"incoming", "outgoing"} else ""
        out.append(Source(ref=f"C{len(out) + 1}", type=KIND, id="", title=f"{name or number}, {kind}, {when}"[:200],
                          text=f"{kind.capitalize()} call, {who}, {when}" + (f", {took}" if took else "")))
    return out


def parse_query(raw) -> dict | None:
    """The calls the phone looked for, as the app sends them back: {"from", "to", "who", "kind"}."""
    if not isinstance(raw, dict):
        return None
    try:
        start = datetime.date.fromisoformat(str(raw.get("from"))[:10])
        end = datetime.date.fromisoformat(str(raw.get("to"))[:10])
    except ValueError:
        return None
    if start > end:
        return None
    kind = raw.get("kind") if raw.get("kind") in KINDS else "any"
    return {"from": start.isoformat(), "to": end.isoformat(), "who": _clean(raw.get("who"), 60), "kind": kind}


INSTRUCTIONS = """

You can also look in the person's call history on their phone with my_calls: who called them, whom they called, \\
missed calls, when and for how long. Ask only for the calls the question needs (dates, and a name or number and \\
the kind of call when you know them). Calls come as sources with refs like "C1"; cite every call you use by its ref. \\
To call someone back, prepare a call card with their number from the call."""
