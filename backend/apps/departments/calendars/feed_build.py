"""What goes into a person's calendar link, worked out each time it is fetched.

Only what that person may see right now: the same checks as the calendar page. An event they may see only as
"busy", or whose organisers keep its details private, leaves as "Busy". Repeating events are one VEVENT with
RRULE, EXDATE for skipped days and a RECURRENCE-ID copy for each changed one. Reminder times become VALARMs.
"""

from __future__ import annotations

import datetime
from functools import lru_cache

from django.db.models import Count, Q
from django.utils import timezone

from apps.platform.notifications import lead

from . import ics
from .models import Calendar, Event, EventInvitation, EventOrganiser
from .services import S, _Context, _event_access, visible_calendars

DOMAIN = "familyos"
PRODID = "-//FamilyOS//Calendar link//EN"
LOOK_BACK = datetime.timedelta(days=90)
LOOK_AHEAD = datetime.timedelta(days=400)
TASK_LENGTH = datetime.timedelta(minutes=15)
WEEKDAYS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]
FREQ = {"daily": "DAILY", "weekly": "WEEKLY", "monthly": "MONTHLY", "yearly": "YEARLY"}
REFRESH = "PT1H"
BUSY = "Busy"


def uid_of(event) -> str:
    return f"{event.id}@{DOMAIN}"


@lru_cache(maxsize=64)
def _zone_lines(name: str, first_year: int) -> tuple:
    return tuple(ics.vtimezone(name, range(first_year, first_year + 8)))


def _status(event) -> str:
    if event.status == S.CANCELLED:
        return "CANCELLED"
    if event.is_tentative or event.status in (S.PROPOSED, S.PENDING):
        return "TENTATIVE"
    return "CONFIRMED"


def _alarm(trigger: str, summary: str) -> list[str]:
    return ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{ics.text(summary)}", f"TRIGGER:{trigger}", "END:VALARM"]


def _trigger(minutes: int, *, dated: bool) -> str:
    """How long before the start. For something with only a date, "the day before" and "that morning" are at the
    usual morning hour (notifications/lead.py)."""
    if dated:
        morning = lead.MORNING.hour * 60 + lead.MORNING.minute
        if minutes == 0:
            return f"PT{morning}M"
        if minutes == lead.DAY:
            return f"-PT{lead.DAY - morning}M"
        return f"-PT{minutes}M"
    return "-PT0S" if minutes == 0 else f"-PT{minutes}M"


def _alarms(chosen, *, dated: bool, summary: str) -> list[str]:
    out: list[str] = []
    for m in lead.times(chosen, dated=dated):
        out += _alarm(_trigger(m, dated=dated), summary)
    return out


def _rrule(event) -> str:
    parts = [f"FREQ={FREQ[event.repeat_frequency]}"]
    if (event.repeat_interval or 1) > 1:
        parts.append(f"INTERVAL={event.repeat_interval}")
    if event.repeat_frequency == "weekly":
        days = sorted(set(event.repeat_weekdays or [event.starts_at.astimezone(_zone(event)).weekday()]))
        parts += ["WKST=MO", "BYDAY=" + ",".join(WEEKDAYS[d] for d in days)]
    if event.repeat_count:
        parts.append(f"COUNT={event.repeat_count}")
    elif event.repeat_until:
        parts.append("UNTIL=" + ics.until(event.repeat_until, all_day=event.all_day, tz=event.timezone, start=event.starts_at))
    return "RRULE:" + ";".join(parts)


def _zone(event):
    from zoneinfo import ZoneInfo

    return ZoneInfo(event.timezone or "UTC")


def _head(uid: str, stamp, modified, sequence: int) -> list[str]:
    return ["BEGIN:VEVENT", f"UID:{uid}", f"DTSTAMP:{ics.utc_stamp(stamp)}", f"LAST-MODIFIED:{ics.utc_stamp(modified)}",
            f"SEQUENCE:{sequence}"]


def _times(event, start, end, zones, zoned, name_start="DTSTART") -> list[str]:
    tz = event.timezone or "UTC"
    return [ics.when(name_start, start, all_day=event.all_day, tz=tz, zoned=zoned, zones=zones),
            ics.when("DTEND", end, all_day=event.all_day, tz=tz, zoned=zoned, zones=zones)]


def event_lines(event, *, full: bool, sequence: int, alarms: bool, zones: set, notes: bool = True) -> list[str]:
    """The VEVENT for an event, then one for each changed or added occurrence of a repeating one."""
    uid, repeats = uid_of(event), event.repeats
    zoned = repeats and not event.all_day
    tz = event.timezone or "UTC"
    title = event.title if full else BUSY
    lines = _head(uid, event.updated_at, event.updated_at, sequence)
    lines += _times(event, event.starts_at, event.ends_at, zones, zoned)
    lines.append(f"SUMMARY:{ics.text(title)}")
    if full and notes and event.description:
        lines.append(f"DESCRIPTION:{ics.text(event.description)}")
    if full and event.location:
        lines.append(f"LOCATION:{ics.text(event.location)}")
    lines += [f"STATUS:{_status(event)}", "TRANSP:OPAQUE", "CLASS:PUBLIC" if full else "CLASS:PRIVATE"]
    extra: list[list[str]] = []
    if repeats:
        lines.append(_rrule(event))
        for x in event.exceptions.all():
            if x.original_start is not None and x.cancelled:
                lines.append(ics.when("EXDATE", x.original_start, all_day=event.all_day, tz=tz, zoned=zoned, zones=zones))
            elif x.original_start is not None:
                extra.append(_changed(event, x, full, sequence, zones, zoned, alarms))
            elif not x.cancelled and x.starts_at and x.ends_at:
                extra.append(_added(event, x, full, sequence, zones))
    if alarms and event.status != S.CANCELLED:
        lines += _alarms(event.reminder_minutes, dated=event.all_day, summary=title)
    lines.append("END:VEVENT")
    for block in extra:
        lines += block
    return lines


def _changed(event, x, full, sequence, zones, zoned, alarms) -> list[str]:
    start = x.starts_at or x.original_start
    end = x.ends_at or (start + (event.ends_at - event.starts_at))
    title = (x.title or event.title) if full else BUSY
    lines = _head(uid_of(event), x.updated_at, x.updated_at, sequence)
    lines.append(ics.when("RECURRENCE-ID", x.original_start, all_day=event.all_day, tz=event.timezone or "UTC", zoned=zoned, zones=zones))
    lines += _times(event, start, end, zones, zoned)
    lines.append(f"SUMMARY:{ics.text(title)}")
    place = x.location or event.location
    if full and place:
        lines.append(f"LOCATION:{ics.text(place)}")
    lines += [f"STATUS:{_status(event)}", "TRANSP:OPAQUE"]
    if alarms and event.status != S.CANCELLED:
        lines += _alarms(event.reminder_minutes, dated=event.all_day, summary=title)
    return lines + ["END:VEVENT"]


def _added(event, x, full, sequence, zones) -> list[str]:
    title = (x.title or event.title) if full else BUSY
    lines = _head(f"{event.id}.{x.id}@{DOMAIN}", x.updated_at, x.updated_at, sequence)
    lines += _times(event, x.starts_at, x.ends_at, zones, False)
    lines.append(f"SUMMARY:{ics.text(title)}")
    place = x.location or event.location
    if full and place:
        lines.append(f"LOCATION:{ics.text(place)}")
    return lines + [f"STATUS:{_status(event)}", "TRANSP:OPAQUE", "END:VEVENT"]


def calendar_lines(name: str, body: list[str], zones: set, *, method: str = "PUBLISH", feed: bool = True) -> list[str]:
    head = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{PRODID}", "CALSCALE:GREGORIAN", f"METHOD:{method}"]
    if feed:
        head += [f"X-WR-CALNAME:{ics.text(name)}", f"NAME:{ics.text(name)}", f"REFRESH-INTERVAL;VALUE=DURATION:{REFRESH}",
                 f"X-PUBLISHED-TTL:{REFRESH}"]
    year = timezone.now().year - 2
    zone_lines: list[str] = []
    for tz in sorted(zones):
        zone_lines += list(_zone_lines(tz, year))
    return head + zone_lines + body + ["END:VCALENDAR"]


# --- what the person may see ---------------------------------------------------------------------------------------------


def _my_events(account, family_group, now, look_back=LOOK_BACK):
    """(event, full?, reminded?) for every event of the person's that is on or after the look-back date."""
    ctx = _Context(account, family_group)
    if not ctx.member:
        return []
    levels = {c.id: lvl for c, lvl in visible_calendars(account=account, family_group=family_group)}
    organising = dict(EventOrganiser.objects.filter(account=account, event__family_group=family_group).values_list("event_id", "role"))
    invited = set(EventInvitation.objects.filter(account=account, event__family_group=family_group).values_list("event_id", flat=True))
    since = now - look_back
    qs = (Event.objects.filter(family_group=family_group, calendar__is_archived=False)
          .filter(Q(calendar_id__in=list(levels)) | Q(id__in=list(organising)) | Q(owner=account) | Q(id__in=list(invited)))
          .exclude(status=S.ARCHIVED)
          .filter(Q(repeat_frequency="", ends_at__gte=since) | (~Q(repeat_frequency="") & (Q(repeat_until__isnull=True) | Q(repeat_until__gte=since.date()))))
          .select_related("calendar").prefetch_related("exceptions", "invitations").annotate(seq=Count("history")).order_by("starts_at", "id"))
    out = []
    for event in qs:
        event._invited = event.id in invited
        visibility, _edit = _event_access(ctx, event, cal_level=levels.get(event.calendar_id), organiser_role=organising.get(event.id, ""))
        if visibility:
            out.append((event, visibility == "full" and not event.details_private, _reminded(event, account, organising.get(event.id))))
    return out


def _reminded(event, account, organiser_role) -> bool:
    """Whether the app itself reminds this person (planning.reminded_people): they run it or said yes or maybe."""
    if event.owner_id == account.id or organiser_role == EventOrganiser.Role.ORGANISER:
        return True
    mine = next((i for i in event.invitations.all() if i.account_id == account.id), None)
    return bool(mine and mine.response in (EventInvitation.Response.ACCEPTED, EventInvitation.Response.TENTATIVE) and not mine.reminders_muted)


def _task_lines(account, family_group, now, zones) -> list[str]:
    from apps.departments.tasks.services import visible_tasks
    from apps.departments.tasks.work import CLOSED, due_moment

    out: list[str] = []
    since = (now - LOOK_BACK).date()
    for task in visible_tasks(account=account, family_group=family_group, concerning=True):
        if not task.due_date or task.due_date < since or task.status in CLOSED:
            continue
        timed = task.due_time is not None
        title = f"Task: {task.title}"
        out += _head(f"task-{task.id}@{DOMAIN}", task.updated_at, task.updated_at, 0)
        if timed:
            start = due_moment(task, account)
            out += [f"DTSTART:{ics.utc_stamp(start)}", f"DTEND:{ics.utc_stamp(start + TASK_LENGTH)}"]
        else:
            out += [f"DTSTART;VALUE=DATE:{ics.day_stamp(task.due_date)}", f"DTEND;VALUE=DATE:{ics.day_stamp(task.due_date + datetime.timedelta(days=1))}"]
        out += [f"SUMMARY:{ics.text(title)}", "TRANSP:TRANSPARENT", "CATEGORIES:Task"]
        out += _alarms(task.reminder_minutes, dated=not timed, summary=title)
        out.append("END:VEVENT")
    return out


def _reminder_lines(account, family_group, now) -> list[str]:
    from apps.platform.assistant.models import AssistantReminder

    out: list[str] = []
    rows = AssistantReminder.objects.filter(account=account, family_group=family_group, status=AssistantReminder.Status.SCHEDULED,
                                            remind_at__gte=now - datetime.timedelta(days=1)).order_by("remind_at")
    for r in rows:
        out += _head(f"reminder-{r.id}@{DOMAIN}", r.created_at, r.created_at, 0)
        out += [f"DTSTART:{ics.utc_stamp(r.remind_at)}", f"DTEND:{ics.utc_stamp(r.remind_at + TASK_LENGTH)}",
                f"SUMMARY:{ics.text(r.text)}", "TRANSP:TRANSPARENT", "CATEGORIES:Reminder"]
        if r.place:
            out.append(f"LOCATION:{ics.text(r.place)}")
        out += _alarms(list(r.minutes or []) or [0], dated=False, summary=r.text)
        out.append("END:VEVENT")
    return out


def _birthday_lines(family_group, now) -> list[str]:
    """Day and month only: each is an all-day entry on that year's date, with no year of birth and no age."""
    try:
        from . import birthdays
    except ImportError:  # the Birthdays calendar isn't part of this build
        return []
    out: list[str] = []
    for b in birthdays.events_between(family_group, now - LOOK_BACK, now + LOOK_AHEAD):
        day = b["starts_at"].date()
        out += _head(f"{b['id']}@{DOMAIN}", b["starts_at"], b["starts_at"], 0)
        out += [f"DTSTART;VALUE=DATE:{ics.day_stamp(day)}", f"DTEND;VALUE=DATE:{ics.day_stamp(day + datetime.timedelta(days=1))}",
                f"SUMMARY:{ics.text(b['title'])}", "TRANSP:TRANSPARENT", "CATEGORIES:Birthday", "END:VEVENT"]
    return out


def build_feed(feed, now=None) -> str:
    """The whole calendar for one link. Call only after the link and its owner have been checked (feeds.open_feed)."""
    now = now or timezone.now()
    account, family = feed.account, feed.family_group
    full_mode = feed.details == feed.Details.FULL
    zones: set = set()
    body: list[str] = []
    for event, full, reminded in _my_events(account, family, now):
        body += event_lines(event, full=full and full_mode, sequence=event.seq, alarms=full and full_mode and reminded, zones=zones)
    if full_mode:
        if feed.include_birthdays:
            body += _birthday_lines(family, now)
        if feed.include_tasks:
            body += _task_lines(account, family, now, zones)
        if feed.include_reminders:
            body += _reminder_lines(account, family, now)
    return ics.render(calendar_lines(family.name or "Family calendar", body, zones))


# --- one event, for the guests' emails ---------------------------------------------------------------------------------


def event_ics(event, *, method: str = "PUBLISH") -> str:
    """One event, as an invitation guest's calendar can open. Always the same UID, and a SEQUENCE that rises with every
    change, so an update or a cancellation lands on the entry the invitation made. No organiser or attendee is named:
    there is no mailbox for replies, so the email's own button is how guests answer. The event's notes are left out: the
    invitation never shows them to people outside the family."""
    zones: set = set()
    seq = event.history.count()
    body = event_lines(event, full=True, sequence=seq, alarms=False, zones=zones, notes=False)
    return ics.render(calendar_lines(event.title, body, zones, method=method, feed=False))
