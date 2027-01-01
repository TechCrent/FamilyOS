"""D19 Phases 4–5: what-if planning, data-quality checks, monthly summaries and sharing reports.

- What-if plans are finance only, private to their owner, and change nothing. Every figure is an estimate.
- Data-quality checks are counts of gaps, listed for each area's managers only.
- The monthly summary goes out on the 1st, in the app, with the reports each person picked.
- Sharing a report shares its definition: each person who runs it gets their own figures.
"""

from __future__ import annotations

import datetime
from decimal import Decimal, InvalidOperation

from django.db.models import Q
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import ReportDefinition, ReportSubscription, Scenario
from .sources_departments import _asset_total, _in_out, _months_ahead, _months_back, _mon, _money, book_for

ZERO = Decimal("0")
SCENARIO_LIMIT = 20
ASSUMPTIONS = [
    "Starts from what the book holds today (settled money only).",
    "Each month's money in and out is the average of the last 3 full months, plus your changes.",
    "One-off amounts land in the month you chose.",
    "An estimate for planning: nothing is changed or recorded.",
]


# --- what-if planning ---------------------------------------------------------------------------------------------


def _amount(value, what) -> Decimal:
    try:
        d = Decimal(str(value if value not in (None, "") else 0)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        raise ValidationPlatformError(f"{what} must be a number.")
    if not d.is_finite() or abs(d) > Decimal("1000000000"):
        raise ValidationPlatformError(f"{what} is too large.")
    return d


def _clean(data: dict, months: int) -> dict:
    title = str(data.get("title") or "").strip()[:160]
    if not title:
        raise ValidationPlatformError("Give the plan a name.")
    one_offs = []
    for item in data.get("one_offs") or []:
        if not isinstance(item, dict):
            raise ValidationPlatformError("Each one-off needs a month and an amount.")
        try:
            month = int(item.get("month"))
        except (TypeError, ValueError):
            raise ValidationPlatformError("Each one-off needs a month.")
        if not 1 <= month <= months:
            raise ValidationPlatformError(f"One-offs must fall within the {months} months.")
        one_offs.append({"month": month, "amount": str(_amount(item.get("amount"), "A one-off amount")),
                         "label": str(item.get("label") or "").strip()[:80]})
    return {"title": title, "monthly_in_change": _amount(data.get("monthly_in_change"), "The change to money in"),
            "monthly_out_change": _amount(data.get("monthly_out_change"), "The change to money out"),
            "one_offs": one_offs[:24]}


def save_scenario(*, account, family_group, book_id, data: dict, scenario_id=None) -> dict:
    book_for(account, family_group, book_id)  # the book's own access; under-18s get none
    try:
        months = int(data.get("months") or 12)
    except (TypeError, ValueError):
        raise ValidationPlatformError("Months must be a number.")
    if not 1 <= months <= 36:
        raise ValidationPlatformError("Plan between 1 and 36 months ahead.")
    fields = {**_clean(data, months), "months": months}
    if scenario_id:
        row = _own_scenario(account, family_group, scenario_id)
        for k, v in fields.items():
            setattr(row, k, v)
        row.save()
    else:
        if Scenario.objects.filter(owner=account, family_group=family_group).count() >= SCENARIO_LIMIT:
            raise ValidationPlatformError(f"You can keep up to {SCENARIO_LIMIT} plans. Delete one first.")
        row = Scenario.objects.create(owner=account, family_group=family_group, book_id=book_id, **fields)
    return project(account=account, family_group=family_group, scenario_id=row.id)


def _own_scenario(account, family_group, scenario_id) -> Scenario:
    from .sources_departments import valid_uuid

    if not valid_uuid(scenario_id):
        raise PermissionDeniedError("Not found.")
    row = Scenario.objects.filter(id=scenario_id, owner=account, family_group=family_group).first()
    if row is None:
        raise PermissionDeniedError("Not found.")
    return row


def list_scenarios(*, account, family_group, book_id=None) -> list[dict]:
    from .sources_departments import valid_uuid

    qs = Scenario.objects.filter(owner=account, family_group=family_group)
    if book_id:
        if not valid_uuid(book_id):
            return []
        qs = qs.filter(book_id=book_id)
    return [{"id": str(s.id), "title": s.title, "book_id": str(s.book_id), "months": s.months, "updated_at": s.updated_at}
            for s in qs]


def delete_scenario(*, account, family_group, scenario_id) -> None:
    _own_scenario(account, family_group, scenario_id).delete()


def project(*, account, family_group, scenario_id) -> dict:
    """Month-by-month estimate of what the book would hold. Re-checks the book's access every time."""
    s = _own_scenario(account, family_group, scenario_id)
    entity = book_for(account, family_group, s.book_id)
    past = _months_back(4)[:-1]
    ins, outs = zip(*(_in_out(entity, a, b) for a, b in past))
    base_in, base_out = sum(ins, ZERO) / 3, sum(outs, ZERO) / 3
    balance = _asset_total(entity, timezone.localdate())
    extra: dict[int, Decimal] = {}
    for o in s.one_offs or []:
        extra[o["month"]] = extra.get(o["month"], ZERO) + Decimal(o["amount"])
    rows = []
    for i, (start, _) in enumerate(_months_ahead(s.months), start=1):
        balance += (base_in + s.monthly_in_change) - (base_out + s.monthly_out_change) + extra.get(i, ZERO)
        rows.append({"label": _mon(start), "value": _money(balance)})
    return {
        "id": str(s.id), "title": s.title, "book_id": str(s.book_id), "book": entity.name,
        "currency": entity.primary_currency, "months": s.months,
        "monthly_in_change": str(s.monthly_in_change), "monthly_out_change": str(s.monthly_out_change),
        "one_offs": s.one_offs, "rows": rows,
        "provenance": {"kind": "estimate", "assumptions": ASSUMPTIONS,
                       "baseline": {"monthly_in": _money(base_in), "monthly_out": _money(base_out)}},
    }


# --- data-quality checks -----------------------------------------------------------------------------------------


def _perm(account, family_group, code) -> bool:
    from apps.platform.authz.services import has_permission

    return has_permission(account=account, family_group=family_group, permission_code=code)


def data_quality(*, account, family_group) -> list[dict]:
    """Gaps in the records, counted for the areas this person manages. Never names or details."""
    out = []

    def add(area, check, count, where):
        out.append({"area": area, "check": check, "count": count, "where": where})

    # Finance: books this person manages or keeps.
    from apps.departments.finance.models import FinancialAccount, FinancialEntity, Transaction
    from apps.departments.finance.services import access_of

    managed = [e for e in FinancialEntity.objects.filter(family_group=family_group).exclude(status__in=["closed", "historical"])
               if (lambda a: a.manage or a.keeper)(access_of(account, e))]
    if managed:
        add("Money", "Expected money past its date, not marked as arrived",
            Transaction.objects.filter(entity__in=managed, status=Transaction.Status.EXPECTED,
                                       date__lt=timezone.localdate()).count(), "finance")
        funds = [e for e in managed if e.entity_type in ("family_fund", "purpose_fund")]
        add("Money", "Fund accounts with no keeper", FinancialAccount.objects.filter(
            entity__in=funds, is_archived=False, parent__isnull=True, keeper__isnull=True, held_by__isnull=True).exclude(status="closed").count(), "finance")
        # Decision 19.6: books not checked against a statement since the start of last month.
        from apps.departments.finance.models import Reconciliation

        today = timezone.localdate()
        since = (today.replace(day=1) - datetime.timedelta(days=1)).replace(day=1)
        # A book counts as reconciled when every open account in it balanced against a statement since then; a
        # reconciliation that found a discrepancy doesn't count.
        accounts = list(FinancialAccount.objects.filter(entity__in=managed, is_archived=False).values_list("id", "entity_id"))
        balanced = set(Reconciliation.objects.filter(account_id__in=[a for a, _ in accounts], statement_date__gte=since,
                                                     status=Reconciliation.Status.BALANCED)
                       .values_list("account_id", flat=True))
        add("Money", "Books not reconciled since last month",
            len({entity for acc, entity in accounts if acc not in balanced}), "finance")
    if _perm(account, family_group, "d05.property.administer"):
        from apps.departments.properties.models import Property

        from apps.departments.properties.services import visible_properties

        # Only properties this person may see: a private one is never counted for someone else.
        props = Property.objects.filter(id__in=[p.id for p, _ in visible_properties(account=account, family_group=family_group)],
                                        is_archived=False)
        add("Property", "Properties with no valuation", props.filter(valuations__isnull=True).count(), "properties")
        # Documents attach to a property through the older property link or the Documents area's own link.
        from apps.departments.documents.models import DocumentLink

        documented = set(DocumentLink.objects.filter(family_group=family_group, record_type="Property")
                         .values_list("record_id", flat=True))
        add("Property", "Properties with no documents",
            sum(1 for pid in props.filter(document_links__isnull=True).values_list("id", flat=True)
                if str(pid) not in documented), "properties")
    if _perm(account, family_group, "d02.members.manage"):
        from apps.departments.families.models import FamilyMembership

        add("People", "Family members with no date of birth",
            FamilyMembership.objects.filter(family_group=family_group, status=FamilyMembership.MembershipStatus.ACTIVE,
                                            is_archived=False, person__date_of_birth__isnull=True)
            .values("person_id").distinct().count(), "family")
    if _perm(account, family_group, "d09.tasks.manage_collective"):
        from apps.departments.tasks.services import visible_tasks

        open_tasks = [t for t in visible_tasks(account=account, family_group=family_group)
                      if t.status not in ("completed", "verified", "cancelled", "archived")]
        add("Tasks", "Open tasks with no due date", sum(1 for t in open_tasks if not t.due_date), "tasks")
    if _perm(account, family_group, "d11.documents.manage_collective"):
        from apps.departments.documents.services import visible_documents

        add("Documents", "Documents with no category",
            sum(1 for d in visible_documents(account=account, family_group=family_group) if not d.category_id), "documents")
    if _perm(account, family_group, "d17.households.administer"):
        from apps.departments.households.models import Household, HouseholdMember

        add("Households", "Households with nobody living there",
            Household.objects.filter(family_group=family_group).exclude(
                members__status__in=list(HouseholdMember.CURRENT)).distinct().count(), "households")
    return out


# --- monthly summary ---------------------------------------------------------------------------------------------


def subscribe(*, account, family_group, definition_id, on: bool) -> dict:
    from .reports import _own_definition

    definition = _own_definition(account, family_group, definition_id)
    if on:
        ReportSubscription.objects.get_or_create(account=account, definition=definition)
    else:
        ReportSubscription.objects.filter(account=account, definition=definition).delete()
    return {"monthly": on}


def subscribed_ids(account, family_group) -> set[str]:
    return {str(i) for i in ReportSubscription.objects.filter(account=account, definition__family_group=family_group)
            .values_list("definition_id", flat=True)}


def send_monthly_summaries(today=None) -> int:
    """Daily. From the 1st, each person's picked reports are run for them once that month, with one notice.
    A missed day catches up the next day. Each subscription is claimed before it's run, so overlapping runs never
    send twice, and one person's failure never stops the others."""
    import logging

    from django.db import transaction

    from apps.platform.notifications.services import create_notification

    from .reports import run_report

    log = logging.getLogger(__name__)
    month = (today or timezone.localdate()).replace(day=1)
    pending = ReportSubscription.objects.filter(Q(last_sent_month__isnull=True) | Q(last_sent_month__lt=month))
    people: dict = {}
    for sub in pending.select_related("account", "definition", "definition__family_group"):
        people.setdefault((sub.account_id, sub.definition.family_group_id), []).append(sub)
    sent = 0
    for subs in people.values():
        account, family_group = subs[0].account, subs[0].definition.family_group
        if not account.is_active:
            continue
        try:
            with transaction.atomic():
                titles = []
                for sub in subs:
                    claimed = ReportSubscription.objects.filter(pk=sub.pk).filter(
                        Q(last_sent_month__isnull=True) | Q(last_sent_month__lt=month)).update(last_sent_month=month)
                    if not claimed:
                        continue  # another run has it
                    try:
                        run_report(account=account, family_group=family_group, definition_id=sub.definition_id)
                        titles.append(sub.definition.title)
                    except (PermissionDeniedError, ValidationPlatformError):
                        continue
                if titles:
                    create_notification(recipient=account, department="D19", family_group=family_group,
                                        title=f"Your monthly summary: {len(titles)} report{'s' if len(titles) != 1 else ''}",
                                        body=", ".join(titles)[:500], locked_preview="Monthly summary",
                                        source_object_type="ReportDefinition", source_object_id=str(subs[0].definition_id))
                    sent += 1
        except Exception:  # noqa: BLE001 - one person's failure is rolled back and retried tomorrow
            log.exception("monthly summary failed for account %s", account.id)
    return sent


# --- sharing -----------------------------------------------------------------------------------------------------


def share(*, account, family_group, definition_id, username: str) -> dict:
    """Share the report, not your figures: they get a copy of its definition and see only what they may see."""
    from apps.platform.authz.services import has_active_membership
    from apps.platform.identity.models import UserAccount
    from apps.platform.notifications.services import create_notification
    from apps.surfaces.console import name_of

    from .reports import _own_definition

    definition = _own_definition(account, family_group, definition_id)
    person = UserAccount.objects.filter(username=(username or "").strip(), is_active=True).first()
    if person is None or not person.person_id or not has_active_membership(person=person.person, family_group=family_group):
        raise ValidationPlatformError("Choose a family member.")
    if person.id == account.id:
        raise ValidationPlatformError("It's already yours.")
    existing = ReportDefinition.objects.filter(owner=person, family_group=family_group, title=definition.title[:255],
                                               source_codes=list(definition.source_codes or [])).first()
    if existing is not None:  # already shared: no second copy, no second notice
        return {"shared_with": person.username, "copy_id": str(existing.id)}
    copy = ReportDefinition.objects.create(
        family_group=family_group, owner=person, title=definition.title[:255],
        description=(f"Shared by {name_of(account) or account.username}. " + (definition.description or ""))[:2000],
        source_codes=list(definition.source_codes or []))
    create_notification(recipient=person, department="D19", family_group=family_group,
                        title=f"{name_of(account) or account.username} shared a report: {definition.title}"[:255],
                        body="It shows your own figures: only what you're allowed to see.",
                        locked_preview="A report was shared", source_object_type="ReportDefinition",
                        source_object_id=str(copy.id))
    record_audit(department="D19", action="analytics.report_shared", summary=f"Shared a report: {definition.title}",
                 actor=account, family_group=family_group, object_type="ReportDefinition", object_id=str(definition.id),
                 after={"to": str(person.id), "copy": str(copy.id)})
    return {"shared_with": person.username, "copy_id": str(copy.id)}


def _first_of(d: datetime.date) -> datetime.date:
    return d.replace(day=1)
