"""Create a task (Change): runs tasks' own `create_task` as the person."""

from __future__ import annotations

from ..office import is_console
from . import Action, ActionError, Prepared, date, display, person, text


def _who(account, family_group, name):
    """(the account it's for, how the card says it). The console is never given a task: without a name it's left open."""
    who = person(account=account, family_group=family_group, name=name)
    if who.id != account.id:
        return who, display(who)
    return (None, "Nobody yet") if is_console(account) else (who, "You")


def _owner(account) -> dict:
    """The console makes the family's tasks, as its Tasks page does; anyone else makes their own."""
    return {"owner_type": "family"} if is_console(account) else {}


def _assignee(values):
    from apps.platform.identity.models import UserAccount

    return UserAccount.objects.get(id=values["assignee"]) if values["assignee"] else None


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
        from django.db.models import Q

        from apps.departments.tasks.models import Task, TaskCategory

        title = text(title, what="task's title", limit=200)
        description = text(description, what="description", limit=2000, required=False)
        priority = (priority or "normal").lower()
        if priority not in Task.Priority.values:
            raise ActionError("The priority must be critical, high, normal, low or optional.")
        due = date(due_date, what="due date")
        who, shown = _who(account, family_group, assignee)
        cat = None
        if category:
            cats = TaskCategory.objects.filter(Q(family_group__isnull=True) | Q(family_group=family_group),
                                               is_archived=False, name__icontains=category.strip())
            if cats.count() != 1:
                raise ActionError("That category wasn't found. Leave it out or name an existing one.")
            cat = cats.first()
        rows = [("Title", title), ("For", shown),
                ("Due", f"{due:%a %d %b %Y}" if due else "No due date"),
                ("Priority", Task.Priority(priority).label), ("Category", cat.name if cat else "None")]
        if description:
            rows.append(("Details", description))
        return Prepared(title="Create this task?", rows=rows, values={
            "title": title, "description": description, "priority": priority,
            "due_date": due.isoformat() if due else None, "assignee": str(who.id) if who else "",
            "category_id": str(cat.id) if cat else None})

    def run(self, *, account, family_group, values) -> dict:
        import datetime

        from apps.departments.tasks.services import create_task

        task = create_task(account=account, family_group=family_group, title=values["title"],
                           description=values["description"], priority=values["priority"],
                           due_date=datetime.date.fromisoformat(values["due_date"]) if values["due_date"] else None,
                           assignee=_assignee(values), category_id=values["category_id"], **_owner(account))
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
        priority = (priority or "normal").lower()
        if priority not in Task.Priority.values:
            raise ActionError("The priority must be critical, high, normal, low or optional.")
        due = date(due_date, what="due date")
        who, shown = _who(account, family_group, assignee)
        rows = [("Tasks", "; ".join(f"{i}. {n}" for i, n in enumerate(names, 1))),
                ("For", shown),
                ("Due", f"{due:%a %d %b %Y}" if due else "No due date"), ("Priority", Task.Priority(priority).label)]
        return Prepared(title=f"Create these {len(names)} tasks?", rows=rows, values={
            "titles": names, "priority": priority, "due_date": due.isoformat() if due else None,
            "assignee": str(who.id) if who else ""})

    def run(self, *, account, family_group, values) -> dict:
        import datetime

        from apps.departments.tasks.services import create_task

        due = datetime.date.fromisoformat(values["due_date"]) if values["due_date"] else None
        made = [create_task(account=account, family_group=family_group, title=title, description="",
                            priority=values["priority"], due_date=due, assignee=_assignee(values), **_owner(account))
                for title in values["titles"]]
        return {"label": f"{len(made)} tasks created", "area": "tasks", "made": [str(t.id) for t in made]}
