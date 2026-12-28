"""Tasks: the tasks department's own `visible_tasks`, filtered for the question."""

from __future__ import annotations

import datetime
from typing import Literal

from django.utils import timezone

from . import Row, nothing, respond

AREA = "Tasks"
CLOSED = {"completed", "verified", "cancelled", "archived"}  # "rejected" (completion rejected) is still open work


def _overdue(task, deps, today, now) -> bool:
    """Past its day, or today with a time that has gone by in the time zone of whoever it is for."""
    if not task.due_date:
        return False
    if task.due_date != today or not task.due_time:
        return task.due_date < today
    from apps.departments.tasks.work import due_moment

    return due_moment(task, task.assignee or deps.account) < now


def chosen_tasks(deps, which: str, assignee: str = ""):
    """(the open tasks this person may see that fit, why not): `which` as the tasks tool takes it, and only the ones
    for `assignee` (a name as said) when one is given. A name that fits two people gives no tasks and says to ask."""
    from apps.departments.tasks.services import doers, is_doer, visible_tasks

    from ..matching import best
    from .people import family_members

    today, now = timezone.localdate(), timezone.now()
    found = [t for t in visible_tasks(account=deps.account, family_group=deps.family_group) if t.status not in CLOSED]
    if assignee and assignee.strip().lower() not in ("me", "myself"):
        people = family_members(deps.account, deps.family_group)
        chosen, _close = best(assignee, [(p, names) for p, names, _m in people])
        if not chosen:
            return [], f"Nobody on the family list called {assignee} was found."
        if len(chosen) > 1:
            return [], (f"More than one person fits {assignee}: {', '.join(p.display_name for p in chosen[:6])}. "
                        "Ask which one.")
        found = [t for t in found if any(a.person_id == chosen[0].id for a in doers(t))]
    elif assignee:
        found = [t for t in found if is_doer(t, deps.account)]
    if which == "overdue":
        found = [t for t in found if _overdue(t, deps, today, now)]
    elif which == "due_soon":
        soon = today + datetime.timedelta(days=7)
        found = [t for t in found if t.due_date and today <= t.due_date <= soon and not _overdue(t, deps, today, now)]
    elif which == "assigned_to_me":
        found = [t for t in found if is_doer(t, deps.account)]
    found.sort(key=lambda t: (t.due_date or datetime.date.max, t.title))
    return found, ""


def tasks(ctx, which: Literal["overdue", "due_soon", "assigned_to_me", "open"] = "open", assignee: str = "",
          offset: int = 0) -> str:
    """Tasks this person can see, with their total. A task is work to do (it has a due date and someone it is for);
    an event is on the calendar; a reminder only nudges.

    Args:
        which: "overdue" (past their due date or time, not finished), "due_soon" (due in the next 7 days),
            "assigned_to_me" (open tasks assigned to this person), or "open" (all unfinished tasks).
        assignee: Only the tasks for this family member, as the name was said (nickname, first name, username).
        offset: Where the list continues, when an earlier answer said it was cut.
    """
    from apps.departments.tasks.services import doers

    deps = ctx.deps
    found, why = chosen_tasks(deps, which, assignee)
    if why:
        return nothing(ctx, tool="tasks", area=AREA, message=why)
    today = timezone.localdate()
    rows = []
    for t in found:
        text = f"{t.title} | status: {t.get_status_display()} | priority: {t.get_priority_display()}"
        if t.due_date:
            text += f" | due: {t.due_date:%d %b %Y}" + (f" {t.due_time:%H:%M}" if t.due_time else "")
            text += " (overdue)" if t.due_date < today else ""
        else:
            text += " | no due date"
        people = doers(t)
        if people:
            who = [("you" if a.id == deps.account.id else getattr(a.person, "display_name", "") or a.username) for a in people]
            text += f" | assigned to: {', '.join(who)}" + (" (any one of them can do it)" if len(who) > 1 else "")
        if t.description:
            text += f"\n{t.description[:300]}"
        rows.append(Row(type="Task", id=str(t.id), title=t.title, text=text))
    labels = {"overdue": "overdue", "due_soon": "due in the next 7 days", "assigned_to_me": "open and assigned to you",
              "open": "open"}
    return respond(ctx, tool="tasks", area=AREA, rows=rows, offset=offset,
                   empty=f"No tasks this person can see are {labels.get(which, 'open')}.")
