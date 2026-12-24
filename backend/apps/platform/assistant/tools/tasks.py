"""Tasks: the tasks department's own `visible_tasks`, filtered for the question."""

from __future__ import annotations

import datetime
from typing import Literal

from django.utils import timezone

from . import Row, respond

AREA = "Tasks"
CLOSED = {"completed", "verified", "cancelled", "archived"}  # "rejected" (completion rejected) is still open work


def tasks(ctx, which: Literal["overdue", "due_soon", "assigned_to_me", "open"] = "open") -> str:
    """Tasks this person can see.

    Args:
        which: "overdue" (past their due date, not finished), "due_soon" (due in the next 7 days),
            "assigned_to_me" (open tasks assigned to this person), or "open" (all unfinished tasks).
    """
    from apps.departments.tasks.services import visible_tasks

    deps = ctx.deps
    today = timezone.localdate()
    soon = today + datetime.timedelta(days=7)
    found = [t for t in visible_tasks(account=deps.account, family_group=deps.family_group)
             if t.status not in CLOSED]
    if which == "overdue":
        found = [t for t in found if t.due_date and t.due_date < today]
    elif which == "due_soon":
        found = [t for t in found if t.due_date and today <= t.due_date <= soon]
    elif which == "assigned_to_me":
        found = [t for t in found if t.assignee_id == deps.account.id]
    found.sort(key=lambda t: (t.due_date or datetime.date.max, t.title))
    rows = []
    for t in found:
        text = f"{t.title} | status: {t.get_status_display()} | priority: {t.get_priority_display()}"
        text += f" | due: {t.due_date:%d %b %Y}" if t.due_date else " | no due date"
        if t.assignee_id:
            who = "you" if t.assignee_id == deps.account.id else (
                getattr(getattr(t.assignee, "person", None), "display_name", "") or t.assignee.username)
            text += f" | assigned to: {who}"
        if t.description:
            text += f"\n{t.description[:300]}"
        rows.append(Row(type="Task", id=str(t.id), title=t.title, text=text))
    labels = {"overdue": "overdue", "due_soon": "due in the next 7 days", "assigned_to_me": "open and assigned to you",
              "open": "open"}
    return respond(ctx, tool="tasks", area=AREA, rows=rows,
                   empty=f"No tasks this person can see are {labels.get(which, 'open')}.")
