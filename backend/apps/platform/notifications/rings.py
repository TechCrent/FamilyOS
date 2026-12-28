"""Events and tasks a person's phone rings for. The family app asks for the coming ones and sets them on the phone, so
they ring at the time even without the internet; it asks again whenever it's opened, so a moved or cancelled one follows."""

from __future__ import annotations

import datetime

from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import RingChoice

KINDS = ("Event", "Task")
AHEAD = datetime.timedelta(days=30)
MOST = 50


def _event(account, family_group, object_id):
    from apps.departments.calendars import services

    return services.get_event(account=account, event_id=object_id, family_group=family_group)[0]


def _task(account, family_group, object_id):
    from apps.departments.tasks import services

    return services.get_task(account=account, task_id=object_id, family_group=family_group)


def is_on(*, account, kind: str, object_id) -> bool:
    return RingChoice.objects.filter(account=account, source_object_type=kind, source_object_id=object_id).exists()


def choose(*, account, family_group, kind: str, object_id: str, on: bool) -> bool:
    if kind not in KINDS:
        raise ValidationPlatformError("Only an event or a task can ring.")
    record = (_event if kind == "Event" else _task)(account, family_group, object_id)
    if not on:
        RingChoice.objects.filter(account=account, source_object_type=kind, source_object_id=record.id).delete()
        return False
    if (record.all_day if kind == "Event" else record.due_time is None):
        raise ValidationPlatformError("Give it a time first.")
    RingChoice.objects.get_or_create(account=account, source_object_type=kind, source_object_id=record.id)
    return True


def coming(*, account, family_group, now=None) -> list[dict]:
    """The next times to ring, soonest first. Anything the person may no longer see, or that ended, is left out."""
    now, out = now or timezone.now(), []
    for c in RingChoice.objects.filter(account=account):
        try:
            found = (_event_times if c.source_object_type == "Event" else _task_times)(account, family_group, c.source_object_id, now)
        except PermissionDeniedError:
            continue
        out += [{"type": c.source_object_type, "id": str(c.source_object_id), **f} for f in found]
    return sorted(out, key=lambda r: r["at"])[:MOST]


def _event_times(account, family_group, object_id, now):
    from apps.departments.calendars import planning
    from apps.departments.calendars.services import S

    event = _event(account, family_group, object_id)
    if event.all_day or event.status in (S.CANCELLED, S.ARCHIVED, S.DRAFT) or account.id not in {p.id for p in planning.reminded_people(event)}:
        return []
    return [{"at": o["start"].isoformat(), "text": o["title"], "place": o["location"]}
            for o in planning.occurrences(event, now, now + AHEAD) if o["start"] > now]


def _task_times(account, family_group, object_id, now):
    from apps.departments.tasks import work

    task = _task(account, family_group, object_id)
    if not (task.due_date and task.due_time) or task.status in work.CLOSED:
        return []
    due = work.due_moment(task, account)
    return [{"at": due.isoformat(), "text": task.title, "place": ""}] if now < due < now + AHEAD else []
