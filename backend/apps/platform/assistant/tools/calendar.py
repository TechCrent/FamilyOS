"""Upcoming events: the calendar's own `list_events`, with each event's visibility (a "busy" event shows only its
time, as in the Calendar screen)."""

from __future__ import annotations

import datetime

from django.utils import timezone

from . import Row, respond

AREA = "Calendar"


def upcoming_events(ctx, days: int = 14) -> str:
    """Events on the calendars this person can see, from now for the next few days.

    Args:
        days: How many days ahead to look, 1 to 120. Default 14.
    """
    from apps.departments.calendars.services import list_events

    deps = ctx.deps
    days = max(1, min(int(days or 14), 120))
    start = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + datetime.timedelta(days=days)
    found = list_events(account=deps.account, family_group=deps.family_group, start=start, end=end)
    rows = []
    for event, visibility, _edit in sorted(found, key=lambda x: x[0].starts_at)[:200]:
        when = timezone.localtime(event.starts_at)
        stamp = f"{when:%a %d %b %Y}" if event.all_day else f"{when:%a %d %b %Y %H:%M}"
        if visibility == "busy":
            # A time slot, not a record the person can open: no id, so nothing about it is looked up again.
            rows.append(Row(type="Busy", id="", title="Busy",
                            text=f"{stamp}: busy (details are private)"))
            continue
        text = f"{stamp}: {event.title}"
        if event.location:
            text += f" at {event.location}"
        if getattr(event, "calendar", None) is not None:
            text += f" (calendar: {event.calendar.name})"
        if event.description:
            text += f"\n{event.description[:300]}"
        rows.append(Row(type="Event", id=str(event.id), title=event.title, text=text))
    return respond(ctx, tool="upcoming_events", area=AREA, rows=rows,
                   empty=f"No events this person can see in the next {days} days.")
