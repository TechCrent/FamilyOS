"""Create a task (Change): runs tasks' own `create_task` as the person."""

from __future__ import annotations

import re

from ..office import is_console
from . import Action, ActionError, Field, Prepared, date, display, member_options, options, person, text


def _who(account, family_group, names):
    """(the accounts it's for, how the card says it): "Ama, Kofi" is for any one of them, and so is the list of ids
    chosen on the card. The console is never given a task: without a name it's left open."""
    asked = names if isinstance(names, list) else [n.strip() for n in re.split(r"[,;&]|\b(?:and|or)\b", names or "") if n.strip()]
    found = [person(account=account, family_group=family_group, name=n) for n in asked or [""]]
    people = [p for p in {p.id: p for p in found}.values() if not (is_console(account) and p.id == account.id)]
    said = ["You" if p.id == account.id else display(p) for p in people]
    return people, f"Any of {', '.join(said)}" if len(said) > 1 else said[0] if said else "Nobody yet"


def _ids(people) -> str:
    return ",".join(str(p.id) for p in people)


def _priority(said: str) -> str:
    said = (said or "normal").strip().lower()
    return "normal" if said == "medium" else said


def _shared_fields(account, family_group, values) -> list[Field]:
    from apps.departments.tasks.models import Task

    console = is_console(account)
    return [Field("assignee", "For", [i for i in (values["assignee"] or "").split(",") if i], "many", required=not console,
                  options=member_options(account, family_group, me="" if console else "You")),
            Field("due_date", "Due", values["due_date"] or "", "date"),
            Field("priority", "Priority", values["priority"], "choice", options(Task.Priority.choices), required=True)]


def _categories(family_group):
    from django.db.models import Q

    from apps.departments.tasks.models import TaskCategory

    return TaskCategory.objects.filter(Q(family_group__isnull=True) | Q(family_group=family_group), is_archived=False)


def _owner(account) -> dict:
    """The console makes the family's tasks, as its Tasks page does; anyone else makes their own."""
    return {"owner_type": "family"} if is_console(account) else {}


def _people(values) -> list:
    """The people on the card. An older card names one; the fields keep several as ids joined by commas."""
    from apps.platform.identity.models import UserAccount

    ids = [i for i in (values["assignee"] or "").split(",") if i]
    found = {str(a.id): a for a in UserAccount.objects.filter(id__in=ids)}
    if len(found) != len(set(ids)):
        raise ActionError("Someone on this card is no longer in the family. Ask again.")
    return [found[i] for i in dict.fromkeys(ids)]


class _Tasks(Action):
    def undo(self, *, account, family_group, result) -> None:
        from apps.departments.tasks.services import get_task, perform_action

        for task_id in result.get("made") or [result["id"]]:
            perform_action(account=account, action="cancel", reason="Undone in FamilyAI",
                           task=get_task(account=account, task_id=task_id, family_group=family_group))


class CreateTask(_Tasks):
    code = "create_task"
    label = "Create a task"
    done = "Task created"

    def prepare(self, *, account, family_group, title="", assignee="", due_date="", priority="normal",
                description="", category="") -> Prepared:
        from apps.departments.tasks.models import Task

        title = text(title, what="task's title", limit=200)
        description = text(description, what="description", limit=2000, required=False)
        priority = _priority(priority)
        if priority not in Task.Priority.values:
            raise ActionError("The priority must be critical, high, medium, low or optional.")
        due = date(due_date, what="due date")
        who, shown = _who(account, family_group, assignee)
        cat = None
        if category:
            cats = _categories(family_group)
            chosen = [c for c in cats if str(c.id) == category]
            cats = chosen or list(cats.filter(name__iexact=category.strip())) or list(cats.filter(name__icontains=category.strip()))
            cat = cats[0] if len(cats) == 1 else None  # not one of theirs: the card leaves it for the person to pick
        rows = [("Title", title), ("For", shown),
                ("Due", f"{due:%a %d %b %Y}" if due else "No due date"),
                ("Priority", Task.Priority(priority).label), ("Category", cat.name if cat else "None")]
        if description:
            rows.append(("Description", description))
        return Prepared(title="Create this task?", rows=rows, values={
            "title": title, "description": description, "priority": priority,
            "due_date": due.isoformat() if due else None, "assignee": _ids(who),
            "category_id": str(cat.id) if cat else None})

    def fields(self, *, account, family_group, inputs, values) -> list[Field]:
        return [Field("title", "Title", values["title"], required=True), *_shared_fields(account, family_group, values),
                Field("category", "Category", values["category_id"] or "", "choice",
                      tuple((str(c.id), c.name) for c in _categories(family_group).order_by("name"))),
                Field("description", "Description", values["description"], "long", extra=not values["description"])]

    def run(self, *, account, family_group, values) -> dict:
        import datetime

        from apps.departments.tasks.services import create_task

        task = create_task(account=account, family_group=family_group, title=values["title"],
                           description=values["description"], priority=values["priority"],
                           due_date=datetime.date.fromisoformat(values["due_date"]) if values["due_date"] else None,
                           assignees=_people(values), category_id=values["category_id"], **_owner(account))
        return {"type": "Task", "id": str(task.id), "label": task.title}


class CreateTasks(_Tasks):
    """Several tasks on one card (stage 4, all for the same person, due date and priority. One
    Confirm makes them all, or, if any can't be made, none."""

    code = "create_tasks"
    label = "Create several tasks"
    done = "Tasks created"
    MOST = 20

    def prepare(self, *, account, family_group, titles=None, assignee="", due_date="", priority="normal",
                **kw) -> Prepared:
        from apps.departments.tasks.models import Task

        if not isinstance(titles, list):
            raise ActionError("List the tasks.")
        names = []
        for t in titles:
            t = text(t, what="task's title", limit=200)
            if t.lower() not in {n.lower() for n in names}:
                names.append(t)
        if len(names) < 2:
            raise ActionError("For one task, use a single task card.")
        if len(names) > self.MOST:
            raise ActionError(f"At most {self.MOST} tasks on one card. Ask for the rest after.")
        priority = _priority(priority)
        if priority not in Task.Priority.values:
            raise ActionError("The priority must be critical, high, medium, low or optional.")
        due = date(due_date, what="due date")
        who, shown = _who(account, family_group, assignee)
        rows = [("Tasks", "; ".join(f"{i}. {n}" for i, n in enumerate(names, 1))),
                ("For", shown),
                ("Due", f"{due:%a %d %b %Y}" if due else "No due date"), ("Priority", Task.Priority(priority).label)]
        return Prepared(title=f"Create these {len(names)} tasks?", rows=rows, values={
            "titles": names, "priority": priority, "due_date": due.isoformat() if due else None,
            "assignee": _ids(who)})

    def fields(self, *, account, family_group, inputs, values) -> list[Field]:
        return [Field("titles", "Tasks", values["titles"], "lines", required=True), *_shared_fields(account, family_group, values)]

    def run(self, *, account, family_group, values) -> dict:
        import datetime

        from apps.departments.tasks.services import create_task

        due = datetime.date.fromisoformat(values["due_date"]) if values["due_date"] else None
        made = [create_task(account=account, family_group=family_group, title=title, description="",
                            priority=values["priority"], due_date=due, assignees=_people(values), **_owner(account))
                for title in values["titles"]]
        return {"label": f"{len(made)} tasks created", "area": "tasks", "made": [str(t.id) for t in made]}
