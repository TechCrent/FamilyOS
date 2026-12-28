"""Counting and grouping done by the server, so the AI never has to read every row to say how many, or who hasn't.

Every count starts from the same permission-aware list the matching list tool reads (and the never-read check), so a
total counts only what this person may see and a hidden record can't show up through a number."""

from __future__ import annotations

import datetime
from collections import Counter
from decimal import Decimal
from typing import Literal

from django.utils import timezone

from . import Row, allowed, nothing, respond

AREAS = {"tasks": "Tasks", "events": "Calendar", "approvals": "Approvals", "dues": "Money",
         "contributions_behind": "Money", "people": "Family", "properties": "Properties"}
GROUPS = {"tasks": ("status", "assignee", "priority", "month", "branch"), "events": ("month", "calendar"),
          "approvals": ("department", "status"), "dues": ("fund", "status"), "contributions_behind": (),
          "people": ("branch", "status"), "properties": ("type", "status", "town")}
NONE = {"assignee": "Nobody yet", "month": "No due date", "branch": "No branch", "calendar": "Private",
        "fund": "Other", "town": "No town"}


def _name(account) -> str:
    person = getattr(account, "person", None)
    return (getattr(person, "display_name", "") or account.username) if account else ""


def _visible(items: list[tuple[Row, dict]]) -> list[dict]:
    """The grouping facts of the rows that pass the never-read check."""
    kept = {(r.type, r.id) for r in allowed([r for r, _ in items])}
    return [g for r, g in items if not r.id or (r.type, r.id) in kept]


def _tasks(deps, which: str, assignee: str):
    from .people import branch_of
    from .tasks import chosen_tasks

    found, note = chosen_tasks(deps, which, assignee)
    if note:
        return None, note
    items = []
    for t in found:
        who = t.assignee
        items.append((Row("Task", str(t.id), t.title, ""), {
            "status": t.get_status_display(), "priority": t.get_priority_display(),
            "assignee": _name(who) if who else "", "branch": branch_of(deps.family_group, who),
            "month": f"{t.due_date:%b %Y}" if t.due_date else "", "_sort": t.due_date.strftime("%Y%m") if t.due_date else "~"}))
    return items, ""


def _events(deps, days: int):
    from apps.departments.calendars.services import list_events

    start = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    found = list_events(account=deps.account, family_group=deps.family_group, start=start,
                        end=start + datetime.timedelta(days=days))
    items = []
    for event, visibility, _edit in found:
        busy = visibility == "busy"
        calendar = getattr(event, "calendar", None)
        items.append((Row("Busy" if busy else "Event", "" if busy else str(event.id), event.title, ""), {
            "month": f"{timezone.localtime(event.starts_at):%b %Y}", "calendar": "" if busy or calendar is None else calendar.name,
            "_sort": f"{timezone.localtime(event.starts_at):%Y%m}"}))
    return items, ""


def _approvals(deps, view: str):
    from apps.platform.approvals.depth import inbox

    found = inbox(account=deps.account, family_group=deps.family_group, view="sent" if view == "sent" else "waiting")
    return [(Row("ApprovalRequest", r["id"], r["title"], ""), {"department": r["department"], "status": r["status_label"]})
            for r in found], ""


def _dues(deps):
    from apps.departments.finance.services import my_finance
    from apps.platform.common.exceptions import PermissionDeniedError

    try:
        mine = my_finance(account=deps.account, family_group=deps.family_group)
    except PermissionDeniedError:
        return [], ""
    return [(Row("ContributionDue", "", d["fund"], ""), {
        "fund": d["fund"], "status": "overdue" if d["overdue"] else d["status"].replace("_", " "),
        "owed": (d["currency"], d["outstanding"])}) for d in mine.get("dues") or []], ""


def _people(deps):
    from .people import family_members

    return [(Row("Person", str(p.id), p.display_name, ""), {
        "branch": m.branch.name if m is not None and m.branch_id else "", "status": m.get_status_display() if m else ""})
        for p, _names, m in family_members(deps.account, deps.family_group)], ""


def _properties(deps):
    from apps.departments.properties.services import visible_properties

    return [(Row("Property", str(p.id), p.name, ""), {
        "type": p.get_property_type_display(), "status": p.get_status_display(), "town": p.city})
        for p, _acts in visible_properties(account=deps.account, family_group=deps.family_group)], ""


def _behind(deps) -> tuple[list[Row], bool]:
    """Who is behind on a fund's contributions, in the funds this person may look into (never for under-18s), and
    whether there is any such fund."""
    from apps.departments.finance import services as fin
    from apps.platform.common.exceptions import PermissionDeniedError

    rows, any_fund = [], False
    for entity in fin.visible_entities(account=deps.account, family_group=deps.family_group):
        try:
            _, access = fin.get_entity(deps.account, deps.family_group, entity.id, "view")
        except PermissionDeniedError:
            continue
        if access is not None and access.minor:
            continue
        any_fund = True
        for r in fin.arrears(entity):
            rows.append(Row("FinancialEntity", str(entity.id), f"Behind on {entity.name}",
                            f"{r['contributor']}: {r['overdue_count']} overdue in {entity.name}, {r['outstanding']} "
                            f"{entity.primary_currency} outstanding, oldest due {r['oldest']}"))
    return rows, any_fund


def _lines(items: list[dict], by: str) -> str:
    counted = Counter(g[by] or NONE.get(by, "Other") for g in items)
    if by == "month":
        order = {g[by] or NONE["month"]: g.get("_sort", "") for g in items}
        keys = sorted(counted, key=lambda k: order[k])
    else:
        keys = sorted(counted, key=lambda k: (-counted[k], k))
    return "; ".join(f"{k}: {counted[k]}" for k in keys)


def count_records(ctx, what: Literal["tasks", "events", "approvals", "dues", "contributions_behind", "people",
                                     "properties"],
                  by: str = "", which: str = "open", days: int = 30, assignee: str = "") -> str:
    """How many there are, and how they split up, counted by the server from exactly what this person may see. Use
    this for "how many", "who has the most", "who hasn't", "by month", never by counting rows yourself.

    Args:
        what: tasks, events (calendar), approvals, dues (this person's own contribution dues), contributions_behind
            (who is behind on the funds' contributions), people (the family list) or properties.
        by: Split by: tasks status, assignee, priority, month (due) or branch (of whoever it is for); events month or
            calendar; approvals department or status; dues fund or status; people branch or status; properties
            type, status or town. Leave empty for the total only.
        which: For tasks "open", "overdue", "due_soon" or "assigned_to_me"; for approvals "waiting" or "sent".
        days: For events, how many days ahead from today, 1 to 366.
        assignee: For tasks, only the ones for this person (a name as said).
    """
    deps = ctx.deps
    area = AREAS.get(what)
    if area is None:
        return nothing(ctx, tool="count_records", area="Reports", message="Choose what to count.")
    by = (by or "").strip().lower()
    if by and by not in GROUPS[what]:
        return nothing(ctx, tool="count_records", area=area,
                       message=f"Counting {what} can be split by: {', '.join(GROUPS[what]) or 'nothing'}.")
    if what == "contributions_behind":
        rows, any_fund = _behind(deps)
        if not any_fund:
            return nothing(ctx, tool="count_records", area=area, message="This person can't look into any fund, so who is "
                           "behind isn't known here. Say you can't see that; never say that nobody is behind.")
        return respond(ctx, tool="count_records", area=area, rows=rows,
                       empty="Nobody is behind on the contributions this person may look into.")
    days = max(1, min(int(days or 30), 366))
    picked = {"tasks": lambda: _tasks(deps, which, assignee), "events": lambda: _events(deps, days),
              "approvals": lambda: _approvals(deps, which), "dues": lambda: _dues(deps),
              "people": lambda: _people(deps), "properties": lambda: _properties(deps)}[what]()
    items, note = picked
    if items is None:
        return nothing(ctx, tool="count_records", area=area, message=note)
    kept = _visible(items)
    label = {"tasks": f"{which.replace('_', ' ')} tasks", "events": f"events in the next {days} days",
             "approvals": f"approvals ({'asked by this person' if which == 'sent' else 'waiting'})",
             "dues": "contribution dues still owed", "people": "family members",
             "properties": "properties"}[what]
    text = f"{len(kept)} {label}."
    if by and kept:
        text += f" By {by}: {_lines(kept, by)}."
    if what == "dues" and kept:
        owed = Counter()
        for g in kept:
            owed[g["owed"][0]] += Decimal(g["owed"][1])
        text += " Outstanding: " + "; ".join(f"{c} {v}" for c, v in owed.items()) + "."
    return respond(ctx, tool="count_records", area=area, note="These are counts from the server: say them as they are.",
                   rows=[Row(type="Figure", id="", title=f"Count of {label}", text=text)])
