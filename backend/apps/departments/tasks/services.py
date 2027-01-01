"""D09 task access and operations (Phase 1).

Who may see a task (private by default, §15.1):
  - its creator and its assignee;
  - for a personal task: the owner, and people the owner has delegated D09
    "Task" viewing to (the shared DelegatedAuthority);
  - for a task owned by the family, a business, a property or a legal entity:
    holders of d09.tasks.view_collective or d09.tasks.manage_collective
    (for business/property/legal-entity tasks, only with sight of that record).
  Drafts are seen only by the people who may manage them. A family
  administrator gains nothing over private personal tasks.

Who may manage a task (edit, assign, review, verify, reopen, cancel, archive):
  the personal owner or their D09 "Task" edit delegate; for collective tasks,
  d09.tasks.manage_collective holders. The creator of a draft or proposal may
  edit it until it is published. Assignment never transfers ownership, so an
  assignee cannot edit the task's details, they work it through its states.
"""

from __future__ import annotations

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.authz.authority import has_delegated_authority
from apps.platform.authz.models import DelegatedAuthority
from apps.platform.authz.record_visibility import can_view_record
from apps.platform.authz.services import has_active_membership, has_permission
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import Task, TaskCategory, TaskChange

PERM_VIEW_COLLECTIVE = "d09.tasks.view_collective"
PERM_MANAGE_COLLECTIVE = "d09.tasks.manage_collective"

ENTITY_OWNER_TYPES = {
    Task.OwnerType.BUSINESS: "Business",
    Task.OwnerType.PROPERTY: "Property",
    Task.OwnerType.LEGAL_ENTITY: "LegalEntity",
}
S = Task.Status
OPEN_FOR_EDIT = {
    S.DRAFT, S.PROPOSED, S.AWAITING_ASSIGNMENT, S.ASSIGNED, S.ACCEPTED,
    S.IN_PROGRESS, S.ON_HOLD, S.BLOCKED, S.REJECTED,
}
ASSIGNABLE = {S.AWAITING_ASSIGNMENT, S.ASSIGNED, S.ACCEPTED}
CANCELLABLE = OPEN_FOR_EDIT | {S.UNDER_REVIEW}


# ---- access ------------------------------------------------------------------------


class _Context:
    def __init__(self, account, family_group):
        self.account = account
        self.family_group = family_group
        self.member = has_active_membership(person=account.person, family_group=family_group)
        self.manage_collective = self.member and has_permission(
            account=account, family_group=family_group, permission_code=PERM_MANAGE_COLLECTIVE
        )
        self.view_collective = self.manage_collective or (
            self.member
            and has_permission(account=account, family_group=family_group, permission_code=PERM_VIEW_COLLECTIVE)
        )
        self.delegators = (
            set(
                DelegatedAuthority.objects.filter(
                    family_group=family_group,
                    representative=account.person,
                    status=DelegatedAuthority.Status.APPROVED,
                    scopes__department="D09",
                    scopes__resource_type="Task",
                ).values_list("represented_id", flat=True)
            )
            if self.member
            else set()
        )
        self._delegated: dict = {}
        self._entities: dict = {}

    def delegated(self, person, action) -> bool:
        if person is None or person.id not in self.delegators:
            return False
        key = (person.id, action)
        if key not in self._delegated:
            self._delegated[key] = has_delegated_authority(
                representative_account=self.account,
                represented_person=person,
                family_group=self.family_group,
                department="D09",
                resource_type="Task",
                action=action,
            )
        return self._delegated[key]

    def sees_owner_record(self, task) -> bool:
        if task.owner_type not in ENTITY_OWNER_TYPES:
            return True
        key = (task.owner_type, task.owner_object_id)
        if key not in self._entities:
            self._entities[key] = can_view_record(
                account=self.account,
                family_group=self.family_group,
                object_type=ENTITY_OWNER_TYPES[task.owner_type],
                object_id=task.owner_object_id,
            )
        return self._entities[key]


def doers(task) -> list:
    """The people the task is for: the first, and any others. Any one of them may do it, for all of them."""
    if not task.assignee_id:
        return []
    return [task.assignee] + [p.account for p in task.participants.all()
                              if p.role == "assignee" and p.response != "declined" and p.account_id != task.assignee_id]


def is_doer(task, account) -> bool:
    return task.assignee_id == account.id or any(a.id == account.id for a in doers(task))


def done_by(account) -> Q:
    """The tasks that are for this person, alone or with others."""
    from .models import TaskParticipant

    return Q(assignee=account) | Q(assignee__isnull=False, id__in=TaskParticipant.objects.filter(
        account=account, role="assignee").exclude(response="declined").values("task_id"))


def _open_to_family(task) -> bool:
    """The family's own tasks are for every member to see: seeing one gives no right to change
    it. One made from another area's record (an emergency, a repair) still follows who may see that."""
    if task.owner_type != Task.OwnerType.FAMILY or task.status == S.DRAFT or task.source_object_type:
        return False
    # A part or a repeat of such a task says nothing about where it came from, so what it belongs to is asked.
    if task.series_id and task.series.occurrences.exclude(source_object_type="").exists():
        return False
    return not task.parent_id or _open_to_family(task.parent)


def _is_manager(ctx: _Context, task: Task, *, include_proposer=True) -> bool:
    if not ctx.member or task.family_group_id != ctx.family_group.id:
        return False
    if task.owner_type == Task.OwnerType.PERSONAL:
        if task.owner_person_id == ctx.account.person_id or ctx.delegated(task.owner_person, "edit"):
            return True
    elif ctx.manage_collective and ctx.sees_owner_record(task):
        return True
    return include_proposer and task.created_by_id == ctx.account.id and task.status in {S.DRAFT, S.PROPOSED}


def _can_view(ctx: _Context, task: Task) -> bool:
    if not ctx.member or task.family_group_id != ctx.family_group.id:
        return False
    return _open_to_family(task) or _concerns(ctx, task)


def concerns(*, account, task) -> bool:
    """More than looking on: this person may read the conversation and files, and write."""
    return _concerns(_Context(account, task.family_group), task)


def _concerns(ctx: _Context, task: Task) -> bool:
    """This person is on the task, manages it, or looks after tasks like it."""
    if not ctx.member or task.family_group_id != ctx.family_group.id:
        return False
    if _is_manager(ctx, task):
        return True
    if task.status == S.DRAFT:
        return False
    if task.created_by_id == ctx.account.id or task.assignee_id == ctx.account.id:
        return True
    # Phase 2: people involved in the task (unless they declined), and members
    # of its project. Uses prefetched rows when visible_tasks supplied them.
    if any(p.account_id == ctx.account.id and p.response != "declined" for p in task.participants.all()):
        return True
    if task.project_id and (task.project.manager_id == ctx.account.id
                            or any(m.id == ctx.account.id for m in task.project.members.all())):
        return True
    if task.owner_type == Task.OwnerType.PERSONAL:
        return ctx.delegated(task.owner_person, "view")
    return ctx.view_collective and ctx.sees_owner_record(task)


def can_view(*, account, task) -> bool:
    return _can_view(_Context(account, task.family_group), task)


def can_manage(*, account, task) -> bool:
    return _is_manager(_Context(account, task.family_group), task)


def visible_tasks(*, account, family_group, include_archived=False, concerning=False):
    """`concerning`: leave out the family's tasks this person can only look at (for their own calendar feed)."""
    ctx = _Context(account, family_group)
    if not ctx.member:
        return []
    q = (
        Q(created_by=account)
        | Q(assignee=account)
        | Q(owner_type=Task.OwnerType.PERSONAL, owner_person=account.person)
    )
    if ctx.delegators:
        q |= Q(owner_type=Task.OwnerType.PERSONAL, owner_person_id__in=list(ctx.delegators))
    if not concerning:
        q |= Q(owner_type=Task.OwnerType.FAMILY, source_object_type="") & ~Q(status=S.DRAFT)
    if ctx.view_collective:
        q |= ~Q(owner_type=Task.OwnerType.PERSONAL)
    q |= Q(participants__account=account) | Q(project__members=account) | Q(project__manager=account)
    qs = (
        Task.objects.filter(family_group=family_group)
        .filter(q)
        .select_related("category", "owner_person", "created_by", "assignee", "project")
        .prefetch_related("participants__account", "project__members")
        .distinct()
    )
    if not include_archived:
        qs = qs.exclude(status=S.ARCHIVED)
    allowed = _concerns if concerning else _can_view
    return [t for t in qs if allowed(ctx, t)]


def get_task(*, account, task_id, family_group) -> Task:
    try:
        task = Task.objects.select_related("category", "created_by", "assignee").get(
            id=task_id, family_group=family_group
        )
    except (Task.DoesNotExist, ValueError) as exc:
        raise PermissionDeniedError("Task not found.") from exc
    if not can_view(account=account, task=task):
        raise PermissionDeniedError("Task not found.")
    return task


def read_task(*, account, task_id, family_group) -> Task:
    """The task to look at only: also opens for the console when the member approved its private-access request.
    Anything that changes a task uses get_task."""
    try:
        return get_task(account=account, task_id=task_id, family_group=family_group)
    except PermissionDeniedError:
        from apps.platform.authz.private_access import opened_for

        if not opened_for(account=account, family_group=family_group, object_type="Task", object_id=task_id):
            raise
        return Task.objects.select_related("category", "created_by", "assignee").get(id=task_id, family_group=family_group)


# ---- history, audit, search -------------------------------------------------------


def _record(task, actor, action, changes=None, reason=""):
    TaskChange.objects.create(task=task, actor=actor, action=action, changes=changes or {}, reason=reason or "")
    record_audit(
        department="D09",
        action=f"task.{action}",
        summary=f"Task {action.replace('_', ' ')}: {task.title}",
        actor=actor,
        family_group=task.family_group,
        object_type="Task",
        object_id=str(task.id),
        after={"changes": changes or {}, "reason": reason or ""},
    )
    _index(task)


def _index(task):
    from apps.platform.search.models import SearchIndexEntry
    from apps.platform.search.services import upsert_index_entry

    if task.status in {S.ARCHIVED, S.DRAFT}:
        SearchIndexEntry.objects.filter(
            family_group=task.family_group, object_type="Task", object_id=str(task.id)
        ).delete()
        return
    upsert_index_entry(
        family_group=task.family_group,
        department="D09",
        object_type="Task",
        object_id=str(task.id),
        title=task.title,
        body=f"{task.get_status_display()} · {task.get_priority_display()}"[:1000],
        indexed_text=f"{task.title}\n{task.description}\n{task.expected_outcome}",
    )


# Batch 15, G5: reopening corrects a completion, and cancelling withdraws what was announced.
_CORRECTS = {
    "reopened": ("corrected", ("task.completed", "task.verified")),
    "cancelled": ("withdrawn", ("task.created", "task.proposed", "task.published", "task.submitted")),
}


def _activity(task, actor, verb):
    from apps.platform.activity.services import latest_event_for, publish_activity_event

    correction, earlier = _CORRECTS.get(verb, ("", ()))
    original = (
        latest_event_for(family_group=task.family_group, source_object_type="Task",
                         source_object_id=task.id, event_types=earlier)
        if earlier else None
    )
    publish_activity_event(
        family_group=task.family_group,
        department="D09",
        event_type=f"task.{verb}",
        title=f"Task {verb}: {task.title}",
        actor=actor,
        source_object_type="Task",
        source_object_id=str(task.id),
        corrects=original,
        correction=correction if original else "",
    )


def _notify_assignee(task, actor, already=()):
    """Tell the people it's for, except whoever did this and those it was already for."""
    from apps.platform.notifications.services import create_notification

    people = doers(task)
    for person in people:
        if person.id == actor.id or person.id in already:
            continue
        create_notification(
            recipient=person,
            department="D09",
            title=f"Task assigned to you: {task.title}",
            body="Any one of you can do it." if len(people) > 1 else "",
            family_group=task.family_group,
            locked_preview="A task was assigned to you",
            source_object_type="Task",
            source_object_id=str(task.id),
        )


# ---- create and edit ---------------------------------------------------------------


def _resolve_category(category_id, family_group):
    if not category_id:
        return None
    try:
        return TaskCategory.objects.get(
            Q(family_group__isnull=True) | Q(family_group=family_group), id=category_id, is_archived=False
        )
    except (TaskCategory.DoesNotExist, ValueError, Exception) as exc:
        raise ValidationPlatformError("Unknown category.") from exc


def _check_assignee(assignee, family_group):
    from apps.surfaces.console import is_console_person

    # The console manages tasks but never carries one out.
    if assignee is not None and is_console_person(assignee.person):
        raise ValidationPlatformError("Tasks can't be assigned to the console. Choose a family member.")
    if assignee is not None and not has_active_membership(person=assignee.person, family_group=family_group):
        raise ValidationPlatformError("Tasks can only be assigned to members of this family group.")


MAX_DOERS = 12


def _people(assignee, assignees, family_group) -> list:
    """Who a task is for, checked: `assignees`, or the one `assignee` older apps send. Each person once."""
    people = list({a.id: a for a in ([assignee] if assignees is None else assignees) if a is not None}.values())
    if len(people) > MAX_DOERS:
        raise ValidationPlatformError(f"A task can be for up to {MAX_DOERS} people.")
    for person in people:
        _check_assignee(person, family_group)
    return people


def _set_doers(task, people, actor) -> None:
    from .models import TaskParticipant

    wanted = {a.id: a for a in people[1:]}
    rows = task.participants.filter(role=TaskParticipant.Role.ASSIGNEE)
    rows.exclude(account_id__in=wanted).delete()
    rows.update(response=TaskParticipant.Response.PENDING, response_reason="")
    there = set(rows.values_list("account_id", flat=True))
    TaskParticipant.objects.bulk_create([TaskParticipant(task=task, account=a, role=TaskParticipant.Role.ASSIGNEE, added_by=actor)
                                         for a in people[1:] if a.id not in there])
    # Whoever does the work never also checks it.
    task.participants.filter(role__in=[TaskParticipant.Role.REVIEWER, TaskParticipant.Role.VERIFIER],
                             account_id__in=[a.id for a in people]).delete()
    getattr(task, "_prefetched_objects_cache", {}).pop("participants", None)


def _names(people) -> str | None:
    return ", ".join(a.username for a in people) or None


def create_task(
    *,
    account,
    family_group,
    title: str,
    owner_type: str = Task.OwnerType.PERSONAL,
    owner_person=None,
    owner_object_id: str = "",
    kind: str = Task.Kind.TASK,
    description: str = "",
    expected_outcome: str = "",
    completion_criteria: str = "",
    category_id=None,
    priority: str = Task.Priority.NORMAL,
    due_date=None,
    due_time=None,
    requires_verification: bool = False,
    assignee=None,
    assignees=None,
    responsibility=None,
    draft: bool = False,
    originating_department: str = "D09",
    source_object_type: str = "",
    source_object_id: str = "",
) -> Task:
    ctx = _Context(account, family_group)
    if not ctx.member:
        raise PermissionDeniedError("You are not a member of this family group.")
    title = (title or "").strip()
    if not title:
        raise ValidationPlatformError("A task needs a title.")
    try:
        owner_type = Task.OwnerType(owner_type or Task.OwnerType.PERSONAL).value
        kind = Task.Kind(kind or Task.Kind.TASK).value
        priority = Task.Priority(priority or Task.Priority.NORMAL).value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown owner type, kind or priority.") from exc

    proposal = False
    if owner_type == Task.OwnerType.PERSONAL:
        owner_person = owner_person or account.person
        if not has_active_membership(person=owner_person, family_group=family_group):
            raise ValidationPlatformError("The owner must be a member of this family group.")
        if owner_person.id != account.person_id and not ctx.delegated(owner_person, "create"):
            raise PermissionDeniedError(
                "You can create personal tasks only for yourself, or for someone who has "
                "delegated task creation to you."
            )
        owner_object_id = ""
    else:
        owner_person = None
        if owner_type in ENTITY_OWNER_TYPES:
            if not owner_object_id or not can_view_record(
                account=account, family_group=family_group,
                object_type=ENTITY_OWNER_TYPES[owner_type], object_id=owner_object_id,
            ):
                raise ValidationPlatformError("The owning record was not found.")
            owner_object_id = str(owner_object_id)
            if not ctx.manage_collective:
                raise PermissionDeniedError("You are not allowed to create tasks for that record.")
        else:
            owner_object_id = ""
            # Any member may propose a family task; publishing it is for managers.
            proposal = not ctx.manage_collective
    people = _people(assignee, assignees, family_group)
    if proposal and people:
        raise PermissionDeniedError("A proposed task cannot be assigned until it is accepted.")
    assignee = people[0] if people else None
    if responsibility is not None:
        if responsibility.kind != Task.Kind.RESPONSIBILITY or responsibility.family_group_id != family_group.id:
            raise ValidationPlatformError("That is not a responsibility in this family group.")
        if not _can_view(ctx, responsibility):
            raise ValidationPlatformError("Responsibility not found.")

    if draft:
        status = S.DRAFT
    elif proposal:
        status = S.PROPOSED
    elif assignee is None:
        status = S.AWAITING_ASSIGNMENT
    else:
        # Taking on your own task needs no separate acceptance.
        status = S.ACCEPTED if [a.id for a in people] == [account.id] else S.ASSIGNED

    with transaction.atomic():
        task = Task.objects.create(
            family_group=family_group,
            kind=kind,
            responsibility=responsibility,
            title=title[:255],
            description=description or "",
            expected_outcome=expected_outcome or "",
            completion_criteria=completion_criteria or "",
            category=_resolve_category(category_id, family_group),
            priority=priority,
            due_date=due_date or None,
            due_time=due_time if due_date else None,
            status=status,
            owner_type=owner_type,
            owner_person=owner_person,
            owner_object_id=owner_object_id,
            created_by=account,
            originating_department=(originating_department or "D09")[:8],
            source_object_type=(source_object_type or "")[:64],
            source_object_id=(source_object_id or "")[:64],
            assignee=assignee if status != S.DRAFT else None,
            assigned_by=account if assignee is not None and status != S.DRAFT else None,
            assigned_at=timezone.now() if assignee is not None and status != S.DRAFT else None,
            requires_verification=bool(requires_verification),
            reminder_days=[1, 0],  # Phase 2 default: the day before, and the day itself
        )
        if task.assignee_id:
            _set_doers(task, people, account)
        _record(task, account, "created", {"status": [None, status], "assignee": [None, _names(doers(task))]})
    if status != S.DRAFT:
        _activity(task, account, "proposed" if status == S.PROPOSED else "created")
        _notify_assignee(task, account)
    if status == S.PROPOSED:
        from .system import tell_publishers

        tell_publishers(task, account)
    return task


EDITABLE = {"title", "description", "expected_outcome", "completion_criteria", "priority", "due_date", "due_time", "requires_verification",
            "start_date", "deadline_kind", "reminder_days", "reminder_minutes"}


def _date_or_none(value):
    import datetime

    if value in (None, ""):
        return None
    if isinstance(value, datetime.date):
        return value
    try:
        return datetime.date.fromisoformat(str(value))
    except ValueError as exc:
        raise ValidationPlatformError("Dates are YYYY-MM-DD.") from exc


def update_task(*, account, task, changes: dict, reason: str = "") -> Task:
    if not can_manage(account=account, task=task):
        raise PermissionDeniedError("You are not allowed to change this task.")
    if task.status not in OPEN_FOR_EDIT:
        raise ValidationPlatformError(f"A task that is {task.get_status_display().lower()} can't be edited; reopen it first.")
    diff = {}
    for field in EDITABLE & set(changes):
        value = changes[field]
        if field == "title":
            value = (value or "").strip()[:255]
            if not value:
                raise ValidationPlatformError("A task needs a title.")
        elif field == "priority":
            try:
                value = Task.Priority(value).value
            except ValueError as exc:
                raise ValidationPlatformError("Unknown priority.") from exc
        elif field == "requires_verification":
            value = bool(value)
        elif field in ("due_date", "start_date"):
            value = _date_or_none(value)
        elif field == "due_time":
            from .work import parse_time_or_none

            value = parse_time_or_none(value)
        elif field == "deadline_kind":
            if value not in Task.DeadlineKind.values:
                raise ValidationPlatformError("A deadline is a target date or a mandatory one.")
        elif field == "reminder_days":
            if not isinstance(value, list) or len(value) > 6 or not all(isinstance(d, int) and 0 <= d <= 60 for d in value):
                raise ValidationPlatformError("Reminders are up to six whole numbers of days before the due date (0-60).")
            value = sorted(set(value), reverse=True)
        elif field == "reminder_minutes":
            from apps.platform.notifications import lead

            value = lead.clean(value)
        else:
            value = value or ""
        old = getattr(task, field)
        if old != value:
            diff[field] = [str(old) if old is not None else None, str(value) if value is not None else None]
            setattr(task, field, value)
    if "category_id" in changes:
        category = _resolve_category(changes["category_id"], task.family_group)
        if category != task.category:
            diff["category"] = [getattr(task.category, "name", None), getattr(category, "name", None)]
            task.category = category
    if task.due_date is None and task.due_time is not None:
        task.due_time = None  # a time means nothing without its day (develop-readiness R3 review)
    if task.start_date and task.due_date and task.start_date > task.due_date:
        raise ValidationPlatformError("The start date is after the due date.")
    if diff:
        task.save()
        _record(task, account, "updated", diff, reason)
    return task


def assign_task(*, account, task, assignee=None, assignees=None, reason: str = "") -> Task:
    """Assign, reassign or (nobody) unassign. Never changes the owner. With several `assignees`, any one of them can
    do it."""
    ctx = _Context(account, task.family_group)
    if not _is_manager(ctx, task, include_proposer=False):
        raise PermissionDeniedError("You are not allowed to assign this task.")
    if task.status not in ASSIGNABLE:
        raise ValidationPlatformError("This task can't be assigned in its current state.")
    people = _people(assignee, assignees, task.family_group)
    assignee = people[0] if people else None
    before = doers(task)
    old = _names(before)
    task.assignee = assignee
    task.assigned_by = account if assignee else None
    task.assigned_at = timezone.now() if assignee else None
    old_status = task.status
    if assignee is None:
        task.status = S.AWAITING_ASSIGNMENT
    else:
        task.status = S.ACCEPTED if [a.id for a in people] == [account.id] else S.ASSIGNED
    with transaction.atomic():
        task.save()
        _set_doers(task, people, account)
        _record(
            task, account, "assigned" if assignee else "unassigned",
            {"assignee": [old, _names(people)], "status": [old_status, task.status]}, reason,
        )
    _notify_assignee(task, account, already={a.id for a in before} if len(people) > 1 else ())
    return task


# ---- lifecycle ---------------------------------------------------------------------

# action: (allowed from, who: "assignee" | "manager" | "assignee_or_manager", reason required)
ACTIONS = {
    "propose": ({S.DRAFT}, "manager", False),
    "publish": ({S.DRAFT, S.PROPOSED}, "owner_manager", False),
    "accept": ({S.ASSIGNED}, "assignee", False),
    "decline": ({S.ASSIGNED}, "assignee", True),
    "start": ({S.ASSIGNED, S.ACCEPTED, S.ON_HOLD, S.BLOCKED, S.REJECTED}, "assignee", False),
    "hold": ({S.ACCEPTED, S.IN_PROGRESS, S.BLOCKED}, "assignee_or_manager", False),
    "block": ({S.ACCEPTED, S.IN_PROGRESS, S.ON_HOLD}, "assignee_or_manager", True),
    "submit": ({S.ACCEPTED, S.IN_PROGRESS}, "assignee", False),
    "approve": ({S.UNDER_REVIEW}, "owner_manager", False),
    "reject": ({S.UNDER_REVIEW}, "owner_manager", True),
    "verify": ({S.COMPLETED}, "owner_manager", False),
    "reopen": ({S.COMPLETED, S.VERIFIED}, "owner_manager", True),
    "cancel": (CANCELLABLE, "manager", None),
    "archive": ({S.COMPLETED, S.VERIFIED, S.CANCELLED}, "owner_manager", False),
    "restore": ({S.ARCHIVED}, "owner_manager", False),
}


def _may(ctx: _Context, task: Task, action: str) -> bool:
    """Whether this person holds the power for an action, whatever the task's status."""
    who = ACTIONS[action][1]
    account = ctx.account
    is_assignee = is_doer(task, account)
    if who == "assignee":
        ok = is_assignee
    elif who == "owner_manager":
        ok = _is_manager(ctx, task, include_proposer=False)
    elif who == "manager":
        ok = _is_manager(ctx, task)
    else:
        ok = is_assignee or _is_manager(ctx, task, include_proposer=False)
    if not ok and action in ("approve", "reject"):
        from .work import designated

        ok = designated(task, account, "reviewer")
    if not ok and action == "verify":
        from .work import designated

        ok = designated(task, account, "verifier")
    return ok


def allowed_actions(*, account, task) -> dict:
    """What this person may do to the task now: the apps show exactly these, the server still decides."""
    ctx = _Context(account, task.family_group)
    out = {}
    for action, (allowed_from, _who, _reason) in ACTIONS.items():
        ok = task.status in allowed_from and _may(ctx, task, action)
        if ok and action in ("approve", "reject", "verify") and task.completion_claimed_by_id == account.id:
            ok = False  # never review or verify your own claim
        if ok and action == "verify" and task.completed_by_id == account.id and task.requires_verification:
            ok = False  # nor verify what you approved
        out[action] = ok
    manager = _is_manager(ctx, task, include_proposer=False)
    out["edit"] = _is_manager(ctx, task) and task.status in OPEN_FOR_EDIT
    out["assign"] = manager and task.status in ASSIGNABLE and task.status not in {S.DRAFT, S.PROPOSED}
    out["structure"] = manager  # people, subtasks, dependencies, repeat (work._require_manager)
    out["comment"] = _concerns(ctx, task)
    out["handover"] = is_doer(task, account) and task.status not in {S.COMPLETED, S.VERIFIED, S.CANCELLED, S.ARCHIVED}
    return out


@transaction.atomic
def _act(account, task, action: str, reason: str) -> str:
    """Check and make the change; the new status. The task is read again and held first, so when two people it is for
    answer at once, the second is checked against what the first did."""
    task.refresh_from_db(from_queryset=Task.objects.select_for_update())
    allowed_from, who, needs_reason = ACTIONS[action]
    ctx = _Context(account, task.family_group)
    if not _may(ctx, task, action):
        raise PermissionDeniedError("You are not allowed to do that to this task.")
    if task.status not in allowed_from:
        raise ValidationPlatformError(f"You can't {action} a task that is {task.get_status_display().lower()}.")
    if action in ("start", "submit", "approve"):
        from .work import check_can_progress

        task._acting_account = account  # blocker messages respect what this person may see
        check_can_progress(task, action)
    if needs_reason is None:  # cancelling: a reason unless it never got going
        needs_reason = task.status not in {S.DRAFT, S.PROPOSED}
    if needs_reason and not reason:
        raise ValidationPlatformError(f"Give a reason to {action} this task.")

    now = timezone.now()
    old = task.status
    extra = {}
    if action == "propose":
        new = S.PROPOSED
    elif action == "publish":
        new = S.AWAITING_ASSIGNMENT if task.assignee_id is None else S.ASSIGNED
    elif action == "accept":
        new = S.ACCEPTED
    elif action == "decline":
        # Back to whoever arranges it, with the explanation (§6.2).
        extra = {"declined_by": account.username}
        left = [a for a in doers(task) if a.id != account.id]
        if left:  # it's still for the others
            new = task.status
            task.assignee = left[0]
        else:
            new = S.AWAITING_ASSIGNMENT
            task.assignee = None
            task.assigned_at = None
    elif action == "start":
        new = S.IN_PROGRESS
    elif action == "hold":
        new = S.ON_HOLD
    elif action == "block":
        new = S.BLOCKED
    elif action == "submit":
        task.completion_claimed_by, task.completion_claimed_at = account, now
        if task.requires_verification:
            new = S.UNDER_REVIEW
        else:
            new = S.COMPLETED
            task.completed_by, task.completed_at = account, now
    elif action in {"approve", "reject", "verify"}:
        # Separation of duties (§15.3): never review or verify your own claim.
        if task.completion_claimed_by_id == account.id:
            raise PermissionDeniedError("You can't review or verify your own completion claim.")
        if action == "approve":
            new = S.COMPLETED
            task.completed_by, task.completed_at = account, now
        elif action == "reject":
            new = S.REJECTED
        else:
            if task.completed_by_id == account.id and task.requires_verification:
                raise PermissionDeniedError("Verification must be independent of the reviewer.")
            new = S.VERIFIED
            task.verified_by, task.verified_at = account, now
    elif action == "reopen":
        # The earlier completion stays in the history (§4.3, §24 rule 6).
        extra = {
            "previous_completion": {
                "claimed_by": getattr(task.completion_claimed_by, "username", None),
                "completed_by": getattr(task.completed_by, "username", None),
                "verified_by": getattr(task.verified_by, "username", None),
            }
        }
        new = S.IN_PROGRESS if task.assignee_id else S.AWAITING_ASSIGNMENT
        task.completion_claimed_by = task.completed_by = task.verified_by = None
        task.completion_claimed_at = task.completed_at = task.verified_at = None
    elif action == "cancel":
        new = S.CANCELLED
    elif action == "archive":
        task.status_before_archive = old
        new = S.ARCHIVED
    else:  # restore
        new = task.status_before_archive or S.COMPLETED
        task.status_before_archive = ""

    task.status = new
    task.save()
    if action == "decline":
        _set_doers(task, left, account)
    _record(task, account, action, {"status": [old, new], **extra}, reason)
    return new


def perform_action(*, account, task, action: str, reason: str = "") -> Task:
    if action not in ACTIONS:
        raise ValidationPlatformError(f"Unknown action '{action}'.")
    reason = (reason or "").strip()
    new = _act(account, task, action, reason)
    if action in {"publish", "submit", "approve", "verify", "cancel", "reopen"}:
        _activity(task, account, {"publish": "published", "submit": "submitted", "approve": "completed",
                                  "verify": "verified", "cancel": "cancelled", "reopen": "reopened"}[action])
    if action == "publish":
        _notify_assignee(task, account)
    if action == "propose":
        from .system import tell_publishers

        tell_publishers(task, account)
    from . import work

    if action == "decline":
        work._notify(work.accountable_accounts(task) + [task.assigned_by], task,
                     f"{account.username} declined the task: {task.title}", account, reason)
    elif action == "submit" and new == S.UNDER_REVIEW:
        work.notify_reviewers(task, account)
    elif action == "block" and task.block_resolver_id:
        work._notify([task.block_resolver], task, f"A task is blocked and needs you: {task.title}", account, reason)
    if action == "submit" and new == S.COMPLETED:
        others = [a for a in doers(task) if a.id != account.id]
        if others:
            work._notify(others, task, f"Done by {work.shown_name(account)}: {task.title}", account)
    if new == S.COMPLETED:
        work.on_completed(task, account)
    return task
