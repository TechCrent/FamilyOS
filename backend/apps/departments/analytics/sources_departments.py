"""D19 Phases 3–4: department reports and simple forecasts.

Every figure comes from the owning department's own access rules, worked out for the viewer:
- a finance book's reports follow that book's access, and under-18s (who never see amounts) get none;
- family-wide money totals go only to the family-wide approvers and the family manager (the console);
- welfare, education and personal-finance groups smaller than 3 are hidden.
Forecasts are marked "estimate" and list their assumptions.
"""

from __future__ import annotations

import datetime
import re
from collections import Counter
from decimal import Decimal, InvalidOperation

from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .sources import source

ZERO = Decimal("0")


def _months_back(n: int, today=None) -> list[tuple[datetime.date, datetime.date]]:
    """The last n calendar months, oldest first, as (first day, last day); the current month ends today."""
    today = today or timezone.localdate()
    out, first = [], today.replace(day=1)
    for _ in range(n):
        last = today if first.month == today.month and first.year == today.year else \
            (first.replace(day=28) + datetime.timedelta(days=4)).replace(day=1) - datetime.timedelta(days=1)
        out.append((first, last))
        first = (first - datetime.timedelta(days=1)).replace(day=1)
    return list(reversed(out))


def _months_ahead(n: int, today=None) -> list[tuple[datetime.date, datetime.date]]:
    today = today or timezone.localdate()
    out, first = [], (today.replace(day=28) + datetime.timedelta(days=4)).replace(day=1)
    for _ in range(n):
        nxt = (first.replace(day=28) + datetime.timedelta(days=4)).replace(day=1)
        out.append((first, nxt - datetime.timedelta(days=1)))
        first = nxt
    return out


def _mon(d: datetime.date) -> str:
    return d.strftime("%b %Y")


def _money(v) -> float:
    return float(Decimal(v).quantize(Decimal("0.01")))


# --- finance: one book -----------------------------------------------------------------------------------------


def book_for(account, family_group, book_id):
    """The book, if this person may see its figures. Under-18s see that records exist, never amounts."""
    from apps.departments.finance.models import FinancialEntity
    from apps.departments.finance.services import _console_fund, access_of
    from apps.surfaces.console import is_console_office

    if not book_id:
        raise ValidationPlatformError("Choose a book.")
    if not valid_uuid(book_id):
        raise PermissionDeniedError("Not found.")
    entity = FinancialEntity.objects.filter(id=book_id, family_group=family_group).first()
    if entity is None:
        raise PermissionDeniedError("Not found.")
    if is_console_office(account):
        if not _console_fund(account, entity):
            raise PermissionDeniedError("Not found.")
        return entity
    access = access_of(account, entity)
    if not access.summary:
        raise PermissionDeniedError("Not found.")
    if access.minor:
        raise PermissionDeniedError("Amounts in this book aren't shown to under-18s.")
    if access.via_emergency:
        # Emergency access is for the emergency, not for reports or planning on the book.
        raise PermissionDeniedError("Reports aren't available through emergency access.")
    return entity


def valid_uuid(value) -> bool:
    import uuid

    try:
        uuid.UUID(str(value))
        return True
    except ValueError:
        return False


def _in_out(entity, start, end) -> tuple[Decimal, Decimal]:
    from apps.departments.finance import ledger

    statement = ledger.income_statement(entity, start, end)
    return Decimal(statement["total_income"]), Decimal(statement["total_expenses"])


def _asset_total(entity, as_of) -> Decimal:
    from apps.departments.finance import ledger
    from apps.departments.finance.models import LedgerAccount

    values = ledger.balances(entity, as_of=as_of)
    kinds = dict(entity.ledger_accounts.values_list("id", "kind"))
    return sum((v for k, v in values.items() if kinds.get(k) == LedgerAccount.Kind.ASSET), ZERO)


@source(code="d07.book.in_out", summable=False, department="D07", title="Money in and out, by month", unit="amount", chart="grouped",
        scope="book",
        description="Settled money in and out of this book over the last 6 months.",
        method="Income and expense totals from the book's settled journal, per calendar month, in the book's currency. "
               "Follows the book's own access; not shown to under-18s.")
def book_in_out(account, family_group, book_id):
    entity = book_for(account, family_group, book_id)
    rows = []
    for start, end in _months_back(6):
        i, o = _in_out(entity, start, end)
        rows += [(f"{_mon(start)} · in", _money(i)), (f"{_mon(start)} · out", _money(o))]
    return rows, entity.transactions.count()


@source(code="d07.book.balance", summable=False, department="D07", title="Balance over time", unit="amount", chart="area",
        scope="book",
        description="What the book held at the end of each of the last 12 months.",
        method="Sum of the book's asset accounts at each month end, from settled journals only, in the book's currency.")
def book_balance(account, family_group, book_id):
    entity = book_for(account, family_group, book_id)
    return [(_mon(start), _money(_asset_total(entity, end))) for start, end in _months_back(12)], 12


@source(code="d07.book.contributions", tone="in", chart="meter", summable=False, department="D07", title="Contributions paid against due", unit="amount",
        scope="book",
        description="Contributions due in the last 12 months, what was paid, and what's outstanding.",
        method="Totals of contribution dues falling due in the last 12 months for this book's plans; waived dues are "
               "left out. Totals only, never per person.")
def book_contributions(account, family_group, book_id):
    from apps.departments.finance.models import ContributionDue

    entity = book_for(account, family_group, book_id)
    since = timezone.localdate() - datetime.timedelta(days=365)
    dues = ContributionDue.objects.filter(plan__entity=entity, plan__deleted_at__isnull=True, due_on__gte=since, due_on__lte=timezone.localdate()) \
        .exclude(status=ContributionDue.Status.WAIVED)
    due = sum((d.amount_due for d in dues), ZERO)
    paid = sum((d.amount_paid for d in dues), ZERO)
    return [("Due", _money(due)), ("Paid", _money(paid)), ("Outstanding", _money(max(due - paid, ZERO)))], dues.count()


@source(code="d07.book.loans", chart="ranked", department="D07", title="Loans outstanding", unit="amount", scope="book",
        description="What is still owed on each active loan in this book.",
        method="Principal outstanding on active loans the book has made or taken, by loan reference.")
def book_loans(account, family_group, book_id):
    from apps.departments.finance.models import Loan

    entity = book_for(account, family_group, book_id)
    loans = list(Loan.objects.filter(entity=entity, status=Loan.Status.ACTIVE))
    rows = [(f"{ln.reference} ({ln.get_direction_display().lower()})", _money(ln.principal_outstanding)) for ln in loans]
    return rows, len(loans)


@source(code="d07.book.forecast", chart="grouped", summable=False, department="D07", title="Next 3 months (estimate)", unit="amount", scope="book",
        kind="estimate",
        assumptions=("Spending carries on at the average of the last 3 months.",
                     "Income is that average plus money already recorded as expected in each month.",
                     "Nothing unusual happens; one-off costs aren't foreseen."),
        description="A simple estimate of money in and out over the next 3 months.",
        method="Average monthly settled income and spending over the last 3 full months, plus expected income "
               "recorded for each coming month. An estimate, not a record.")
def book_forecast(account, family_group, book_id):
    from apps.departments.finance.models import Transaction as T

    entity = book_for(account, family_group, book_id)
    past = _months_back(4)[:-1]  # three full months
    ins, outs = zip(*(_in_out(entity, s, e) for s, e in past))
    avg_in, avg_out = sum(ins, ZERO) / 3, sum(outs, ZERO) / 3
    rows = []
    for start, end in _months_ahead(3):
        expected = sum((t.amount for t in entity.transactions.filter(
            status=T.Status.EXPECTED, kind=T.Kind.INCOME, date__gte=start, date__lte=end)), ZERO)
        rows += [(f"{_mon(start)} · in (estimate)", _money(avg_in + expected)),
                 (f"{_mon(start)} · out (estimate)", _money(avg_out))]
    return rows, 3


# --- finance: family-wide ---------------------------------------------------------------------------------------


def family_wide_viewer(account, family_group) -> bool:
    """Family-wide money totals: the family-wide approvers and the family manager only."""
    from apps.departments.finance.services import family_approvers
    from apps.surfaces.console import manages_family

    return manages_family(account, family_group) or any(a.id == account.id for a in family_approvers(family_group))


@source(code="d07.family.in_out", chart="grouped", summable=False, department="D07", title="Family funds: money in and out", unit="amount",
        description="Money in and out of the family's own funds over the last 6 months.",
        method="Settled income and spending of family and purpose funds, per month, in each fund's currency. Shown "
               "only to the family-wide approvers and the family affairs manager; personal money is never included.")
def family_in_out(account, family_group):
    from apps.departments.finance.models import FinancialEntity
    from apps.departments.finance.services import FAMILY_APPROVER_TYPES

    if not family_wide_viewer(account, family_group):
        raise PermissionDeniedError("Family-wide totals are for the family's approvers and the family affairs manager.")
    funds = list(FinancialEntity.objects.filter(family_group=family_group, entity_type__in=FAMILY_APPROVER_TYPES)
                 .exclude(status__in=["closed", "historical"]))
    currencies = {f.primary_currency for f in funds}
    rows = []
    for start, end in _months_back(6):
        totals: dict[str, list] = {}
        for fund in funds:
            i, o = _in_out(fund, start, end)
            t = totals.setdefault(fund.primary_currency, [ZERO, ZERO])
            t[0] += i
            t[1] += o
        for cur, (i, o) in sorted(totals.items()):
            tag = f" ({cur})" if len(currencies) > 1 else ""
            rows += [(f"{_mon(start)} · in{tag}", _money(i)), (f"{_mon(start)} · out{tag}", _money(o))]
    return rows, len(funds)


# --- property, business, household, tasks, welfare, education --------------------------------------------------


def _visible(account, family_group, object_type, ids) -> set[str]:
    from apps.platform.authz.record_visibility import visible_record_ids

    return {str(i) for i in visible_record_ids(account=account, family_group=family_group, object_type=object_type,
                                               object_ids=[str(i) for i in ids])}


@source(code="d05.property.portfolio", department="D05", title="Property portfolio", unit="properties",
        chart="donut",
        description="The properties you can see, by type.",
        method="Count of properties visible to you (D05 rules), excluding archived ones, grouped by type.")
def property_portfolio(account, family_group):
    from apps.departments.properties.models import Property

    rows = list(Property.objects.filter(family_group=family_group, is_archived=False))
    seen = _visible(account, family_group, "Property", [p.id for p in rows])
    shown = [p for p in rows if str(p.id) in seen]
    counts = Counter(p.get_property_type_display() for p in shown)
    return sorted(counts.items()), len(shown)


@source(code="d05.property.maintenance_costs", tone="out", chart="ranked", department="D05", title="Maintenance costs this year", unit="amount",
        description="What maintenance has cost on each property you can see, this calendar year.",
        method="For each approved, in-progress or finished maintenance request raised this year on a property visible "
               "to you: the actual cost, or the approved cost until the actual cost is known. Estimates, rejected and "
               "cancelled requests are left out.")
def property_maintenance(account, family_group):
    from apps.departments.properties.models import MaintenanceRequest

    start = timezone.localdate().replace(month=1, day=1)
    reqs = list(MaintenanceRequest.objects.filter(property__family_group=family_group, created_at__date__gte=start,
                                                  status__in=["approved", "in_progress", "completed", "verified"])
                .select_related("property"))
    seen = _visible(account, family_group, "Property", {r.property_id for r in reqs})
    totals: Counter = Counter()
    n = 0
    for r in reqs:
        if str(r.property_id) not in seen:
            continue
        cost = r.actual_cost or r.approved_cost  # never an estimate
        if cost:
            totals[f"{r.property.name} ({r.currency})" if r.currency else r.property.name] += float(cost)
        n += 1
    return sorted(((k, round(v, 2)) for k, v in totals.items()), key=lambda kv: -kv[1]), n


@source(code="d06.business.in_out", chart="grouped", summable=False, department="D06", title="Business income and costs this month", unit="amount",
        description="This month's settled income and costs for each business whose books you can see.",
        method="For businesses visible to you (D06) with a finance book you have at least summary access to (D07), "
               "settled income and spending this month in the book's currency. Under-18s see none.")
def business_in_out(account, family_group):
    from apps.departments.businesses.models import Business
    from apps.departments.finance.models import FinancialEntity
    from apps.departments.finance.services import access_of

    rows, n = [], 0
    biz = list(Business.objects.filter(family_group=family_group).exclude(finance_entity_id__isnull=True))
    seen = _visible(account, family_group, "Business", [b.id for b in biz])
    start = timezone.localdate().replace(day=1)
    for b in biz:
        if str(b.id) not in seen:
            continue
        entity = FinancialEntity.objects.filter(id=b.finance_entity_id, family_group=family_group).first()
        if entity is None:
            continue
        access = access_of(account, entity)
        if not access.summary or access.minor:
            continue
        i, o = _in_out(entity, start, timezone.localdate())
        rows += [(f"{b.name} · income", _money(i)), (f"{b.name} · costs", _money(o))]
        n += 1
    return rows, n


def _my_households(account, family_group, levels=("member", "admin")):
    from apps.departments.households.models import Household
    from apps.departments.households.services import Ctx, view_of

    ctx = Ctx(account, family_group)
    return [h for h in Household.objects.filter(family_group=family_group) if view_of(ctx, h).level in levels]


@source(code="d17.household.spending", chart="grouped", summable=False, department="D17", title="Household spending this month", unit="amount",
        description="Planned against spent for the households you belong to, this month.",
        method="The household budget whose period covers today, against the actual cost of shopping marked "
               "purchased and last changed this month, per currency. Only households where you're a full member or an "
               "administrator.")
def household_spending(account, family_group):
    from apps.departments.households.models import HouseholdBudget, ShoppingItem

    today = timezone.localdate()
    rows, n = [], 0
    for h in _my_households(account, family_group):
        budget = HouseholdBudget.objects.filter(household=h, period_start__lte=today, period_end__gte=today).first()
        bought = ShoppingItem.objects.filter(household=h, status="purchased", updated_at__date__gte=today.replace(day=1))
        spent: dict[str, Decimal] = {}
        for i in bought:  # each currency on its own line, never added together
            spent[i.currency or ""] = spent.get(i.currency or "", ZERO) + (i.actual_cost or ZERO)
        if budget:
            rows.append((f"{h.name} · planned ({budget.currency})" if budget.currency else f"{h.name} · planned",
                         _money(budget.planned_amount)))
        for cur, total in sorted(spent.items()) or [("", ZERO)]:
            rows.append((f"{h.name} · spent ({cur})" if cur else f"{h.name} · spent", _money(total)))
        n += 1
    return rows, n


@source(code="d17.household.chores", department="D17", title="Chores in the last 30 days", unit="chores",
        chart="ranked",
        description="Routine and cleaning chores due in the last 30 days, in households you belong to: done, missed or open.",
        method="Routine and cleaning occurrences due in the last 30 days in households where you're a full member or "
               "an administrator, by status.")
def household_chores(account, family_group):
    from apps.departments.households.models import CleaningOccurrence, RoutineOccurrence

    since = timezone.localdate() - datetime.timedelta(days=30)
    # Staff and guests ("limited") see only their own responsibilities, so they get no household-wide counts.
    homes = _my_households(account, family_group)
    counts: Counter = Counter()
    for o in RoutineOccurrence.objects.filter(responsibility__household__in=homes, due_on__gte=since,
                                              due_on__lte=timezone.localdate()):
        counts[o.status] += 1
    for o in CleaningOccurrence.objects.filter(checklist__household__in=homes, due_on__gte=since,
                                               due_on__lte=timezone.localdate()):
        counts["open" if o.status == "pending" else o.status] += 1
    return sorted((s.capitalize(), c) for s, c in counts.items()), sum(counts.values())


@source(code="d09.tasks.done_vs_overdue", chart="tiles", summable=False, department="D09", title="Tasks done against overdue", unit="tasks",
        description="Tasks you can see that were finished in the last 30 days, against those overdue now.",
        method="Of the tasks visible to you (D09): those completed or verified in the last 30 days, and those past "
               "their due date that aren't finished, cancelled or archived.")
def tasks_done_vs_overdue(account, family_group):
    from apps.departments.tasks.services import visible_tasks

    tasks = visible_tasks(account=account, family_group=family_group)
    today = timezone.localdate()
    since = timezone.now() - datetime.timedelta(days=30)
    done = sum(1 for t in tasks if t.status in ("completed", "verified") and t.completed_at and t.completed_at >= since)
    from apps.departments.tasks.work import is_overdue

    overdue = sum(1 for t in tasks if is_overdue(t))
    return [("Done (last 30 days)", done), ("Overdue now", overdue)], len(tasks)


@source(code="d15.welfare.cases", chart="bars", department="D15", title="Welfare cases by stage", unit="cases", min_group_size=3,
        sensitive=True,
        description="Welfare cases you can see, by stage. Counts only.",
        method="Count of welfare cases visible to you (D15 rules), excluding archived, grouped by status. Groups "
               "smaller than 3 are hidden.")
def welfare_cases(account, family_group):
    from apps.departments.welfare.services import visible_cases

    cases = [case for case, _access in visible_cases(account=account, family_group=family_group)]  # (case, access) pairs
    counts = Counter(c.get_status_display() for c in cases)
    return sorted(counts.items()), len(cases)


_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


@source(code="d16.education.funding_needs", chart="ranked", department="D16", title="Education funding needed (estimate)",
        unit="amount", kind="estimate", sensitive=True,
        assumptions=("Only requests not yet arranged, declined or closed are counted.",
                     "A cost is counted only where it is written as a number; requests without one are left out.",
                     "Currencies are taken as written and not converted.",
                     "Quarters with fewer than 3 requests are left out, so nobody can be picked out."),
        description="An estimate of education costs still needing funding, by when they're needed.",
        method="Open education assistance requests visible to you, their written estimated cost read as a number, "
               "grouped by the quarter they're needed by. An estimate, not a record.")
def education_funding_needs(account, family_group):
    from apps.departments.education.stage2 import assistance_for

    totals: Counter = Counter()
    counts: Counter = Counter()
    n = 0
    for r in assistance_for(account, family_group):  # D16's own rule for who sees each request
        if (r["status"] or "").lower() in ("closed", "declined", "arranged"):
            continue
        m = _NUMBER.search(r["estimated_cost"] or "")
        if not m:
            continue
        try:
            amount = Decimal(m.group(0).replace(",", ""))
        except InvalidOperation:
            continue
        when = r["needed_by"]
        label = f"{when.year} Q{(when.month - 1) // 3 + 1}" if when else "No date"
        totals[label] += float(amount)
        counts[label] += 1
        n += 1
    # A quarter with fewer than 3 requests could point at one child's needs, so it isn't shown (19.3).
    return sorted((k, round(v, 2)) for k, v in totals.items() if counts[k] >= 3), n
