"""D09 Phase 2: working together on tasks.

Accountability (§6.3, rules 1-4): the task's OWNER stays accountable; the lead
ASSIGNEE (Task.assignee, or any one of several people it is for) does the work; supporting assignees help; reviewers
and verifiers check it. Handing work over or adding helpers never moves
ownership or grants other permissions.

Structure: subtasks and checklists; finish-to-start dependencies without
cycles (a task can't start or be completed before its prerequisites, and a
parent can't be completed with open subtasks - rule 9).

Time: repeating series whose missed occurrences stay overdue (rule 7);
reminders on chosen days before the due date, then overdue reminders, then a
single escalation to whoever is accountable - worded as a fact, never as
blame (§14.2, rule 16).
"""

from __future__ import annotations

import datetime

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from apps.platform.authz.services import has_active_membership
from apps.platform.common import repeats
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import homes
from .models import ChecklistItem, Project, Task, TaskComment, TaskDependency, TaskParticipant, TaskReminderLog, TaskSeries
from .services import S, _Context, _can_view, _is_manager, _names, _record, _set_doers, concerns, create_task, doers, is_doer

DONE = {S.COMPLETED, S.VERIFIED}
CLOSED = DONE | {S.CANCELLED, S.ARCHIVED}
WORKING = {S.ASSIGNED, S.ACCEPTED, S.IN_PROGRESS, S.ON_HOLD, S.BLOCKED, S.REJECTED}
DEFAULT_REMINDER_DAYS = [1, 0]
OVERDUE_REMINDERS = 3  # daily, then one escalation
EXTERNAL = ["in_app", "email", "push"]


def _ctx(account, task) -> _Context:
    return _Context(account, task.family_group)


def _require_manager(account, task):
    if not _is_manager(_ctx(account, task), task, include_proposer=False):
        raise PermissionDeniedError("Only the task's owner or a manager can do this.")


def _require_view(account, task):
    if not _can_view(_ctx(account, task), task):
        raise PermissionDeniedError("Task not found.")


def _member(account, family_group, task=None):
    if task is not None and homes.is_home(task):
        return homes.check_people([account], homes.of(task))
    if account is None or not has_active_membership(person=account.person, family_group=family_group):
        raise ValidationPlatformError("Choose a member of this family group.")


def _notify(recipients, task, title, actor=None, body="", channels=None, metadata=None):
    from apps.platform.notifications.services import create_notification

    seen = set()
    for r in recipients:
        if r is None or r.id in seen or (actor is not None and r.id == actor.id) or not homes.still_there(task, r):
            continue
        seen.add(r.id)
        create_notification(recipient=r, department="D09", title=title[:255], body=body, family_group=task.family_group,
                            locked_preview="Task update", source_object_type="Task", source_object_id=str(task.id),
                            channels=channels or EXTERNAL, metadata=metadata)


def shown_name(account) -> str:
    return account.person.display_name if account.person_id else account.username


def accountable_accounts(task) -> list:
    """Who answers for the task: a personal owner, else whoever assigned it,
    else its creator (§6.3 'identify who is ultimately accountable')."""
    if task.owner_type == Task.OwnerType.PERSONAL and task.owner_person_id:
        account = getattr(task.owner_person, "account", None)
        if account is not None:
            return [account]
    if homes.is_home(task):
        return _answers_at_home(task)
    return [a for a in (task.assigned_by, task.created_by) if a is not None][:1]


def _answers_at_home(task) -> list:
    """Whoever gave it out, while they are still in the household; else the people who organise it."""
    from apps.departments.households.handoff import organisers

    household = homes.of(task)
    if household is None:
        return []
    here = [a for a in (task.assigned_by, None if task.source_object_type else task.created_by)
            if a is not None and a.is_active and homes.level(a, household) in (homes.ORGANISER, homes.RESIDENT)]
    return here[:1] or organisers(household)


def involved(task) -> list:
    maker = [] if homes.is_home(task) else [task.created_by]  # someone who moved out hears nothing more
    people = [task.assignee, *maker, *accountable_accounts(task)]
    people += [p.account for p in task.participants.select_related("account").exclude(response=TaskParticipant.Response.DECLINED)]
    return [p for p in people if p is not None]


# --- people -----------------------------------------------------------------------------


def add_participant(*, account, task, user, role: str) -> TaskParticipant:
    _require_manager(account, task)
    if role not in TaskParticipant.Role.values or role == TaskParticipant.Role.ASSIGNEE:
        raise ValidationPlatformError("Choose supporting assignee, reviewer, verifier or kept informed.")
    _member(user, task.family_group, task)
    if role == TaskParticipant.Role.SUPPORT and is_doer(task, user):
        raise ValidationPlatformError("The task is already for them.")
    if role in (TaskParticipant.Role.REVIEWER, TaskParticipant.Role.VERIFIER) and is_doer(task, user):
        raise ValidationPlatformError("The person doing the work can't also review or verify it.")
    p, created = TaskParticipant.objects.get_or_create(task=task, account=user, role=role, defaults={"added_by": account})
    if not created and p.response == TaskParticipant.Response.DECLINED:
        p.response, p.response_reason = TaskParticipant.Response.PENDING, ""
        p.save()
    _record(task, account, "participant_added", {"participant": user.username, "role": role})
    _notify([user], task, f"You were added to a task as {p.get_role_display().lower()}: {task.title}", account)
    return p


def remove_participant(*, account, task, participant: TaskParticipant, reason="") -> None:
    _require_manager(account, task)
    _record(task, account, "participant_removed", {"participant": participant.account.username, "role": participant.role}, reason)
    participant.delete()


def respond(*, account, task, participant: TaskParticipant, accept: bool, reason="") -> TaskParticipant:
    if participant.account_id != account.id or participant.role == TaskParticipant.Role.ASSIGNEE:
        raise PermissionDeniedError("Only the person asked can answer.")
    if not accept and not (reason or "").strip():
        raise ValidationPlatformError("Say why you're declining, so it can be rearranged.")
    participant.response = TaskParticipant.Response.ACCEPTED if accept else TaskParticipant.Response.DECLINED
    participant.response_reason = (reason or "").strip()
    participant.save()
    _record(task, account, "participant_" + ("accepted" if accept else "declined"), {"role": participant.role}, reason)
    if not accept:
        _notify(accountable_accounts(task) + [task.assigned_by], task,
                f"{account.username} declined to be {participant.get_role_display().lower()} on: {task.title}", account, reason)
    return participant


def handover(*, account, task, to, reason: str) -> Task:
    """Someone the task is for passes it on (§6.1), and it stays for any others. The new person must accept;
    the owner is told; ownership and accountability don't move."""
    if not is_doer(task, account):
        raise PermissionDeniedError("Only the person the task is assigned to can hand it over.")
    if task.status not in WORKING:
        raise ValidationPlatformError("This task can't be handed over in its current state.")
    if not (reason or "").strip():
        raise ValidationPlatformError("Say why you're handing it over.")
    if homes.is_home(task) and _ctx(account, task).home(task.owner_object_id) in (None, homes.LIMITED):
        raise PermissionDeniedError("Give it back instead, and say why. Someone who lives there gives it out again.")
    _member(to, task.family_group, task)
    if to.id == account.id:
        raise ValidationPlatformError("Choose someone else.")
    if is_doer(task, to):
        raise ValidationPlatformError("The task is already for them.")
    old_status = task.status
    before = _names(doers(task))
    people = [to] + [a for a in doers(task) if a.id != account.id]
    task.assignee, task.assigned_by, task.assigned_at, task.status = to, account, timezone.now(), S.ASSIGNED
    with transaction.atomic():
        task.save()
        _set_doers(task, people, account)
        _record(task, account, "handed_over", {"assignee": [before, _names(people)], "status": [old_status, S.ASSIGNED]}, reason)
    _notify([to], task, f"{account.username} handed a task to you: {task.title}", account, reason)
    _notify(accountable_accounts(task), task, f"{account.username} handed '{task.title}' to {to.username}", account, reason)
    return task


# --- structure ----------------------------------------------------------------------------


def create_subtask(*, account, parent: Task, title: str, assignee=None, due_date=None, description="") -> Task:
    _require_manager(account, parent)
    if parent.status in CLOSED:
        raise ValidationPlatformError("Reopen the task before adding subtasks.")
    if parent.parent_id and parent.parent.parent_id:
        raise ValidationPlatformError("Subtasks can be nested two levels deep at most.")
    sub = create_task(
        account=account, family_group=parent.family_group, title=title, description=description,
        owner_type=parent.owner_type, owner_person=parent.owner_person, owner_object_id=parent.owner_object_id,
        category_id=parent.category_id, priority=parent.priority, due_date=due_date or parent.due_date, assignee=assignee,
    )
    sub.parent, sub.project = parent, parent.project
    sub.save(update_fields=["parent", "project", "updated_at"])
    _record(parent, account, "subtask_added", {"subtask": sub.title})
    return sub


MAX_NEW_SUBTASKS = 20


def create_with_subtasks(*, account, subtasks: list[dict], **task) -> Task:
    """A task and its first subtasks together: all of them, or none if one is wrong."""
    if len(subtasks) > MAX_NEW_SUBTASKS:
        raise ValidationPlatformError(f"Add up to {MAX_NEW_SUBTASKS} subtasks at once.")
    if any(not s["title"] for s in subtasks):
        raise ValidationPlatformError("Each subtask needs a title.")
    with transaction.atomic():
        parent = create_task(account=account, **task)
        for s in subtasks:
            create_subtask(account=account, parent=parent, **s)
    return parent


def create_repeating(*, account, repeat: dict | None, subtasks: list[dict], **task) -> Task:
    """create_with_subtasks, and its repeat set at once: a task that can't repeat is not made at all."""
    if not repeat:
        return create_with_subtasks(account=account, subtasks=subtasks, **task)
    if not isinstance(repeat, dict):
        raise ValidationPlatformError("The repeat is {frequency, interval, weekdays, until}.")
    if not task.get("due_date"):
        raise ValidationPlatformError("Give the task a due date first; repeats are counted from it.")
    with transaction.atomic():
        made = create_with_subtasks(account=account, subtasks=subtasks, **task)
        if made.status == S.PROPOSED:
            raise ValidationPlatformError("A proposed family task can't repeat. Ask a family manager to make it.")
        make_recurring(account=account, task=made, frequency=repeat.get("frequency") or "", interval=repeat.get("interval") or 1,
                       weekdays=repeat.get("weekdays"), until=repeat.get("until"))
    return made


def subtask_counts(tasks) -> dict:
    """{task id: (finished, all)} for the tasks that have subtasks, in one query. Cancelled ones don't count."""
    rows = (Task.objects.filter(parent_id__in=[t.id for t in tasks]).exclude(status__in=[S.CANCELLED, S.ARCHIVED])
            .order_by().values("parent_id").annotate(total=Count("id"), finished=Count("id", filter=Q(status__in=DONE))))
    return {r["parent_id"]: (r["finished"], r["total"]) for r in rows}


def checklist_add(*, account, task, text: str) -> ChecklistItem:
    if not (_is_manager(_ctx(account, task), task) or is_doer(task, account)):
        raise PermissionDeniedError("Only the owner, a manager or the assignee can change the checklist.")
    text = (text or "").strip()[:255]
    if not text:
        raise ValidationPlatformError("Write the checklist item.")
    position = (task.checklist.count() or 0) + 1
    return ChecklistItem.objects.create(task=task, text=text, position=position)


def checklist_toggle(*, account, item: ChecklistItem, done: bool) -> ChecklistItem:
    task = item.task
    helpers = set(task.participants.filter(role=TaskParticipant.Role.SUPPORT).values_list("account_id", flat=True))
    if not (_is_manager(_ctx(account, task), task) or is_doer(task, account) or account.id in helpers):
        raise PermissionDeniedError("Only people working on the task can tick it off.")
    if task.status in CLOSED:
        raise ValidationPlatformError("The task is closed.")
    item.done_at, item.done_by = (timezone.now(), account) if done else (None, None)
    item.save()
    return item


def checklist_remove(*, account, item: ChecklistItem) -> None:
    task = item.task
    if not (_is_manager(_ctx(account, task), task) or is_doer(task, account)):
        raise PermissionDeniedError("Only the owner, a manager or the assignee can change the checklist.")
    item.delete()


def _reaches(start: Task, target_id) -> bool:
    """Does `start` depend (directly or indirectly) on `target_id`?"""
    seen, stack = set(), [start.id]
    while stack:
        current = stack.pop()
        if current == target_id:
            return True
        if current in seen:
            continue
        seen.add(current)
        stack.extend(TaskDependency.objects.filter(task_id=current).values_list("depends_on_id", flat=True))
    return False


def add_dependency(*, account, task, depends_on: Task, note="") -> TaskDependency:
    _require_manager(account, task)
    if depends_on.family_group_id != task.family_group_id or not _can_view(_ctx(account, depends_on), depends_on):
        raise ValidationPlatformError("Prerequisite not found.")
    if depends_on.id == task.id:
        raise ValidationPlatformError("A task can't depend on itself.")
    if _reaches(depends_on, task.id):
        raise ValidationPlatformError(f"That would make a loop: '{depends_on.title}' already waits for '{task.title}'.")
    dep, _ = TaskDependency.objects.get_or_create(task=task, depends_on=depends_on, defaults={"note": note[:255], "created_by": account})
    _record(task, account, "dependency_added", {"depends_on": depends_on.title})
    return dep


def remove_dependency(*, account, dependency: TaskDependency) -> None:
    _require_manager(account, dependency.task)
    _record(dependency.task, account, "dependency_removed", {"depends_on": dependency.depends_on.title})
    dependency.delete()


def blockers(task, viewer=None) -> list[str]:
    """Why the task can't start or finish yet (§8.2), in words. A prerequisite
    the viewer can't see is named only as such (review finding)."""
    out = []
    for d in task.dependencies.select_related("depends_on"):
        if d.depends_on.status in DONE:
            continue
        visible = viewer is None or _can_view(_Context(viewer, task.family_group), d.depends_on)
        out.append(f"Waiting for: {d.depends_on.title}" if visible else "Waiting for: a task you can't see")
    return out


def open_subtasks(task) -> int:
    return task.subtasks.exclude(status__in=CLOSED).count()


def check_can_progress(task, action: str):
    """Called by perform_action before start/submit/approve (rule 9)."""
    if action in ("start", "submit"):
        waiting = blockers(task, viewer=getattr(task, "_acting_account", None))
        if waiting:
            raise ValidationPlatformError(f"This task can't {action} yet. " + "; ".join(waiting))
    if action in ("submit", "approve") and open_subtasks(task):
        raise ValidationPlatformError(f"{open_subtasks(task)} subtask(s) are still open. Finish or cancel them first.")


def designated(task, account, role) -> bool:
    return task.participants.filter(account=account, role=role).exclude(response=TaskParticipant.Response.DECLINED).exists()


# --- conversation --------------------------------------------------------------------------


def add_comment(*, account, task, body: str, kind=TaskComment.Kind.COMMENT) -> TaskComment:
    if not concerns(account=account, task=task):
        raise PermissionDeniedError("Only the people on this task can write here.")
    body = (body or "").strip()
    if not body:
        raise ValidationPlatformError("Write something.")
    if kind not in TaskComment.Kind.values:
        raise ValidationPlatformError("Unknown comment type.")
    comment = TaskComment.objects.create(task=task, author=account, kind=kind, body=body[:5000])
    title = {"question": f"Question on '{task.title}'", "progress": f"Progress on '{task.title}'"}.get(kind, f"New comment on '{task.title}'")
    _notify(involved(task), task, f"{account.username}: {title}", account)
    return comment


# --- repeating tasks --------------------------------------------------------------------------


TEMPLATE_FIELDS = ("title", "description", "expected_outcome", "completion_criteria", "priority", "owner_type",
                   "owner_object_id", "requires_verification", "deadline_kind", "reminder_days", "reminder_minutes")


def make_recurring(*, account, task, frequency: str, interval: int = 1, weekdays=None, until=None) -> TaskSeries:
    _require_manager(account, task)
    if frequency not in TaskSeries.Frequency.values:
        raise ValidationPlatformError("Choose daily, weekly, monthly or yearly.")
    if not task.due_date:
        raise ValidationPlatformError("Give the task a due date first; repeats are counted from it.")
    if task.series_id:
        raise ValidationPlatformError("This task already repeats.")
    rule = repeats.clean(first=task.due_date, frequency=frequency, interval=interval, weekdays=weekdays, until=until)
    template = {f: getattr(task, f) for f in TEMPLATE_FIELDS}
    template.update({"category_id": str(task.category_id) if task.category_id else None,
                     "owner_person_id": str(task.owner_person_id) if task.owner_person_id else None,
                     "assignee_id": str(task.assignee_id) if task.assignee_id else None,
                     "assignee_ids": [str(a.id) for a in doers(task)],
                     "for_person_id": str(task.for_person_id) if task.for_person_id else None,
                     "project_id": str(task.project_id) if task.project_id else None})
    with transaction.atomic():
        series = TaskSeries.objects.create(family_group=task.family_group, frequency=frequency, interval=rule["interval"],
                                           weekdays=rule["weekdays"], first_due=task.due_date, until=rule["until"], template=template, created_by=account)
        task.series = series
        task.save(update_fields=["series", "updated_at"])
        _record(task, account, "made_recurring", {"frequency": frequency, "interval": rule["interval"], "weekdays": rule["weekdays"],
                                                  "until": str(rule["until"]) if rule["until"] else None})
    return series


def drop_empty_series(sender, instance, **kwargs):
    """A repeat whose only task is gone (made, then undone) has nothing left to repeat."""
    if instance.series_id:
        TaskSeries.objects.filter(id=instance.series_id, occurrences__isnull=True).delete()


def ensure_next_occurrence(series: TaskSeries, today=None) -> Task | None:
    """Create the next occurrence once the latest is done or its due date has
    passed. A missed one isn't closed or replaced - it stays open and overdue."""
    if not series.is_active:
        return None
    today = today or timezone.localdate()
    latest = series.occurrences.order_by("-due_date").first()
    if latest is None:
        return None
    if latest.status not in CLOSED and latest.due_date and latest.due_date >= today:
        return None
    household = homes.of(latest)
    if homes.is_home(latest) and (household is None or household.status == "archived"):
        series.is_active = False
        series.save(update_fields=["is_active", "updated_at"])
        return None
    due = repeats.next_after(first=series.first_due, after=max(latest.due_date, series.first_due), frequency=series.frequency,
                             interval=series.interval, weekdays=series.weekdays, until=series.until)
    if due is None:
        series.is_active = False
        series.save(update_fields=["is_active", "updated_at"])
        return None
    from apps.platform.identity.models import Person, UserAccount

    t = series.template
    ids = t.get("assignee_ids") or ([t["assignee_id"]] if t.get("assignee_id") else [])
    found = {str(a.id): a for a in UserAccount.objects.filter(id__in=ids).select_related("person")}
    people = [found[i] for i in ids if i in found and has_active_membership(person=found[i].person, family_group=series.family_group)
              and (household is None or homes.may_have(found[i], household))]
    assignee = people[0] if people else None
    owner_person = Person.objects.filter(id=t.get("owner_person_id")).first() if t.get("owner_person_id") else None
    status = S.AWAITING_ASSIGNMENT if assignee is None else (S.ACCEPTED if [a.id for a in people] == [series.created_by_id] else S.ASSIGNED)
    task = Task.objects.create(
        family_group=series.family_group, title=t["title"], description=t.get("description", ""),
        expected_outcome=t.get("expected_outcome", ""), completion_criteria=t.get("completion_criteria", ""),
        priority=t.get("priority", "normal"), owner_type=t["owner_type"], owner_person=owner_person,
        owner_object_id=t.get("owner_object_id", ""), requires_verification=t.get("requires_verification", False),
        deadline_kind=t.get("deadline_kind", "target"), reminder_days=t.get("reminder_days") or DEFAULT_REMINDER_DAYS, reminder_minutes=t.get("reminder_minutes"),
        category_id=t.get("category_id"), project_id=t.get("project_id"), due_date=due, series=series, status=status,
        for_person_id=t.get("for_person_id") if household is not None and people else None,
        created_by=series.created_by, assignee=assignee, assigned_by=series.created_by if assignee else None,
        assigned_at=timezone.now() if assignee else None,
    )
    if people:
        _set_doers(task, people, series.created_by)
    _record(task, series.created_by, "occurrence_created", {"due_date": str(due), "after": str(latest.due_date)})
    _notify(people, task, f"Repeating task due {due:%d %b}: {task.title}", series.created_by)
    if household is not None and ids and not people:
        _notify(_answers_at_home(task), task, f"Nobody has this task any more: {task.title}")
    return task


def update_series(*, account, series: TaskSeries, changes: dict) -> int:
    """'This and future occurrences': the template changes, and occurrences
    that haven't been started change with it. Started, finished and missed
    ones keep their own record (§7.2)."""
    first = series.occurrences.order_by("due_date").first()
    if first is None:
        raise ValidationPlatformError("This series has no occurrences.")
    _require_manager(account, first)
    allowed = {"title", "description", "priority", "expected_outcome", "completion_criteria"}
    unknown = set(changes) - allowed
    if unknown:
        raise ValidationPlatformError(f"These can't be changed for the whole series: {', '.join(sorted(unknown))}.")
    if "title" in changes and not str(changes["title"]).strip():
        raise ValidationPlatformError("A task needs a title.")
    series.template = {**series.template, **changes}
    series.save(update_fields=["template", "updated_at"])
    future = series.occurrences.filter(due_date__gte=timezone.localdate(), status__in=[S.AWAITING_ASSIGNMENT, S.ASSIGNED, S.ACCEPTED])
    count = 0
    for task in future:
        for field, value in changes.items():
            setattr(task, field, value)
        task.save()
        _record(task, account, "series_updated", {k: str(v) for k, v in changes.items()})
        count += 1
    return count


def stop_series(*, account, series: TaskSeries, reason="") -> TaskSeries:
    first = series.occurrences.order_by("due_date").first()
    if first is not None:
        _require_manager(account, first)
    series.is_active = False
    series.save(update_fields=["is_active", "updated_at"])
    if first is not None:
        _record(first, account, "series_stopped", {}, reason)
    return series


CATCH_UP_PER_RUN = 7


def generate_occurrences(today=None) -> int:
    """Catch up a few occurrences per series per run, so a series left alone
    for a month doesn't produce a flood at once; missed ones are still kept."""
    made = 0
    for series in TaskSeries.objects.filter(is_active=True):
        for _ in range(CATCH_UP_PER_RUN):
            if ensure_next_occurrence(series, today) is None:
                break
            made += 1
    return made


# --- reminders and escalation -----------------------------------------------------------------


def _send_once(task, kind, key, recipients, title, body="", **more):
    created = TaskReminderLog.objects.get_or_create(task=task, key=key, defaults={"kind": kind})[1]
    if created:
        _notify(recipients, task, title, body=body, **more)
    return created


def due_moment(task, account):
    """When a task with a due time is due, in the time zone of whoever does it."""
    import datetime as dt

    from apps.platform.notifications.services import _local_zone, get_or_create_preferences

    return dt.datetime.combine(task.due_date, task.due_time, tzinfo=_local_zone(get_or_create_preferences(account=account)))


def send_timed_reminders(now=None) -> int:
    """Every minute: a task with a due time is reminded the day before, 2 hours before, 10 minutes before and at the
    time, or at the times chosen for it."""
    from apps.platform.notifications import lead

    now = now or timezone.now()
    today, sent = timezone.localdate(now), 0
    qs = Task.objects.filter(due_time__isnull=False, due_date__gte=today - datetime.timedelta(days=1),
                             due_date__lte=today + datetime.timedelta(minutes=lead.FURTHEST) + datetime.timedelta(days=1)).exclude(
        reminder_minutes=[]).exclude(status__in=list(CLOSED) + [S.DRAFT, S.PROPOSED]).select_related(
        "assignee", "owner_person", "assigned_by", "created_by").prefetch_related("participants__account")
    for task in qs:
        if task.reminders_snoozed_until and task.reminders_snoozed_until >= today:
            continue
        for person in doers(task) or accountable_accounts(task):
            due = due_moment(task, person)
            for m in lead.times(task.reminder_minutes):
                at = lead.due_at(due, m)
                if not lead.comes_now(at, m, now) or (task.reminder_minutes is None and at < task.created_at):
                    continue
                mine = m <= lead.THROUGH_QUIET and task.created_by_id == person.id
                sent += _send_once(task, "timed", f"{m}:{task.due_date:%y%m%d}{task.due_time:%H%M}:{str(person.id)[:12]}", [person],
                                   f"Due {lead.ahead(m)}: {task.title}", channels=EXTERNAL if m >= lead.DAY else ["in_app", "push"],
                                   metadata={"starts_at": due.isoformat(), **({"through_quiet": True} if mine else {})})
    return sent


def send_reminders(today=None) -> int:
    """Daily. Before the due date on the chosen days; then up to three daily
    overdue reminders; then one escalation to whoever is accountable."""
    today = today or timezone.localdate()
    sent = 0
    qs = Task.objects.filter(due_date__isnull=False).exclude(status__in=list(CLOSED) + [S.DRAFT, S.PROPOSED]).select_related(
        "assignee", "owner_person", "assigned_by", "created_by").prefetch_related("participants__account")
    for task in qs:
        if task.reminders_snoozed_until and task.reminders_snoozed_until >= today:
            continue
        doing = doers(task)
        doer = doing or accountable_accounts(task)
        days_left = (task.due_date - today).days
        if days_left >= 0:
            if task.due_time and days_left <= 1:
                continue  # it has a time, so send_timed_reminders does these
            if days_left in (task.reminder_days or DEFAULT_REMINDER_DAYS):
                when = "today" if days_left == 0 else ("tomorrow" if days_left == 1 else f"in {days_left} days")
                sent += _send_once(task, "before", f"before:{days_left}:{task.due_date}", doer,
                                   f"Due {when}: {task.title}")
            continue
        overdue = -days_left
        if overdue <= OVERDUE_REMINDERS:
            sent += _send_once(task, "overdue", f"overdue:{overdue}:{task.due_date}", doer,
                               f"Past its due date ({task.due_date:%d %b}): {task.title}")
        if task.assignee_id:
            # One escalation, a day after the due date, to whoever assigned it (Batch 9.3-9.4), worded as a
            # fact (rule 16); never back to the person doing it.
            told = [task.assigned_by] if task.assigned_by_id and task.assigned_by.is_active and not homes.is_home(task) else accountable_accounts(task)
            told = [a for a in told if a.id not in {d.id for d in doing}]
            if told:
                sent += _send_once(task, "escalation", f"escalation:{task.due_date}", told,
                                   f"Still open after its due date: {task.title}",
                                   f"Assigned to {_names(doing)}. You may want to check in or rearrange it.")
    return sent


def snooze(*, account, task, until) -> Task:
    if not (is_doer(task, account) or _is_manager(_ctx(account, task), task)):
        raise PermissionDeniedError("Only the assignee or the owner can snooze reminders.")
    if until is not None and until <= timezone.localdate():
        raise ValidationPlatformError("Snooze until a future date.")
    task.reminders_snoozed_until = until
    task.save(update_fields=["reminders_snoozed_until", "updated_at"])
    _record(task, account, "reminders_snoozed", {"until": str(until) if until else None})
    return task


# --- projects -------------------------------------------------------------------------------


def _project_ctx(account, project):
    return _Context(account, project.family_group)


def can_see_project(account, project) -> bool:
    ctx = _project_ctx(account, project)
    if not ctx.member:
        return False
    if project.manager_id == account.id or project.created_by_id == account.id or project.members.filter(id=account.id).exists():
        return True
    if project.owner_type == "personal":
        return project.owner_person_id == account.person_id
    return ctx.view_collective


def can_manage_project(account, project) -> bool:
    ctx = _project_ctx(account, project)
    if not ctx.member:
        return False
    if project.manager_id == account.id:
        return True
    if project.owner_type == "personal":
        return project.owner_person_id == account.person_id
    return ctx.manage_collective


def create_project(*, account, family_group, name, objective="", owner_type="personal", manager=None, members=(),
                   start_date=None, target_date=None) -> Project:
    ctx = _Context(account, family_group)
    if not ctx.member:
        raise PermissionDeniedError("You are not a member of this family group.")
    if not (name or "").strip():
        raise ValidationPlatformError("Name the project.")
    if owner_type not in ("personal", "family"):
        raise ValidationPlatformError("A project belongs to a person or to the family.")
    if owner_type == "family" and not ctx.manage_collective:
        raise PermissionDeniedError("Only people who manage family tasks can start a family project.")
    manager = manager or account
    for person in [manager, *members]:
        _member(person, family_group)
    if target_date and start_date and target_date < start_date:
        raise ValidationPlatformError("The target date is before the start.")
    with transaction.atomic():
        project = Project.objects.create(family_group=family_group, name=name.strip()[:255], objective=objective or "",
                                         owner_type=owner_type, owner_person=account.person if owner_type == "personal" else None,
                                         manager=manager, start_date=start_date or None, target_date=target_date or None,
                                         created_by=account)
        project.members.set({m.id for m in members} | {manager.id})
    for m in project.members.exclude(id=account.id):
        from apps.platform.notifications.services import create_notification

        create_notification(recipient=m, department="D09", family_group=family_group, title=f"You were added to the project {project.name}",
                            locked_preview="Project update", source_object_type="Project", source_object_id=str(project.id))
    return project


def visible_projects(*, account, family_group):
    return [p for p in Project.objects.filter(family_group=family_group).select_related("manager").prefetch_related("members")
            if can_see_project(account, p)]


def project_summary(project, account) -> dict:
    tasks = [t for t in project.tasks.exclude(status=S.ARCHIVED) if _can_view(_Context(account, project.family_group), t)]
    done = sum(1 for t in tasks if t.status in DONE)
    countable = [t for t in tasks if t.status != S.CANCELLED]
    today = timezone.localdate()
    return {
        "total": len(countable), "done": done, "percent": round(done * 100 / len(countable)) if countable else 0,
        "overdue": sum(1 for t in countable if t.status not in DONE and is_overdue(t)),
        "milestones": [{"id": str(t.id), "title": t.title, "due_date": str(t.due_date) if t.due_date else None, "status": t.status}
                       for t in countable if t.kind == Task.Kind.MILESTONE],
    }


def add_to_project(*, account, task, project: Project | None) -> Task:
    _require_manager(account, task)
    if project is not None:
        if project.family_group_id != task.family_group_id or not can_manage_project(account, project):
            raise PermissionDeniedError("You can't add tasks to that project.")
    old = task.project.name if task.project_id else None
    task.project = project
    task.save(update_fields=["project", "updated_at"])
    _record(task, account, "project_changed", {"project": [old, project.name if project else None]})
    return task


def workload(*, account, family_group) -> list[dict]:
    """Open collective work per person, for people who manage family tasks
    (§11.1). Information for planning only - never an automatic reassignment
    or a judgement (rules 14, 16)."""
    ctx = _Context(account, family_group)
    if not ctx.manage_collective:
        raise PermissionDeniedError("Only people who manage family tasks can see the workload view.")
    now = timezone.localtime()
    today = now.date()
    late = Q(due_date__lt=today) | Q(due_date=today, due_time__isnull=False, due_time__lte=now.time())
    rows = (Task.objects.filter(family_group=family_group, assignee__isnull=False).exclude(owner_type__in=[Task.OwnerType.PERSONAL, Task.OwnerType.HOUSEHOLD])
            .exclude(status__in=list(CLOSED) + [S.DRAFT, S.PROPOSED])
            .values("assignee__username", "assignee__person__preferred_name", "assignee__person__legal_name")
            .annotate(open=Count("id"), overdue=Count("id", filter=late),
                      critical=Count("id", filter=Q(priority=Task.Priority.CRITICAL))).order_by("-open"))
    # The person's name, not their account name; "username" stays for links.
    return [{"person": r["assignee__person__preferred_name"] or r["assignee__person__legal_name"] or r["assignee__username"],
             "username": r["assignee__username"], "open": r["open"], "overdue": r["overdue"], "critical": r["critical"]} for r in rows]


def notify_reviewers(task, actor):
    reviewers = [p.account for p in task.participants.filter(role=TaskParticipant.Role.REVIEWER).select_related("account")]
    if homes.is_home(task):
        reviewers = homes.checkers(task)
    _notify(reviewers or accountable_accounts(task), task, f"Ready for review: {task.title}", actor)


def on_completed(task, actor):
    if task.series_id:
        ensure_next_occurrence(task.series)
    if task.parent_id:
        parent = task.parent
        if not open_subtasks(parent):
            _notify(doers(parent) or accountable_accounts(parent), parent,
                    f"All subtasks are done: {parent.title}", actor)


def is_overdue(task, now=None) -> bool:
    """Past its due date, or past its due time on the day when it has one (develop-readiness R3)."""
    if not task.due_date or task.status in CLOSED:
        return False
    now = timezone.localtime(now) if now else timezone.localtime()
    if task.due_date < now.date():
        return True
    return bool(task.due_date == now.date() and task.due_time and task.due_time <= now.time().replace(microsecond=0))


def parse_time_or_none(value):
    """"14:30" or "14:30:00" into a time; blank clears it."""
    from django.utils.dateparse import parse_time

    from apps.platform.common.exceptions import ValidationPlatformError

    if value in (None, ""):
        return None
    t = parse_time(str(value))
    if t is None:
        raise ValidationPlatformError("Write the due time as hours and minutes, like 14:30.")
    return t.replace(second=0, microsecond=0)
