"""A household's cleaning lists, appliances, meters, vehicles and budgets."""

from __future__ import annotations

import datetime
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from apps.platform.common.home import home_currency
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import (
    Appliance, CleaningChecklist, CleaningOccurrence, HouseholdBudget, HouseholdMember, HouseholdTrip, HouseholdVehicle,
    UtilityAccount, UtilityReading,
)
from .handoff import finish as finish_work
from .services import _log, active_roles
from .operations import _date, _for, _in_household, _need, _next, _qty, _still_here, _task

# --- stage 3 -------------------------------------------------------------------------------------


def _no_secrets(value: str, what: str) -> str:
    """Reject password= and the same secret shapes the log redactor catches.
    The value is refused, not stored in redacted form."""
    from apps.departments.ops.logging import redact

    text = (value or "").strip()
    if text and ("password=" in text.lower() or redact(text) != text):
        raise ValidationPlatformError(f"Don't put passwords or keys in the {what}.")
    return text


def _labels(tasks) -> list[str]:
    if isinstance(tasks, str):
        parts = tasks.replace("\n", ",").split(",")
    elif isinstance(tasks, list):
        parts = tasks
    else:
        raise ValidationPlatformError("List the tasks on the checklist.")
    labels = []
    for part in parts:
        if isinstance(part, dict):
            part = part.get("label") or part.get("name") or ""
        label = _no_secrets(str(part), "checklist")
        if label:
            labels.append(label[:200])
    if not labels or len(labels) > 40:
        raise ValidationPlatformError("List the tasks on the checklist (up to 40).")
    return labels


def _when(value, what="when"):
    if value in (None, ""):
        raise ValidationPlatformError(f"Give the {what}.")
    if isinstance(value, datetime.datetime):
        dt = value
    elif isinstance(value, datetime.date):
        dt = datetime.datetime.combine(value, datetime.time.min)
    else:
        text = str(value).strip()
        try:
            if len(text) <= 10:
                dt = datetime.datetime.combine(datetime.date.fromisoformat(text), datetime.time.min)
            else:
                dt = datetime.datetime.fromisoformat(text)
        except ValueError as exc:
            raise ValidationPlatformError(f"Give the {what} as a date or time.") from exc
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt)
    return dt


def _money(value, what="amount") -> Decimal:
    return _qty(value, what, allow_zero=True)


def _notify_detail(accounts, household, title, body, *, source=None, metadata=None):
    from apps.platform.notifications.services import create_notification

    for a in {x.id: x for x in accounts if x is not None}.values():
        create_notification(
            recipient=a, department="D17", family_group=household.family_group, title=title[:255], body=body,
            locked_preview="Household update", source_object_type=type(source).__name__ if source else "Household",
            source_object_id=str(source.id) if source else str(household.id), metadata=metadata or {},
        )


def _coordinators(household) -> list:
    """Household coordinators: the coordinator role, and anyone holding organise_activities."""
    now = timezone.now()
    rows = household.roles.filter(revoked_at__isnull=True).filter(
        Q(starts_at__isnull=True) | Q(starts_at__lte=now), Q(expires_at__isnull=True) | Q(expires_at__gt=now),
    ).select_related("account__person")
    return [r.account for r in rows if (r.role == "coordinator" or "organise_activities" in (r.powers or [])) and _still_here(household, r.account)]


def _same_household(obj, household, what="Not found."):
    if getattr(obj, "household_id", None) != household.id:
        raise PermissionDeniedError(what)
    return obj


# --- cleaning checklists (§12) -------------------------------------------------------------------


def add_checklist(*, account, household, view, name, tasks) -> CleaningChecklist:
    _need(view, "organise_activities")
    name = _no_secrets(name or "", "checklist name")
    if not name:
        raise ValidationPlatformError("Name the checklist.")
    row = CleaningChecklist.objects.create(household=household, name=name[:255], tasks=_labels(tasks), created_by=account)
    _log(household, account, "checklist_added", f"Cleaning checklist {row.name}", {"id": str(row.id)})
    return row


def generate_cleaning_occurrence(*, account, household, view, checklist: CleaningChecklist, due_on, assignee, member_id=None) -> CleaningOccurrence:
    """One occurrence for a date, assigned to a member. D09 gets the task the
    same way a routine does. Misses are marked later and kept."""
    _need(view, "organise_activities")
    _same_household(checklist, household)
    assignee, member = _for(account, household, assignee, member_id)
    if assignee is None or (member is None and not _in_household(household, assignee)):
        raise ValidationPlatformError("Assign it to someone in this household.")
    due = _date(due_on, "date")
    if CleaningOccurrence.objects.filter(checklist=checklist, due_on=due).exists():
        raise ValidationPlatformError("That date already has an occurrence.")
    occ = CleaningOccurrence.objects.create(checklist=checklist, due_on=due, assignee=assignee, for_member=member, status=CleaningOccurrence.Status.PENDING)
    occ.task_id = _task(account, household, assignee, f"{checklist.name} ({household.name})",
                        "\n".join(f"- {label}" for label in (checklist.tasks or [])), due=due, source=checklist, for_member=member)
    occ.save(update_fields=["task_id", "updated_at"])
    return occ


def complete_cleaning(*, account, household, view, occurrence: CleaningOccurrence) -> CleaningOccurrence:
    if occurrence.checklist.household_id != household.id:
        raise PermissionDeniedError("Not found.")
    if occurrence.status == CleaningOccurrence.Status.MISSED:
        raise ValidationPlatformError("A missed checklist stays on record.")
    if not (occurrence.assignee_id == account.id or view.can("organise_activities")):
        raise PermissionDeniedError("The person assigned, or a coordinator, marks it done.")
    if occurrence.status != CleaningOccurrence.Status.PENDING:
        raise ValidationPlatformError("It is already finished.")
    occurrence.status = CleaningOccurrence.Status.DONE
    occurrence.save(update_fields=["status", "updated_at"])
    finish_work(occurrence.task_id, account, "Cleaning done.")
    return occurrence


def checklists_daily(today=None) -> dict:
    """Pending occurrences whose date has passed are marked missed and kept."""
    from apps.departments.tasks.models import Task

    today = today or timezone.localdate()
    missed = done = 0
    pending = CleaningOccurrence.objects.filter(status=CleaningOccurrence.Status.PENDING).exclude(
        checklist__household__status="archived").select_related("checklist")
    for occ in pending:
        task = Task.objects.filter(id=occ.task_id).first() if occ.task_id else None
        if task is not None and task.status in ("completed", "verified"):
            occ.status = CleaningOccurrence.Status.DONE
            occ.save(update_fields=["status", "updated_at"])
            done += 1
        elif occ.due_on < today:
            occ.status = CleaningOccurrence.Status.MISSED
            occ.save(update_fields=["status", "updated_at"])
            missed += 1
    return {"checklist_missed": missed, "checklist_done": done}


def visible_cleaning(household, view, account):
    lists = household.cleaning_checklists.all()
    occ = CleaningOccurrence.objects.filter(checklist__household=household).select_related("checklist", "assignee")
    if view.level == "limited":
        occ = occ.filter(assignee=account)
        lists = lists.filter(id__in=occ.values("checklist_id"))
    return lists, occ


# --- appliances (§14) ----------------------------------------------------------------------------


def add_appliance(*, account, household, view, name, location="", purchased_on=None, warranty_until=None, notes="") -> Appliance:
    _need(view, "manage_information")
    name = _no_secrets(name or "", "appliance name")
    if not name:
        raise ValidationPlatformError("Name the appliance.")
    bought, until = _date(purchased_on, "purchase date", required=False), _date(warranty_until, "warranty date", required=False)
    if bought and until and until < bought:
        raise ValidationPlatformError("The warranty can't end before it was bought.")
    notes = _no_secrets(notes or "", "notes")
    row = Appliance.objects.create(household=household, name=name[:255], location=_no_secrets(location or "", "location")[:255],
                                   purchased_on=bought, warranty_until=until, notes=notes, created_by=account)
    _log(household, account, "appliance_added", f"Appliance {row.name}", {"id": str(row.id)})
    return row


def warranty_reminders(today=None) -> dict:
    """Tell the household coordinator once, in the 30 days before warranty end.
    The notice is a reminder, not proof of a claim, and it writes nothing in D07."""
    today = today or timezone.localdate()
    horizon = today + datetime.timedelta(days=30)
    sent = 0
    due = Appliance.objects.filter(
        warranty_reminded=False, warranty_until__isnull=False, warranty_until__gte=today, warranty_until__lte=horizon,
    ).exclude(household__status="archived").select_related("household")
    for item in due:
        people = _coordinators(item.household)
        if not people:
            continue
        _notify_detail(
            people, item.household,
            f"Warranty reminder: {item.name} at {item.household.name}",
            f"The warranty on {item.name} ends on {item.warranty_until:%d %b %Y}. "
            "This is a reminder only, not proof of a warranty claim.",
            source=item.household, metadata={"reminder": "warranty", "is_claim": False, "appliance_id": str(item.id)},
        )
        item.warranty_reminded = True
        item.save(update_fields=["warranty_reminded", "updated_at"])
        sent += 1
    return {"warranty_reminders": sent}


def visible_appliances(household, view):
    if view.level == "limited":
        return Appliance.objects.none()
    return household.appliances.all()


# --- utilities (§13) -----------------------------------------------------------------------------


def add_utility(*, account, household, view, kind, provider, reference, next_reading_on=None, assignee=None) -> UtilityAccount:
    _need(view, "manage_information")
    if kind not in UtilityAccount.Kind.values:
        raise ValidationPlatformError("Choose the kind of utility.")
    provider = _no_secrets(provider or "", "provider")
    reference = _no_secrets(reference or "", "account reference")
    if not provider or not reference:
        raise ValidationPlatformError("Give the provider and the account reference.")
    if assignee is not None and not _in_household(household, assignee):
        raise ValidationPlatformError("Assign the reading to someone in this household.")
    row = UtilityAccount.objects.create(
        household=household, kind=kind, provider=provider[:255], reference=reference[:128],
        next_reading_on=_date(next_reading_on, "next reading", required=False), assignee=assignee,
    )
    _open_reading_task(row, account)
    _log(household, account, "utility_added", f"Utility {row.get_kind_display()} at {household.name}", {"id": str(row.id)})
    return row


def _open_reading_task(util: UtilityAccount, actor, today=None) -> UtilityAccount:
    """Open a D09 task when a reading is due. The task text has no account reference."""
    today = today or timezone.localdate()
    if util.task_id or not util.assignee_id or not util.next_reading_on:
        return util
    if util.next_reading_on > today:
        return util
    util.task_id = _task(
        actor, util.household, util.assignee,
        f"Meter reading ({util.get_kind_display()}) at {util.household.name}",
        "Record the reading. Account references stay with the household.",
        due=util.next_reading_on, source=util,
    )
    if util.task_id:
        util.save(update_fields=["task_id", "updated_at"])
    return util


def utility_reading_tasks(today=None) -> dict:
    today = today or timezone.localdate()
    opened = 0
    due = UtilityAccount.objects.filter(
        task_id__isnull=True, assignee__isnull=False, next_reading_on__isnull=False, next_reading_on__lte=today,
    ).exclude(household__status="archived").select_related("household", "assignee")
    for util in due:
        before = util.task_id
        _open_reading_task(util, util.assignee, today)
        if util.task_id and util.task_id != before:
            opened += 1
    return {"reading_tasks": opened}


def record_reading(*, account, household, view, utility: UtilityAccount, read_on, value, unit) -> UtilityReading:
    """Append a reading. Nothing here updates or deletes an earlier one."""
    if utility.household_id != household.id:
        raise PermissionDeniedError("Not found.")
    if view.level == "limited":
        if utility.assignee_id != account.id or not utility.task_id:
            raise PermissionDeniedError("Not found.")
    elif view.level is None:
        raise PermissionDeniedError("Not found.")
    unit = _no_secrets(unit or "", "unit")
    if not unit:
        raise ValidationPlatformError("Give the unit.")
    reading = UtilityReading.objects.create(
        account=utility, read_on=_date(read_on, "reading date"), value=_qty(value, "reading", allow_zero=True),
        unit=unit[:32], recorded_by=account,
    )
    due = utility.next_reading_on
    if due and reading.read_on >= due - datetime.timedelta(days=14):
        # The reading is the work: close its task, and the next period gets a new one.
        if utility.task_id:
            finish_work(utility.task_id, account, "Reading recorded.")
        utility.task_id = None
        utility.next_reading_on = _next(max(due or reading.read_on, reading.read_on), "monthly")
        utility.save(update_fields=["task_id", "next_reading_on", "updated_at"])
    return reading


def visible_utilities(household, view, account):
    """Full accounts for members. Staff and guests see a reading is due only
    when a D09 task was opened for them, and never the account reference."""
    if view.level == "limited":
        due = household.utilities.filter(assignee=account, task_id__isnull=False)
        return UtilityAccount.objects.none(), due
    return household.utilities.prefetch_related("readings"), UtilityAccount.objects.none()


# --- transport (§17) -----------------------------------------------------------------------------


def _keeper(household, keeper: HouseholdMember) -> HouseholdMember:
    if keeper is None or keeper.household_id != household.id or keeper.status not in HouseholdMember.CURRENT:
        raise ValidationPlatformError("Choose a keeper in this household.")
    return keeper


def add_vehicle(*, account, household, view, name, kind, keeper: HouseholdMember) -> HouseholdVehicle:
    _need(view, "organise_activities")
    name = _no_secrets(name or "", "vehicle name")
    if not name or kind not in HouseholdVehicle.Kind.values:
        raise ValidationPlatformError("Name it and choose car, driver or other.")
    row = HouseholdVehicle.objects.create(household=household, name=name[:255], kind=kind, keeper=_keeper(household, keeper))
    _log(household, account, "vehicle_added", f"Transport {row.name}", {"id": str(row.id)})
    return row


def add_trip(*, account, household, view, vehicle: HouseholdVehicle, when, purpose, driver, private_note="") -> HouseholdTrip:
    if vehicle.household_id != household.id:
        raise PermissionDeniedError("Not found.")
    is_keeper = vehicle.keeper.person_id == getattr(account, "person_id", None)
    if not (view.can("organise_activities") or is_keeper):
        raise PermissionDeniedError("The keeper or a coordinator logs the trip.")
    if driver is None or not _in_household(household, driver):
        raise ValidationPlatformError("The driver must be in this household.")
    purpose = _no_secrets(purpose or "", "purpose")
    if not purpose:
        raise ValidationPlatformError("Say what the trip was for.")
    trip = HouseholdTrip.objects.create(
        vehicle=vehicle, when=_when(when), purpose=purpose[:500], driver=driver,
        private_note=_no_secrets(private_note or "", "private note"), recorded_by=account,
    )
    return trip


def sees_trip_note(view, account, household, vehicle: HouseholdVehicle) -> bool:
    """Keeper and household administrators. A regular occupant does not."""
    if view.level == "admin":
        return True
    if active_roles(household, account).filter(role__in=["administrator", "head"]).exists():
        return True
    return vehicle.keeper.person_id == getattr(account, "person_id", None)


def visible_transport(household, view, account):
    vehicles = household.vehicles.select_related("keeper__person")
    trips = HouseholdTrip.objects.filter(vehicle__household=household).select_related("vehicle__keeper__person", "driver")
    if view.level == "limited":
        vehicles = vehicles.filter(keeper__person_id=account.person_id)
        trips = trips.filter(vehicle__keeper__person_id=account.person_id)
    return vehicles, trips


# --- budgets (§18) -------------------------------------------------------------------------------


def add_budget(*, account, household, view, name, period_start, period_end, planned_amount, currency="",
               finance_entity_id=None) -> HouseholdBudget:
    """Store the plan. Do not post a journal and do not read anyone's transactions."""
    _need(view, "approve_requests")
    name = _no_secrets(name or "", "budget name")
    if not name:
        raise ValidationPlatformError("Name the budget.")
    start, end = _date(period_start, "period start"), _date(period_end, "period end")
    if end < start:
        raise ValidationPlatformError("The period can't end before it starts.")
    code = (currency or home_currency()).strip().upper()[:3] or home_currency()
    if len(code) != 3:
        raise ValidationPlatformError("Give a three-letter currency.")
    return HouseholdBudget.objects.create(
        household=household, name=name[:255], finance_entity_id=_finance_entity(account, household, finance_entity_id),
        period_start=start, period_end=end, planned_amount=_money(planned_amount, "planned amount"), currency=code,
        created_by=account,
    )


def _finance_entity(account, household, entity_id) -> str:
    """Link a D07 entity only when this person may view it. Otherwise reject.
    This does not load transactions."""
    if entity_id in (None, ""):
        return ""
    import uuid

    try:
        uuid.UUID(str(entity_id))
    except (ValueError, TypeError) as exc:
        raise ValidationPlatformError("That finance record wasn't found.") from exc
    from apps.departments.finance.services import get_entity, user_can_view_entity

    try:
        entity, _access = get_entity(account, household.family_group, entity_id, level="summary")
    except PermissionDeniedError as exc:
        raise PermissionDeniedError("You can't link a finance record you can't view.") from exc
    if not user_can_view_entity(account=account, entity=entity):
        raise PermissionDeniedError("You can't link a finance record you can't view.")
    return str(entity.id)


def visible_budgets(household, view):
    if view.level == "limited":
        return HouseholdBudget.objects.none()
    return household.budgets.all()
