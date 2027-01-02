import datetime

from django.db.models import Q
from django.utils.dateparse import parse_date
from apps.platform.common.paging import paged, wants_page
from apps.platform.common.api.filters import date_param, flag, person_ids
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import ValidationPlatformError
from apps.platform.identity.models import Person, UserAccount
from apps.platform.notifications import lead, rings

from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError

from . import homes, services, work
from .models import ChecklistItem, Project, Task, TaskCategory, TaskDependency, TaskParticipant, TaskSeries


def _household(task) -> dict | None:
    home = homes.of(task)
    return {"id": str(home.id), "name": home.name} if home is not None else None


def _serialize(task: Task, account) -> dict:
    return {
        "id": str(task.id),
        "kind": task.kind,
        "responsibility_id": str(task.responsibility_id) if task.responsibility_id else None,
        "title": task.title,
        "description": task.description,
        "expected_outcome": task.expected_outcome,
        "completion_criteria": task.completion_criteria,
        "category": {"id": str(task.category_id), "name": task.category.name} if task.category_id else None,
        "priority": task.priority,
        "due_date": task.due_date,
        "due_time": task.due_time.strftime("%H:%M") if task.due_time else None,
        "status": task.status,
        "owner_type": task.owner_type,
        "owner_person_id": str(task.owner_person_id) if task.owner_person_id else None,
        "owner_object_id": task.owner_object_id or None,
        "household": _household(task),
        "for_name": task.for_person.display_name if task.for_person_id else None,
        "created_by": task.created_by.username,
        "originating_department": task.originating_department,
        "assignee": task.assignee.username if task.assignee_id else None,
        # Everyone it is for, the first included: any one of them can do it.
        "assignees": [a.username for a in services.doers(task)],
        "requires_verification": task.requires_verification,
        "completion_claimed_by": task.completion_claimed_by.username if task.completion_claimed_by_id else None,
        "completed_by": task.completed_by.username if task.completed_by_id else None,
        "verified_by": task.verified_by.username if task.verified_by_id else None,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
        "can_manage": services.can_manage(account=account, task=task),
        "is_mine": services.is_doer(task, account),
        # Phase 2
        "start_date": task.start_date,
        "deadline_kind": task.deadline_kind,
        "parent_id": str(task.parent_id) if task.parent_id else None,
        "project": {"id": str(task.project_id), "name": task.project.name} if task.project_id else None,
        "series_id": str(task.series_id) if task.series_id else None,
        "overdue": work.is_overdue(task),
        "reminder_days": task.reminder_days,
        "reminder_minutes": lead.times(task.reminder_minutes),
        "reminders_usual": task.reminder_minutes is None,
        "reminders_snoozed_until": task.reminders_snoozed_until,
    }


def _detail(task: Task, account) -> dict:
    """Everything about one task, for people who can see it."""
    data = _serialize(task, account)
    parent = task.parent if task.parent_id and services.can_view(account=account, task=task.parent) else None
    data.update({
        "parent": {"id": str(parent.id), "title": parent.title} if parent else None,
        "rings": rings.is_on(account=account, kind="Task", object_id=task.id),
        "accountable": [a.username for a in work.accountable_accounts(task)],
        "participants": [{"id": str(p.id), "username": p.account.username, "role": p.role, "response": p.response,
                          "response_reason": p.response_reason, "is_me": p.account_id == account.id}
                         for p in task.participants.select_related("account") if p.role != "assignee"],
        "checklist": [{"id": str(c.id), "text": c.text, "done": c.done_at is not None,
                       "done_by": c.done_by.username if c.done_by_id else None} for c in task.checklist.select_related("done_by")],
        "subtasks": [{"id": str(t.id), "title": t.title, "status": t.status, "assignee": t.assignee.username if t.assignee_id else None,
                      "due_date": t.due_date, "overdue": work.is_overdue(t)} for t in task.subtasks.select_related("assignee").exclude(status=Task.Status.ARCHIVED).order_by("created_at")
                     if services.can_view(account=account, task=t)],
        "hidden_subtasks": sum(1 for t in task.subtasks.exclude(status=Task.Status.ARCHIVED) if not services.can_view(account=account, task=t)),
        "dependencies": [{"id": str(d.id), "depends_on_id": str(d.depends_on_id),
                          "title": d.depends_on.title if services.can_view(account=account, task=d.depends_on) else "A task you can't see",
                          "status": d.depends_on.status, "done": d.depends_on.status in work.DONE}
                         for d in task.dependencies.select_related("depends_on")],
        "blockers": work.blockers(task, viewer=account),
        "comments": [{"id": str(c.id), "author": c.author.username, "kind": c.kind, "body": c.body, "at": c.created_at}
                     for c in task.comments.select_related("author")] if services.concerns(account=account, task=task) else [],
        "series": ({"id": str(task.series.id), "frequency": task.series.frequency, "interval": task.series.interval,
                    "weekdays": task.series.weekdays, "until": task.series.until, "active": task.series.is_active} if task.series_id else None),
        "is_reviewer": work.designated(task, account, "reviewer"),
        "is_verifier": work.designated(task, account, "verifier"),
        "can": services.allowed_actions(account=account, task=task),
    })
    # Display names for every username shown, so the apps name people rather than accounts.
    usernames = {data.get(k) for k in ("created_by", "assignee", "completion_claimed_by", "completed_by", "verified_by")}
    usernames |= set(data["assignees"]) | set(data["accountable"]) | {p["username"] for p in data["participants"]}
    usernames |= {c["done_by"] for c in data["checklist"]} | {t["assignee"] for t in data["subtasks"]}
    usernames |= {c["author"] for c in data["comments"]}
    from apps.platform.identity.models import UserAccount

    data["names"] = {u.username: (u.person.display_name if u.person_id else u.username)
                     for u in UserAccount.objects.filter(username__in=[x for x in usernames if x]).select_related("person")}
    return data


def _bool(value) -> bool:
    return str(value).lower() in {"1", "true", "yes", "on"}


def _accounts(usernames):
    """The people named in `assignees`; None when an older app sent none."""
    if usernames is None:
        return None
    if not isinstance(usernames, list) or not all(isinstance(u, str) for u in usernames):
        raise ValidationPlatformError("assignees is a list of usernames.")
    return [_account(u) for u in usernames if u.strip()]


def _new_subtasks(rows) -> list[dict]:
    """The subtasks written in the New task form: a title each, with an optional person and due date."""
    if rows in (None, ""):
        return []
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise ValidationPlatformError("subtasks is a list, each with a title.")
    return [{"title": str(r.get("title") or "").strip(), "assignee": _account(r.get("assignee")),
             "due_date": _date(r.get("due_date"))} for r in rows]


def _account(username):
    if not username:
        return None
    account = UserAccount.objects.filter(username=str(username).strip()).first()
    if account is None:
        raise ValidationPlatformError("No such user.")
    return account


class CategoryListView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        qs = TaskCategory.objects.filter(Q(family_group__isnull=True) | Q(family_group=family), is_archived=False)
        return Response([{"id": str(c.id), "code": c.code, "name": c.name} for c in qs])


OPEN_STATUSES = {"draft", "proposed", "awaiting_assignment", "assigned", "accepted", "in_progress", "on_hold", "blocked", "under_review", "rejected"}


def _people_of(task) -> dict[str, set[str]]:
    """Who a task is about, by role, as person ids."""
    def pid(account):
        return str(account.person_id) if account is not None and account.person_id else None

    return {
        "assigned": {p for p in map(pid, services.doers(task)) if p},
        "created": {p for p in [pid(task.created_by)] if p},
        "owner": {str(task.owner_person_id)} if task.owner_person_id else set(),
        "involved": {p for p in (pid(x.account) for x in task.participants.all() if x.response != "declined") if p},
    }


def _admin_filters(tasks, params):
    """The administrator view's filters. They only narrow."""
    people = person_ids(params)
    if people is not None:
        role = (params.get("role") or "").strip()
        roles = [role] if role in {"assigned", "created", "owner", "involved"} else ["assigned", "created", "owner", "involved"]
        tasks = [t for t in tasks if any(_people_of(t)[r] & people for r in roles)]
    today = timezone.localdate()
    if flag(params, "overdue"):
        tasks = [t for t in tasks if t.status in OPEN_STATUSES and work.is_overdue(t)]
    due_from, due_to = date_param(params, "due_from"), date_param(params, "due_to")
    if due_from:
        tasks = [t for t in tasks if t.due_date and t.due_date >= due_from]
    if due_to:
        tasks = [t for t in tasks if t.due_date and t.due_date <= due_to]
    for name, attr in (("category", "category_id"), ("project", "project_id")):
        if params.get(name):
            tasks = [t for t in tasks if str(getattr(t, attr) or "") == params[name]]
    if params.get("priority"):
        wanted = set(params["priority"].split(","))
        tasks = [t for t in tasks if t.priority in wanted]
    if params.get("household"):
        tasks = [t for t in tasks if homes.is_home(t) and t.owner_object_id == params["household"]]
    if params.get("owner_type"):
        wanted = set(params["owner_type"].split(","))
        tasks = [t for t in tasks if t.owner_type in wanted]
    return tasks


def _row(account, tasks):
    """How a task shows in a list: its own fields, and how far its subtasks have got."""
    counts = work.subtask_counts(tasks)

    def row(task) -> dict:
        finished, total = counts.get(task.id, (0, 0))
        return {**_serialize(task, account), "subtasks_done": finished, "subtasks_total": total}

    return row


class TaskListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        params = request.query_params
        tasks = services.visible_tasks(
            account=request.user, family_group=family, include_archived=_bool(params.get("archived"))
        )
        if params.get("mine"):
            tasks = [t for t in tasks if services.is_doer(t, request.user)]
        if params.get("status"):
            wanted = set(params["status"].split(","))
            tasks = [t for t in tasks if t.status in wanted]
        if params.get("q"):
            q = params["q"].strip().lower()
            tasks = [t for t in tasks if q in t.title.lower() or q in t.description.lower()]
        tasks = _admin_filters(tasks, params)
        # Page numbers: overdue first, then by due date,
        # so every page follows on from the last and no task shows on two pages.
        if wants_page(request):
            today = timezone.localdate()
            tasks = sorted(tasks, key=lambda t: (
                not (t.status in OPEN_STATUSES and work.is_overdue(t)),
                t.due_date or datetime.date.max, t.title.lower(), str(t.id)))
            return paged(request, tasks, _row(request.user, tasks))
        shown = tasks[:500]
        row = _row(request.user, shown)
        return Response([row(t) for t in shown])

    def post(self, request):
        family = resolve_family_group(request)
        data = request.data
        owner_person = None
        if data.get("owner_person_id"):
            owner_person = Person.objects.filter(id=data["owner_person_id"]).first()
            if owner_person is None:
                raise ValidationPlatformError("Owner not found.")
        responsibility = None
        if data.get("responsibility_id"):
            responsibility = services.get_task(
                account=request.user, task_id=data["responsibility_id"], family_group=family
            )
        assignee, assignees, for_person = _account(data.get("assignee")), _accounts(data.get("assignees")), None
        if data.get("for_member_id") and data.get("owner_type") == homes.HOUSEHOLD:
            assignees, for_person = homes.prepare(
                account=request.user, family_group=family, household_id=data.get("owner_object_id"), member_id=data["for_member_id"],
                people=assignees or [a for a in [assignee] if a is not None])
        task = work.create_repeating(
            account=request.user,
            repeat=data.get("repeat"),
            subtasks=_new_subtasks(data.get("subtasks")),
            family_group=family,
            title=data.get("title") or "",
            owner_type=data.get("owner_type") or Task.OwnerType.PERSONAL,
            owner_person=owner_person,
            owner_object_id=data.get("owner_object_id") or "",
            kind=data.get("kind") or Task.Kind.TASK,
            description=data.get("description") or "",
            expected_outcome=data.get("expected_outcome") or "",
            completion_criteria=data.get("completion_criteria") or "",
            category_id=data.get("category_id") or None,
            priority=data.get("priority") or Task.Priority.NORMAL,
            due_date=parse_date(str(data.get("due_date") or "")) or None,
            due_time=work.parse_time_or_none(data.get("due_time")),
            requires_verification=_bool(data.get("requires_verification")),
            assignee=assignee,
            assignees=assignees,
            for_person=for_person,
            responsibility=responsibility,
            draft=_bool(data.get("draft")),
        )
        from apps.platform.common.undo import token_for

        return Response({**_serialize(task, request.user), "undo": token_for(request.user, "task", task)}, status=status.HTTP_201_CREATED)


class TaskHouseholdsView(APIView):
    """GET: [{id, name, people: [{member_id, username, name, staff, can_open}]}]: the households this person can make tasks for."""

    def get(self, request):
        return Response(homes.choices(request.user, resolve_family_group(request)))


class TaskDetailView(APIView):
    def get(self, request, task_id):
        family = resolve_family_group(request)
        task = services.read_task(account=request.user, task_id=task_id, family_group=family)
        return Response(_detail(task, request.user))

    def patch(self, request, task_id):
        family = resolve_family_group(request)
        task = services.get_task(account=request.user, task_id=task_id, family_group=family)
        changes = request.data.dict() if hasattr(request.data, "dict") else dict(request.data)
        reason = changes.pop("reason", "") or ""
        if "due_date" in changes:
            changes["due_date"] = parse_date(str(changes["due_date"] or "")) or None
        if "requires_verification" in changes:
            changes["requires_verification"] = _bool(changes["requires_verification"])
        task = services.update_task(account=request.user, task=task, changes=changes, reason=reason)
        return Response(_detail(task, request.user))


class TaskAssignView(APIView):
    def post(self, request, task_id):
        family = resolve_family_group(request)
        task = services.get_task(account=request.user, task_id=task_id, family_group=family)
        if "assignee" not in request.data and "assignees" not in request.data:
            # An empty request used to answer 200 and change nothing.
            raise ValidationPlatformError("Say who to assign it to, or send an empty assignee to unassign it.")
        task = services.assign_task(
            account=request.user,
            task=task,
            assignee=_account(request.data.get("assignee")),
            assignees=_accounts(request.data.get("assignees")),
            reason=request.data.get("reason") or "",
        )
        return Response(_serialize(task, request.user))


class TaskActionView(APIView):
    def post(self, request, task_id):
        family = resolve_family_group(request)
        task = services.get_task(account=request.user, task_id=task_id, family_group=family)
        task = services.perform_action(
            account=request.user,
            task=task,
            action=request.data.get("action") or "",
            reason=request.data.get("reason") or "",
        )
        return Response(_serialize(task, request.user))


class TaskHistoryView(APIView):
    def get(self, request, task_id):
        family = resolve_family_group(request)
        task = services.read_task(account=request.user, task_id=task_id, family_group=family)
        return Response(
            [
                {
                    "action": h.action,
                    "actor": h.actor.username if h.actor_id else None,
                    "changes": h.changes,
                    "reason": h.reason,
                    "at": h.created_at,
                }
                for h in task.history.select_related("actor")
            ]
        )


# ---- Phase 2 ---------------------------------------------------------------


def _task(request, task_id):
    family = resolve_family_group(request)
    return services.get_task(account=request.user, task_id=task_id, family_group=family)


def _date(value):
    if value in (None, ""):
        return None
    parsed = parse_date(str(value))
    if parsed is None:
        raise ValidationPlatformError("Dates are YYYY-MM-DD.")
    return parsed


class ParticipantView(APIView):
    def post(self, request, task_id):
        task = _task(request, task_id)
        work.add_participant(account=request.user, task=task, user=_account(request.data.get("username")),
                             role=request.data.get("role") or "")
        return Response(_detail(task, request.user), status=status.HTTP_201_CREATED)


class ParticipantDetailView(APIView):
    def post(self, request, task_id, participant_id):
        task = _task(request, task_id)
        p = TaskParticipant.objects.filter(id=participant_id, task=task).first()
        if p is None:
            raise PermissionDeniedError("Not found.")
        work.respond(account=request.user, task=task, participant=p, accept=_bool(request.data.get("accept")),
                     reason=request.data.get("reason") or "")
        return Response(_detail(task, request.user))

    def delete(self, request, task_id, participant_id):
        task = _task(request, task_id)
        p = TaskParticipant.objects.filter(id=participant_id, task=task).first()
        if p is None:
            raise PermissionDeniedError("Not found.")
        work.remove_participant(account=request.user, task=task, participant=p, reason=request.query_params.get("reason") or "")
        return Response(status=status.HTTP_204_NO_CONTENT)


class HandoverView(APIView):
    def post(self, request, task_id):
        task = work.handover(account=request.user, task=_task(request, task_id), to=_account(request.data.get("username")),
                             reason=request.data.get("reason") or "")
        return Response(_detail(task, request.user))


class SubtaskView(APIView):
    def post(self, request, task_id):
        sub = work.create_subtask(account=request.user, parent=_task(request, task_id), title=request.data.get("title") or "",
                                  assignee=_account(request.data.get("assignee")), due_date=_date(request.data.get("due_date")),
                                  description=request.data.get("description") or "")
        return Response(_serialize(sub, request.user), status=status.HTTP_201_CREATED)


class ChecklistView(APIView):
    def post(self, request, task_id):
        task = _task(request, task_id)
        work.checklist_add(account=request.user, task=task, text=request.data.get("text") or "")
        return Response(_detail(task, request.user), status=status.HTTP_201_CREATED)


class ChecklistItemView(APIView):
    def _item(self, request, item_id):
        family = resolve_family_group(request)
        item = ChecklistItem.objects.select_related("task").filter(id=item_id, task__family_group=family).first()
        if item is None or not services.can_view(account=request.user, task=item.task):
            raise PermissionDeniedError("Not found.")
        return item

    def patch(self, request, item_id):
        item = work.checklist_toggle(account=request.user, item=self._item(request, item_id), done=_bool(request.data.get("done")))
        return Response(_detail(item.task, request.user))

    def delete(self, request, item_id):
        item = self._item(request, item_id)
        task = item.task
        work.checklist_remove(account=request.user, item=item)
        return Response(_detail(task, request.user))


class DependencyView(APIView):
    def post(self, request, task_id):
        family = resolve_family_group(request)
        task = _task(request, task_id)
        other = services.get_task(account=request.user, task_id=request.data.get("depends_on_id"), family_group=family)
        work.add_dependency(account=request.user, task=task, depends_on=other, note=request.data.get("note") or "")
        return Response(_detail(task, request.user), status=status.HTTP_201_CREATED)


class DependencyDetailView(APIView):
    def delete(self, request, dependency_id):
        family = resolve_family_group(request)
        dep = TaskDependency.objects.select_related("task", "depends_on").filter(id=dependency_id, task__family_group=family).first()
        if dep is None or not services.can_view(account=request.user, task=dep.task):
            raise PermissionDeniedError("Not found.")
        task = dep.task
        work.remove_dependency(account=request.user, dependency=dep)
        return Response(_detail(task, request.user))


class CommentView(APIView):
    def post(self, request, task_id):
        task = _task(request, task_id)
        work.add_comment(account=request.user, task=task, body=request.data.get("body") or "", kind=request.data.get("kind") or "comment")
        return Response(_detail(task, request.user), status=status.HTTP_201_CREATED)


class RepeatView(APIView):
    def post(self, request, task_id):
        task = _task(request, task_id)
        work.make_recurring(account=request.user, task=task, frequency=request.data.get("frequency") or "",
                            interval=request.data.get("interval") or 1, weekdays=request.data.get("weekdays"),
                            until=_date(request.data.get("until")))
        return Response(_detail(task, request.user), status=status.HTTP_201_CREATED)


class SeriesView(APIView):
    def post(self, request, series_id):
        family = resolve_family_group(request)
        series = TaskSeries.objects.filter(id=series_id, family_group=family).first()
        if series is None:
            raise PermissionDeniedError("Not found.")
        action = request.data.get("action")
        if action == "update":
            changes = request.data.get("changes") or {}
            return Response({"updated_occurrences": work.update_series(account=request.user, series=series, changes=changes)})
        if action == "stop":
            work.stop_series(account=request.user, series=series, reason=request.data.get("reason") or "")
            return Response({"active": False})
        raise ValidationPlatformError("Unknown action.")


class SnoozeView(APIView):
    def post(self, request, task_id):
        task = work.snooze(account=request.user, task=_task(request, task_id), until=_date(request.data.get("until")))
        return Response(_detail(task, request.user))


class TaskProjectView(APIView):
    def post(self, request, task_id):
        family = resolve_family_group(request)
        project = None
        if request.data.get("project_id"):
            project = Project.objects.filter(id=request.data["project_id"], family_group=family).first()
            if project is None:
                raise PermissionDeniedError("Project not found.")
        task = work.add_to_project(account=request.user, task=_task(request, task_id), project=project)
        return Response(_detail(task, request.user))


def _project(p, account, detail=False) -> dict:
    data = {"id": str(p.id), "name": p.name, "objective": p.objective, "owner_type": p.owner_type, "status": p.status,
            "manager": p.manager.username, "members": [m.username for m in p.members.all()], "start_date": p.start_date,
            "target_date": p.target_date, "can_manage": work.can_manage_project(account, p), **work.project_summary(p, account)}
    if detail:
        ctx = services._Context(account, p.family_group)
        data["tasks"] = [_serialize(t, account) for t in p.tasks.exclude(status=Task.Status.ARCHIVED).select_related(
            "category", "created_by", "assignee", "project") if services._can_view(ctx, t)]
    return data


class ProjectListView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        return Response([_project(p, request.user) for p in work.visible_projects(account=request.user, family_group=family)])

    def post(self, request):
        family = resolve_family_group(request)
        members = [_account(u) for u in (request.data.get("members") or []) if u]
        p = work.create_project(account=request.user, family_group=family, name=request.data.get("name") or "",
                                objective=request.data.get("objective") or "", owner_type=request.data.get("owner_type") or "personal",
                                manager=_account(request.data.get("manager")) if request.data.get("manager") else None,
                                members=members, start_date=_date(request.data.get("start_date")),
                                target_date=_date(request.data.get("target_date")))
        return Response(_project(p, request.user, detail=True), status=status.HTTP_201_CREATED)


class ProjectDetailView(APIView):
    def _get(self, request, project_id):
        family = resolve_family_group(request)
        p = Project.objects.filter(id=project_id, family_group=family).first()
        if p is None or not work.can_see_project(request.user, p):
            raise PermissionDeniedError("Project not found.")
        return p

    def get(self, request, project_id):
        return Response(_project(self._get(request, project_id), request.user, detail=True))

    def patch(self, request, project_id):
        p = self._get(request, project_id)
        if not work.can_manage_project(request.user, p):
            raise PermissionDeniedError("Only the project's manager or owner can change it.")
        if "status" in request.data:
            if request.data["status"] not in Project.Status.values:
                raise ValidationPlatformError("Unknown status.")
            p.status = request.data["status"]
        for field in ("name", "objective"):
            if field in request.data:
                setattr(p, field, (request.data[field] or "").strip() or getattr(p, field))
        if "target_date" in request.data:
            p.target_date = _date(request.data["target_date"])
        if "members" in request.data:
            members = [_account(u) for u in request.data["members"] if u]
            for m in members:
                work._member(m, p.family_group)
            p.members.set({m.id for m in members} | {p.manager_id})
        p.save()
        return Response(_project(p, request.user, detail=True))


class WorkloadView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        return Response(work.workload(account=request.user, family_group=family))
