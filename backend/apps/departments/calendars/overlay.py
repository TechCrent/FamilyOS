"""What else shows on a person's calendar besides events: tasks that are due, their own reminders, and the meetings
they are invited to. One reader each; the apps ask for them together (views.AlsoOnView).

Reminders are the person's own and nobody else's, not even the console administrator. Meetings are read from the
meeting itself (governance), never copied into the calendar. Nothing is left out for having the name of an event: each
kind has its own switch.
"""

from __future__ import annotations

import datetime

from django.utils import timezone

from apps.platform.authz.models import DelegatedAuthority

from . import planning
from .models import Calendar, CalendarAccess

MEETING_LENGTH = datetime.timedelta(hours=1)


def _delegated(cal, now) -> bool:
    """Someone has been given the owner's calendars to look after."""
    return DelegatedAuthority.objects.filter(
        family_group=cal.family_group_id, represented=cal.owner_person_id, status=DelegatedAuthority.Status.APPROVED,
        scopes__department="D08", scopes__resource_type="Calendar").exclude(expires_at__lte=now).exists()


def who_sees(cal, account=None) -> str:
    """Who can really see a calendar, for its label: 'Family' for every active member, 'Only me' when it is the
    viewer's own and shared with nobody, otherwise 'Some people'."""
    if cal.visibility == Calendar.Visibility.FAMILY:
        return "Family"
    now = timezone.now()
    shared = CalendarAccess.objects.filter(calendar=cal).exclude(expires_at__lte=now)
    mine = account is not None and cal.owner_type == Calendar.OwnerType.PERSONAL and cal.owner_person_id == account.person_id
    if mine and not shared.exists() and not _delegated(cal, now):
        return "Only me"
    return "Some people"


def reminders_due(*, account, family_group, start, end) -> list[dict]:
    """The person's own waiting reminders in the range. Filtered by account here, so nobody else can get them."""
    from apps.platform.assistant.models import AssistantReminder

    rows = AssistantReminder.objects.filter(account=account, family_group=family_group,
                                            status=AssistantReminder.Status.SCHEDULED,
                                            remind_at__gte=start, remind_at__lt=end).order_by("remind_at")
    from apps.platform.assistant.proactive import said_repeat

    # A repeating one is one waiting row, at its next time (the assistant's sweep moves it on): shown there, with how it repeats.
    return [{"id": str(r.id), "title": r.text, "remind_at": r.remind_at, "place": r.place, "repeats": said_repeat(r)} for r in rows]


def meetings_due(*, account, family_group, start, end) -> list[dict]:
    """Meetings this person may see in the range, from governance."""
    from apps.departments.governance.proceedings import meetings_between

    return [{"id": str(m.id), "title": m.title, "starts_at": m.starts_at, "ends_at": m.starts_at + MEETING_LENGTH,
             "body": m.body.name if m.body_id else "Whole family", "location": m.location, "status": m.status}
            for m in meetings_between(account=account, family_group=family_group, start=start, end=end)]


def also_on(*, account, family_group, start, end) -> dict:
    who = {"account": account, "family_group": family_group, "start": start}
    # `end` is the moment after the last day shown; a task's due date is a whole day, so it stops just before.
    return {"tasks": planning.tasks_due(**who, end=end - datetime.timedelta(microseconds=1)),
            "reminders": reminders_due(**who, end=end), "meetings": meetings_due(**who, end=end)}
