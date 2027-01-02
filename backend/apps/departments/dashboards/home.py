"""Batch 14: what Home adds on top of each department's own lists.

Widgets: your saved D19 reports and KPIs, kept on a private Home dashboard. D01 works out no figures:
each widget shows what D19 already produced for you.

Suggestions: plain rules, never a model's guess. Each reads only records that are already yours (a task
assigned to you, your own events, cover on a property you hold, a licence you're responsible for, a
decision waiting for you, your own emergency contacts), says why it is shown, and can be dismissed.
A dismissal is keyed to the record and its state, so a changed due date or a new clash shows again.
"""

from __future__ import annotations

import datetime
import logging

from django.db import transaction
from django.db.models import Exists, Max, OuterRef, Q
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.platform.authz.services import has_active_membership
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import Dashboard, DashboardWidget, SuggestionDismissal, WidgetDefinition
from .widget_data import resolve_widget_data

log = logging.getLogger(__name__)

MAX_HOME_WIDGETS = 6
WIDGET_CODES = {"report": "d19.saved_report", "kpi": "d19.kpi_widget"}
CONFIG_KEY = {"report": "report_id", "kpi": "kpi_id"}
MAX_SUGGESTIONS = 8
KEY_PREFIXES = {"task", "approval", "clash", "insurance", "licence", "missing"}


def _require_member(account, family_group):
    if not account.person_id or not has_active_membership(person=account.person, family_group=family_group):
        raise PermissionDeniedError("Home is for family members.")


# --- widgets -------------------------------------------------------------------------------------


def _home(account, family_group, create=False) -> Dashboard | None:
    board = Dashboard.objects.filter(owner=account, family_context=family_group, is_archived=False, layout__home=True) \
        .order_by("created_at").first()
    if board is None and create:
        board = Dashboard.objects.create(owner=account, family_context=family_group, title="Home",
                                         layout={"columns": 12, "home": True})
    return board


def _kind(placement: DashboardWidget) -> str | None:
    return next((k for k, code in WIDGET_CODES.items() if code == placement.widget.code), None)


def home_widgets(*, account, family_group) -> list[dict]:
    """Your Home widgets with their figures. One whose report or KPI is gone is removed, not shown."""
    _require_member(account, family_group)
    board = _home(account, family_group)
    if board is None:
        return []
    out = []
    for placement in board.widgets.select_related("widget").order_by("position_y", "position_x", "created_at"):
        kind = _kind(placement)
        if kind is None:
            continue
        try:
            data = resolve_widget_data(account=account, family_group=family_group,
                                       data_source=placement.widget.data_source, config=placement.config)
        except Exception:  # one broken widget mustn't take Home down
            log.exception("Home widget %s failed", placement.id)
            data = {"label": placement.title_override or ("KPI" if kind == "kpi" else "Report"), "value": None, "status": "failed"}
        if data.get("status") == "not_allowed":
            placement.delete()  # deleted, or no longer yours
            continue
        out.append({"id": str(placement.id), "kind": kind, "item_id": (placement.config or {}).get(CONFIG_KEY[kind]), "data": data})
    return out


def add_home_widget(*, account, family_group, kind: str, item_id) -> dict:
    from apps.departments.analytics.reports import _own_definition, _own_kpi

    _require_member(account, family_group)
    if kind not in WIDGET_CODES:
        raise ValidationPlatformError("Choose a report or a KPI.")
    try:
        item = (_own_definition if kind == "report" else _own_kpi)(account, family_group, item_id)
    except NotFound:
        raise NotFound("Not found.") from None
    home_widgets(account=account, family_group=family_group)  # clears widgets whose report or KPI is gone
    key = CONFIG_KEY[kind]
    with transaction.atomic():
        board = _home(account, family_group, create=True)
        board = Dashboard.objects.select_for_update().get(pk=board.pk)  # two quick taps can't add it twice
        placements = list(board.widgets.select_related("widget"))
        for placement in placements:
            if placement.widget.code == WIDGET_CODES[kind] and str((placement.config or {}).get(key)) == str(item.id):
                return {"id": str(placement.id), "kind": kind, "item_id": str(item.id)}  # already there
        if len(placements) >= MAX_HOME_WIDGETS:
            raise ValidationPlatformError(f"Home holds up to {MAX_HOME_WIDGETS} reports. Take one off first.")
        widget = WidgetDefinition.objects.get(code=WIDGET_CODES[kind], is_enabled=True, is_archived=False)
        last = board.widgets.aggregate(m=Max("position_y"))["m"]
        placement = DashboardWidget.objects.create(dashboard=board, widget=widget, position_y=0 if last is None else last + 1,
                                                   width=widget.default_width, height=widget.default_height,
                                                   config={key: str(item.id)})
    return {"id": str(placement.id), "kind": kind, "item_id": str(item.id)}


def remove_home_widget(*, account, family_group, placement_id=None, kind=None, item_id=None) -> None:
    """Take a widget off Home, by its own id or by the report or KPI it shows."""
    _require_member(account, family_group)
    board = _home(account, family_group)
    if board is None:
        return
    for placement in board.widgets.select_related("widget"):
        by_id = placement_id is not None and str(placement.id) == str(placement_id)
        by_item = kind in WIDGET_CODES and placement.widget.code == WIDGET_CODES[kind] \
            and str((placement.config or {}).get(CONFIG_KEY[kind])) == str(item_id)
        if by_id or by_item:
            placement.delete()


# --- suggestions ---------------------------------------------------------------------------------


def _day(d: datetime.date, today: datetime.date) -> str:
    gap = (d - today).days
    if gap == 0:
        return "today"
    if gap == 1:
        return "tomorrow"
    if gap == -1:
        return "yesterday"
    if gap < 0:
        return f"{-gap} days ago"
    return f"on {d:%a %d %b}"


# What each open task says about itself on Home. "Accepted" and what follows share one colour; the words say which.
TASK_WORDS = {"assigned": "Waiting for you to accept", "accepted": "Accepted", "in_progress": "In progress",
              "on_hold": "On hold", "blocked": "Blocked", "under_review": "Waiting for review"}
DAYS_AHEAD = 2


def _task_tone(task, late: bool) -> str:
    """Red when overdue whatever the status, gray until it's accepted, yellow until it's finished."""
    if late:
        return "danger"
    return "warning" if task.status in TASK_WORDS and task.status != "assigned" else "neutral"


def _tasks(account, family_group, today):
    from apps.departments.tasks.models import Task
    from apps.departments.tasks.services import done_by
    from apps.departments.tasks.homes import not_theirs
    from apps.departments.tasks.views import OPEN_STATUSES

    gone = not_theirs(account, family_group)  # a household they moved out of: its tasks aren't theirs to see
    mine = Task.objects.filter(done_by(account), family_group=family_group, status__in=OPEN_STATUSES - {"draft", "rejected"},
                               due_date__isnull=False).exclude(gone)
    # Late ones (most recently late first) and ones due in the next two days, so old tasks can't crowd out new deadlines.
    from apps.departments.tasks.work import DONE, is_overdue

    now = timezone.localtime()
    horizon = today + datetime.timedelta(days=DAYS_AHEAD)
    past_time = Q(due_date=today, due_time__isnull=False, due_time__lte=now.time())
    late = list(mine.filter(Q(due_date__lt=today) | past_time).order_by("-due_date")[:3])
    soon = list(mine.filter(due_date__gte=today, due_date__lte=horizon).exclude(past_time)
                .order_by("due_date")[:3])
    for t in late + soon:
        late = is_overdue(t, now)
        yield {
            "key": f"task:{t.id}:{t.due_date.isoformat()}", "kind": "deadline", "tone": _task_tone(t, late),
            "rank": 0 if late else 2, "title": t.title,
            "why": f"{TASK_WORDS.get(t.status, 'For you')}, {'was due' if late else 'due'} {_day(t.due_date, today)}.",
            "open": {"kind": "task", "id": str(t.id)},
        }
    # Finished ones stay until the end of that day, so finishing something is seen.
    midnight = timezone.make_aware(datetime.datetime.combine(today, datetime.time.min))
    finished = (Task.objects.filter(done_by(account), family_group=family_group, status__in=DONE, due_date__lte=horizon).exclude(gone)
                .filter(Q(completed_at__gte=midnight) | Q(verified_at__gte=midnight)).order_by("-completed_at")[:3])
    for t in finished:
        yield {
            "key": f"task:{t.id}:{t.due_date.isoformat()}", "kind": "done", "tone": "success", "rank": 6, "title": t.title,
            "why": "Finished today.", "open": {"kind": "task", "id": str(t.id)},
        }


def _approvals(account, family_group, now):
    from apps.platform.approvals.services import open_queue_for

    soon = open_queue_for(account=account, family_group=family_group).filter(
        deadline_at__isnull=False, deadline_at__gt=now, deadline_at__lte=now + datetime.timedelta(hours=48)).order_by("deadline_at")[:5]
    soon = list(soon)
    from apps.platform.approvals.models import ApprovalAssignment
    from apps.platform.approvals.depth import delegators_for
    from apps.platform.authz.audience import display_name

    direct = set(ApprovalAssignment.objects.filter(request__in=soon, assignee=account, is_active=True).values_list("request_id", flat=True))
    away = [p.id for p in delegators_for(account, family_group)]
    stand_in = {}
    for row in ApprovalAssignment.objects.filter(request__in=[a for a in soon if a.id not in direct], assignee_id__in=away,
                                                 is_active=True).select_related("assignee"):
        stand_in.setdefault(row.request_id, display_name(row.assignee))
    for a in soon:
        when = timezone.localtime(a.deadline_at)
        whose = "your decision" if a.id in direct else f"your decision, standing in for {stand_in.get(a.id, 'someone')}"
        yield {
            "key": f"approval:{a.id}:{a.deadline_at.isoformat()}", "kind": "approval", "tone": "warning", "rank": 1,
            "title": a.title,
            "why": f"Waiting for {whose}. It expires {_day(when.date(), timezone.localdate())} at {when:%H:%M} if nobody decides.",
            "open": {"kind": "approval", "id": str(a.id)},
        }


def _clashes(account, family_group, now):
    from apps.departments.calendars.planning import _my_commitments

    rows = [(e, o) for e, o in _my_commitments(account, family_group, now, now + datetime.timedelta(days=14)) if not e.all_day]
    rows.sort(key=lambda r: r[1]["start"])
    found = 0
    for i, (e1, o1) in enumerate(rows):
        for e2, o2 in rows[i + 1:]:
            if o2["start"] >= o1["end"]:
                break
            if e1.id == e2.id:
                continue
            start = timezone.localtime(max(o1["start"], o2["start"]))
            yield {
                "key": f"clash:{e1.id}:{o1['start'].isoformat()}:{e2.id}:{o2['start'].isoformat()}", "kind": "clash",
                "tone": "warning", "rank": 3, "title": f"{o1['title']} and {o2['title']} overlap",
                "why": f"Both are in your calendar {_day(start.date(), timezone.localdate())} around {start:%H:%M}.",
                "open": {"kind": "event", "id": str(e1.id), "at": o1["start"].isoformat()},
            }
            found += 1
            if found >= 3:
                return


def _insurance(account, family_group, today):
    from apps.departments.properties.models import InsurancePolicy
    from apps.departments.properties.services import _owners

    newer = InsurancePolicy.objects.filter(property=OuterRef("property"), ends_on__gt=OuterRef("ends_on"))
    policies = InsurancePolicy.objects.filter(
        property__family_group=family_group, property__is_archived=False,
        ends_on__gte=today - datetime.timedelta(days=30), ends_on__lte=today + datetime.timedelta(days=30),
    ).exclude(Exists(newer)).select_related("property", "property__owner_person", "property__owner_person__account") \
        .order_by("ends_on", "id")
    holders: dict = {}  # each property's owners worked out once
    seen = set()
    for p in policies:
        if p.property_id in seen:
            continue  # two policies ending the same day: one reminder
        if p.property_id not in holders:
            holders[p.property_id] = {a.id for a in _owners(p.property) if a is not None}
        if account.id not in holders[p.property_id]:
            continue
        seen.add(p.property_id)
        ended = p.ends_on < today
        yield {
            "key": f"insurance:{p.id}:{p.ends_on.isoformat()}", "kind": "expiring", "tone": "danger" if ended else "warning",
            "rank": 4, "title": f"Insurance on {p.property.name}",
            "why": f"{'Ended' if ended else 'Ends'} {_day(p.ends_on, today)}. No newer cover is recorded.",
            "open": {"kind": "property", "id": str(p.property_id)},
        }


def _licences(account, family_group, today):
    from apps.departments.businesses.models import Licence
    from apps.departments.businesses.services import active_members_of

    # Only businesses you're a current member of: being named responsible once isn't enough after you leave.
    roles = dict(active_members_of(account).filter(business__family_group=family_group).values_list("business_id", "role"))
    if not roles:
        return
    rows = Licence.objects.filter(
        business_id__in=list(roles), business__is_archived=False, renewed_by__isnull=True,
        expires_on__isnull=False, expires_on__gte=today - datetime.timedelta(days=30),
        expires_on__lte=today + datetime.timedelta(days=30),
    ).select_related("business").order_by("expires_on")
    for lic in rows:
        mine = lic.responsible_id == account.id or (
            lic.responsible_id is None and roles.get(lic.business_id) in ("owner", "administrator"))
        if not mine:
            continue
        ended = lic.expires_on < today
        yield {
            "key": f"licence:{lic.id}:{lic.expires_on.isoformat()}", "kind": "expiring", "tone": "danger" if ended else "warning",
            "rank": 4, "title": f"{lic.name} ({lic.business.name})",
            "why": f"{'Expired' if ended else 'Expires'} {_day(lic.expires_on, today)}. "
                   + ("You're responsible for it." if lic.responsible_id else "You manage this business."),
            "open": {"kind": "business", "id": str(lic.business_id)},
        }


def _missing(account, family_group):
    from apps.departments.welfare.models import EmergencyContact

    if getattr(account, "is_console_holder", False) or not account.person_id:
        return
    if not EmergencyContact.objects.filter(person_id=account.person_id).exists():
        yield {
            "key": "missing:emergency-contact", "kind": "missing", "tone": "neutral", "rank": 5,
            "title": "Add an emergency contact",
            "why": "You haven't named anyone to reach in an emergency.",
            "open": {"kind": "area", "id": "welfare"},
        }


RULES = [
    ("deadlines", lambda a, fg, now, today: _tasks(a, fg, today)),
    ("approvals", lambda a, fg, now, today: _approvals(a, fg, now)),
    ("clashes", lambda a, fg, now, today: _clashes(a, fg, now)),
    ("insurance", lambda a, fg, now, today: _insurance(a, fg, today)),
    ("licences", lambda a, fg, now, today: _licences(a, fg, today)),
    ("missing", lambda a, fg, now, today: _missing(a, fg)),
]


def suggestions(*, account, family_group, now=None) -> list[dict]:
    _require_member(account, family_group)
    now = now or timezone.now()
    today = timezone.localdate(now)
    dismissed = set(SuggestionDismissal.objects.filter(account=account, family_group=family_group).values_list("key", flat=True))
    out = []
    for name, rule in RULES:
        try:
            out.extend(s for s in rule(account, family_group, now, today) if s["key"] not in dismissed)
        except Exception:  # one rule failing hides only its own suggestions
            log.exception("Home suggestion rule %s failed", name)
    out.sort(key=lambda s: s.pop("rank"))
    return out[:MAX_SUGGESTIONS]


def dismiss(*, account, family_group, key: str) -> None:
    _require_member(account, family_group)
    key = str(key or "").strip()
    if not key or len(key) > 200 or key.split(":", 1)[0] not in KEY_PREFIXES:
        raise ValidationPlatformError("Nothing to dismiss.")
    # Dismissals of records long gone are dropped, so the list stays small.
    SuggestionDismissal.objects.filter(account=account, family_group=family_group,
                                       created_at__lt=timezone.now() - datetime.timedelta(days=180)).delete()
    SuggestionDismissal.objects.get_or_create(account=account, family_group=family_group, key=key)
