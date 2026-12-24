"""D19 data-source definitions: the controlled interfaces (§10).

Each source computes its dataset from the owning department's own
permission-aware function (visible_tasks, list_events, visible_documents...),
never by reading another department's tables directly. So a viewer's
aggregate counts only records that viewer may see (§2.2, rule 3).
Bump `version` whenever a calculation changes (rule 8).
"""

from __future__ import annotations

import datetime
from collections import Counter
from dataclasses import dataclass
from typing import Callable

from django.utils import timezone


@dataclass(frozen=True)
class Source:
    code: str
    department: str
    title: str
    description: str
    method: str
    unit: str
    compute: Callable  # (account, family_group) -> (list[(label, value)], records_considered)
    version: int = 1
    # The form both apps draw: kpi (one number), tiles (a few numbers side by side), donut
    # (one whole in up to 6 parts), ranked (bars, largest first), bars (bars in the source's own order), columns
    # (counts over time), area (an amount over time), grouped (months or things, each with 2-3 series named after
    # " · " in the label), meter (part of a whole: when summable, the first row of the sum; otherwise the second row
    # of the first).
    chart: str = "bars"
    min_group_size: int = 0
    sensitive: bool = False
    # Phase 3: "book" sources are about one finance book and run inside it (compute takes the book's id).
    scope: str = ""
    # Phase 4: "estimate" figures are forecasts, labelled as such, with their assumptions listed.
    kind: str = "actual"
    assumptions: tuple = ()
    # False where adding the rows up means nothing (balances over time, money in beside money out): no total is shown.
    summable: bool = True
    # Money charts: "in" draws green, "out" draws red. Two-series money charts take the colour
    # from each series' name (in, income, paid / out, costs, spent) in the apps.
    tone: str = ""


REGISTRY: dict[str, Source] = {}


def source(**kwargs):
    def decorator(fn):
        REGISTRY[kwargs["code"]] = Source(compute=fn, **kwargs)
        return fn

    return decorator


def _label(value: str) -> str:
    return (value or "none").replace("_", " ").capitalize()


@source(code="d09.tasks.by_status", chart="donut", department="D09", title="Tasks by status", unit="tasks",
        description="Tasks you can see, grouped by where they are in their lifecycle.",
        method="Count of tasks visible to you (D09 rules), excluding archived, grouped by status.")
def tasks_by_status(account, family_group):
    from apps.departments.tasks.services import visible_tasks

    tasks = visible_tasks(account=account, family_group=family_group)
    counts = Counter(_label(t.status) for t in tasks)
    return sorted(counts.items()), len(tasks)


@source(code="d09.tasks.overdue", department="D09", title="Overdue tasks", unit="tasks", chart="kpi",
        description="Open tasks you can see whose due date has passed.",
        method="Count of visible tasks with a due date before today that are not completed, verified, cancelled or archived.")
def tasks_overdue(account, family_group):
    from apps.departments.tasks.models import Task
    from apps.departments.tasks.services import visible_tasks

    closed = {Task.Status.COMPLETED, Task.Status.VERIFIED, Task.Status.CANCELLED, Task.Status.ARCHIVED}
    today = timezone.localdate()
    tasks = visible_tasks(account=account, family_group=family_group)
    from apps.departments.tasks.work import is_overdue

    overdue = [t for t in tasks if t.status not in closed and is_overdue(t)]
    return [("Overdue", len(overdue))], len(tasks)


@source(code="d08.events.next_8_weeks", department="D08", title="Events in the next 8 weeks", unit="events",
        chart="columns",
        description="How busy the coming weeks are, across every calendar you can see.",
        method="Count of events overlapping each week (Monday start) in the next 56 days, using D08 visibility; "
               "events you see only as 'busy' are counted but never named.")
def events_next_weeks(account, family_group):
    from apps.departments.calendars.services import list_events

    start = timezone.localdate()
    monday = start - datetime.timedelta(days=start.weekday())
    begin = datetime.datetime.combine(monday, datetime.time.min, tzinfo=datetime.timezone.utc)
    end = begin + datetime.timedelta(weeks=8)
    events = list_events(account=account, family_group=family_group, start=begin, end=end)
    weeks = Counter()
    for event, _, _ in events:
        day = max(event.starts_at, begin).date()
        weeks[day - datetime.timedelta(days=day.weekday())] += 1
    rows = [(f"Week of {(monday + datetime.timedelta(weeks=i)):%d %b}", weeks.get(monday + datetime.timedelta(weeks=i), 0))
            for i in range(8)]
    return rows, len(events)


@source(code="d11.documents.by_category", department="D11", title="Documents by category", unit="documents",
        chart="ranked",
        description="Documents you can see, by category.",
        method="Count of documents visible to you (D11 rules), excluding archived, grouped by category.")
def documents_by_category(account, family_group):
    from apps.departments.documents.services import visible_documents

    docs = visible_documents(account=account, family_group=family_group)
    counts = Counter(d.category.name if d.category_id else "Uncategorised" for d in docs)
    return sorted(counts.items()), len(docs)


@source(code="d14.offices.occupancy", department="D14", title="Governance offices filled", unit="seats",
        chart="meter",
        description="Seats in the governance offices you can see: filled or vacant.",
        method="For each active office visible to you, its seats minus current holders (D14: current means within term, not suspended).")
def offices_occupancy(account, family_group):
    from apps.departments.governance.models import Office
    from apps.departments.governance.services import Ctx, can_see_body, is_current

    ctx = Ctx(account, family_group)
    offices = [o for o in Office.objects.filter(family_group=family_group, status=Office.Status.ACTIVE).select_related("body")
               if can_see_body(ctx, o.body)]
    filled = vacant = 0
    for office in offices:
        current = sum(1 for a in office.appointments.all() if is_current(a))
        filled += min(current, office.seats)
        vacant += max(office.seats - current, 0)
    return [("Filled", filled), ("Vacant", vacant)], len(offices)


@source(code="d16.education.current_status", department="D16", title="Current education status", unit="people",
        chart="donut", min_group_size=3, sensitive=True,
        description="What family members who share it with you are doing now. Small groups are hidden.",
        method="People whose education profile you may see (their own sharing choices, D16), grouped by current status; "
               "any group of fewer than 3 people is suppressed so no individual can be singled out.")
def education_status(account, family_group):
    from apps.departments.education.models import EducationProfile
    from apps.departments.education.services import people_i_can_see

    people = [p for p, v in people_i_can_see(account=account, family_group=family_group)
              if v.full or "current_study" in v.sections]
    profiles = {pr.person_id: pr.current_status for pr in EducationProfile.objects.filter(person__in=people)}
    counts = Counter(_label(profiles.get(p.id, "not_stated")) for p in people)
    return sorted(counts.items()), len(people)


@source(code="d17.households.occupants", chart="donut", department="D17", title="Household occupants by type", unit="people",
        description="Current occupants of the households you belong to or manage.",
        method="Current members (active, temporarily absent, departing) of households where you have member-level "
               "access or above (D17), grouped by occupancy type.")
def household_occupants(account, family_group):
    from apps.departments.households.models import HouseholdMember
    from apps.departments.households.services import my_households

    counts, total = Counter(), 0
    for household, view in my_households(account=account, family_group=family_group):
        if view.level not in {"member", "admin"}:
            continue
        for m in household.members.filter(status__in=HouseholdMember.CURRENT):
            counts[_label(m.occupancy)] += 1
            total += 1
    return sorted(counts.items()), total


@source(code="d18.applications.by_status", chart="donut", department="D18", title="Applications by catalogue status", unit="applications",
        description="Applications in the family directory you can see, by catalogue status.",
        method="Count of application listings visible to you (D18 scopes), excluding archived, grouped by status.")
def applications_by_status(account, family_group):
    from apps.departments.directory.models import ApplicationListing
    from apps.departments.directory.services import visible

    apps_ = visible(account=account, family_group=family_group, model=ApplicationListing)
    counts = Counter(_label(a.status) for a in apps_)
    return sorted(counts.items()), len(apps_)


@source(code="d07.spending.this_month", tone="out", chart="ranked", department="D07", title="Spending this month by category", unit="amount",
        description="Settled spending this month across the financial entities you can see, by category.",
        method="Sum of settled expense postings dated this month in each entity you have at least summary access to "
               "(D07 rules), in each entity's own currency; pending and expected amounts are excluded.")
def spending_this_month(account, family_group):
    from apps.departments.finance import ledger
    from apps.departments.finance.models import LedgerAccount
    from apps.departments.finance.services import _console_fund, access_of, visible_entities
    from apps.surfaces.console import is_console_office

    today = timezone.localdate()
    entities = visible_entities(account=account, family_group=family_group)
    if is_console_office(account):
        # The console's analytics are family-wide figures only, never one person's private figures,
        # even where it holds an emergency or finance grant.
        entities = [e for e in entities if _console_fund(account, e)]
    entities = [e for e in entities if not access_of(account, e).guardian]  # a child's money isn't their guardian's spending
    totals: Counter = Counter()
    currencies = {e.primary_currency for e in entities}
    for entity in entities:
        values = ledger.balances(entity, as_of=today, start=today.replace(day=1))
        for la in entity.ledger_accounts.filter(kind=LedgerAccount.Kind.EXPENSE, id__in=list(values)):
            label = la.name if len(currencies) == 1 else f"{la.name} ({entity.primary_currency})"
            totals[label] += float(values[la.id])
    return sorted(((k, round(v, 2)) for k, v in totals.items() if v), key=lambda kv: -kv[1]), len(entities)

# Phases 3–4 (department reports and estimates) register themselves on import.
from . import sources_departments  # noqa: E402,F401
