"""Upcoming events: the calendar's own `list_events`, with each event's visibility (a "busy" event shows only its
time, as in the Calendar screen)."""

from __future__ import annotations

import datetime

from django.utils import timezone

from . import Row, respond

AREA = "Calendar"


def _how_far(when) -> str:
    """How far off it is by the person's own days, said here so the AI never works it out."""
    days = (when.date() - timezone.localdate()).days
    return {-1: "yesterday", 0: "today", 1: "tomorrow"}.get(days, f"in {days} days" if days > 0 else f"{-days} days ago")


def upcoming_events(ctx, days: int = 14, offset: int = 0) -> str:
    """Events on the calendars this person can see, from now for the next few days.

    Args:
        days: How many days ahead to look, 1 to 120. Default 14.
        offset: Where the list continues, when an earlier answer said it was cut.
    """
    from apps.departments.calendars.services import list_events

    deps = ctx.deps
    days = max(1, min(int(days or 14), 120))
    start = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + datetime.timedelta(days=days)
    found = list_events(account=deps.account, family_group=deps.family_group, start=start, end=end)
    rows = []
    for event, visibility, _edit in sorted(found, key=lambda x: x[0].starts_at):
        when = timezone.localtime(event.starts_at)
        stamp = f"{when:%a %d %b %Y}" if event.all_day else f"{when:%a %d %b %Y %H:%M}"
        stamp += f" ({_how_far(when)})"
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
    return respond(ctx, tool="upcoming_events", area=AREA, rows=rows, offset=offset,
                   empty=f"No events this person can see in the next {days} days.")


def birthdays(ctx, days: int = 366, name: str = "") -> str:
    """Family birthdays coming up, soonest first, by day and month only: whose is next, who has one this month, when a
    person's is. The year and the age are never known here. They are not events, so other calendar lookups leave them out.

    Args:
        days: How many days ahead to look from today, 1 to 366. Default a whole year.
        name: Only this person's, by name as said. Empty for everyone.
    """
    from apps.departments.calendars.birthdays import events_between
    from apps.departments.families.services import has_active_membership

    from ..matching import best
    from .people import family_members

    deps = ctx.deps
    today = timezone.localdate()
    found = []
    if has_active_membership(person=deps.account.person, family_group=deps.family_group):
        # A birthday is a day, not a moment: the days are the person's own, never moved by their time zone.
        start = datetime.datetime.combine(today, datetime.time.min, tzinfo=datetime.timezone.utc)
        found = events_between(deps.family_group, start, start + datetime.timedelta(days=max(1, min(int(days or 366), 366))))
    if name.strip():
        chosen, _ = best(name, [(str(p.id), names) for p, names, _m in family_members(deps.account, deps.family_group)])
        found = [e for e in found if e["people"][0]["person_id"] in chosen]
    rows = []
    for e in found:
        away = (e["starts_at"].date() - today).days
        far = {0: "today", 1: "tomorrow"}.get(away, f"in {away} days")
        rows.append(Row(type="Birthday", id="", title=e["title"], text=f"{e['starts_at']:%a %d %b} ({far}): {e['title']}"))
    return respond(ctx, tool="birthdays", area=AREA, rows=rows, paged=False,
                   empty="No birthday this person can see fits that. Some people's aren't recorded or are kept private.")
