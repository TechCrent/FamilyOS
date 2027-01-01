"""D17 Stage 2 and Stage 3: domestic operations.

Who may do what uses the Stage 1 household view (services.view_of):
  - routines, meals, cleaning checklists and transport: organise_activities;
  - staff arrangements: coordinate_staff;
  - inventory and shopping lists: manage_supplies; approving a shopping
    request: approve_requests, never your own request (rule 13);
  - appliances and utility accounts: manage_information;
  - household budget plans: approve_requests (a plan only; D07 keeps the ledger);
  - repair requests: anyone in the household reports; report_maintenance
    coordinates and passes building work to D05 (rule 9);
  - visits: members plan their own; manage_information manages any.
Staff and guests ("limited") see only their own responsibilities and
arrangement, the shopping they're asked to do, staff-controlled supplies,
meals they cook (with the dietary notes shared with cooks), and what they
need to prepare for visits (§8.3, §24.2). Stage 3 adds only: cleaning
occurrences assigned to them, and a meter reading that is due when a D09
task was opened for them. They never see utility account references.
Personal belongings are their owner's alone (rule 11).
Trip private notes are the keeper's and household administrators'.
"""

from __future__ import annotations

import calendar
import datetime
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.common.home import home_currency
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import (
    Appliance,
    CleaningChecklist,
    CleaningOccurrence,
    DietaryNote,
    HouseholdBudget,
    HouseholdMember,
    HouseholdRequest,
    HouseholdTrip,
    HouseholdVehicle,
    InventoryItem,
    MealPlan,
    Responsibility,
    RoutineOccurrence,
    ShoppingItem,
    StaffArrangement,
    StockMovement,
    UtilityAccount,
    UtilityReading,
    Visit,
)
from apps.platform.authz.services import has_active_membership
from apps.surfaces.console import same_human

from .handoff import finish as finish_work
from .services import Ctx, _log, active_roles, get_household, view_of

FIGURES_LIVE_IN_FINANCE = "figures live in Finance"

OPEN_TASK = {"draft", "proposed", "awaiting_assignment", "assigned", "accepted", "in_progress", "on_hold", "blocked", "under_review", "rejected"}


def _need(view, power, msg="Your household role doesn't include that."):
    if not view.can(power):
        raise PermissionDeniedError(msg)


def _not_limited(view):
    if view.level == "limited":
        raise PermissionDeniedError("Staff and guests can't do that.")


def _qty(value, what="quantity", allow_zero=False) -> Decimal:
    try:
        d = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValidationPlatformError(f"Give the {what}.") from exc
    if d < 0 or (d == 0 and not allow_zero):
        raise ValidationPlatformError(f"The {what} must be more than zero.")
    return d


def _date(value, what="date", required=True):
    if value in (None, ""):
        if required:
            raise ValidationPlatformError(f"Give the {what}.")
        return None
    if isinstance(value, datetime.date):
        return value
    try:
        return datetime.date.fromisoformat(str(value))
    except ValueError as exc:
        raise ValidationPlatformError(f"Give the {what} as YYYY-MM-DD.") from exc


def _in_household(household, account) -> bool:
    return account is not None and household.members.filter(person=account.person, status__in=HouseholdMember.CURRENT).exists()


def _notify(accounts, household, title, priority="normal"):
    from apps.platform.notifications.services import create_notification

    for a in {x.id: x for x in accounts if x is not None}.values():
        create_notification(recipient=a, department="D17", family_group=household.family_group, title=title[:255], priority=priority,
                            locked_preview="Household update", source_object_type="Household", source_object_id=str(household.id))


def _still_here(household, account) -> bool:
    """A role means nothing once its holder has left the family."""
    return has_active_membership(person=account.person, family_group=household.family_group)


def _with_power(household, power) -> list:
    now = timezone.now()
    rows = household.roles.filter(revoked_at__isnull=True).exclude(expires_at__lt=now).select_related("account__person")
    return [r.account for r in rows if power in (r.powers or []) and _still_here(household, r.account)]


def _task(account, household, assignee, title, description="", due=None, review=False, source=None):
    """D09 owns the task (§7.2, rule 7). If the maker can't make it, a coordinator does; if nobody can, a coordinator is told."""
    from .handoff import make_task

    return make_task(account, household, assignee, title, description, due, review, source)


# --- routines (§7) -----------------------------------------------------------------------------


def _next(d: datetime.date, freq: str) -> datetime.date | None:
    if freq == "daily":
        return d + datetime.timedelta(days=1)
    if freq == "weekly":
        return d + datetime.timedelta(weeks=1)
    if freq in ("monthly", "seasonal"):
        months = 1 if freq == "monthly" else 3
        y, m = divmod(d.month - 1 + months, 12)
        year, month = d.year + y, m + 1
        return datetime.date(year, month, min(d.day, calendar.monthrange(year, month)[1]))
    return None


def add_responsibility(*, account, household, view, name, frequency, next_due, assignee=None, area="other", description="",
                       standard="", needs_review=False) -> Responsibility:
    _need(view, "organise_activities")
    if not (name or "").strip():
        raise ValidationPlatformError("Name the responsibility.")
    if frequency not in Responsibility.Frequency.values or area not in Responsibility.Area.values:
        raise ValidationPlatformError("Choose how often, and the area.")
    if assignee is not None and not _in_household(household, assignee):
        raise ValidationPlatformError("Assign it to someone in this household.")
    r = Responsibility.objects.create(household=household, name=name.strip(), area=area, description=description or "",
                                      standard=standard or "", assignee=assignee, frequency=frequency,
                                      next_due=_date(next_due, "first due date"), needs_review=bool(needs_review), created_by=account)
    _log(household, account, "responsibility_added", f"Responsibility {r.name}", {"id": str(r.id)})
    return r


def routines_daily(today=None) -> dict:
    """Open today's occurrences as D09 tasks; occurrences whose task wasn't
    finished by the next day are marked missed and stay listed (§7.3)."""
    from apps.departments.tasks.models import Task

    today = today or timezone.localdate()
    created = missed = 0
    for r in Responsibility.objects.filter(active=True, next_due__lte=today).exclude(household__status="archived").select_related("household", "assignee", "created_by"):
        guard = 0
        while r.next_due and r.next_due <= today and guard < 400:
            occ, made = RoutineOccurrence.objects.get_or_create(responsibility=r, due_on=r.next_due)
            if made:
                if r.assignee_id:
                    occ.task_id = _task(r.created_by or r.assignee, r.household, r.assignee, f"{r.name} ({r.household.name})",
                                        r.standard or r.description, due=r.next_due, review=r.needs_review, source=r)
                    occ.save(update_fields=["task_id", "updated_at"])
                created += 1
            nxt = _next(r.next_due, r.frequency)
            if nxt is None:
                r.active = False
                break
            r.next_due = nxt
            guard += 1
        r.save(update_fields=["next_due", "active", "updated_at"])
    for occ in RoutineOccurrence.objects.filter(status=RoutineOccurrence.Status.OPEN).select_related("responsibility__household"):
        task = Task.objects.filter(id=occ.task_id).first() if occ.task_id else None
        if task is not None and task.status in ("completed", "verified"):
            occ.status = RoutineOccurrence.Status.DONE
            occ.save(update_fields=["status", "updated_at"])
        elif occ.due_on < today:
            occ.status = RoutineOccurrence.Status.MISSED
            occ.save(update_fields=["status", "updated_at"])
            if task is not None and task.status in OPEN_TASK:
                pass  # the task stays open in D09; D17 only records that the routine was missed
            missed += 1
    return {"occurrences": created, "missed": missed}


def review_missed(*, account, household, view, occurrence: RoutineOccurrence, note: str) -> RoutineOccurrence:
    _need(view, "organise_activities")
    if occurrence.status != RoutineOccurrence.Status.MISSED or not (note or "").strip():
        raise ValidationPlatformError("Record what happened with the missed routine.")
    occurrence.reviewed_note = note.strip()
    occurrence.save(update_fields=["reviewed_note", "updated_at"])
    return occurrence


# --- staff (§8) --------------------------------------------------------------------------------


def set_staff_arrangement(*, account, household, view, member: HouseholdMember, role, schedule="", duties="", qualifications="",
                          emergency_contact="", arrangement_reference="", contract_document_id=None) -> StaffArrangement:
    _need(view, "coordinate_staff")
    if member.household_id != household.id or member.occupancy not in HouseholdMember.STAFF:
        raise ValidationPlatformError("Arrangements are for the household's domestic staff and caregivers.")
    if role not in StaffArrangement.Role.values:
        raise ValidationPlatformError("Choose the role.")
    if contract_document_id:
        from apps.platform.authz.record_visibility import can_view_record

        if not can_view_record(account=account, family_group=household.family_group, object_type="Document", object_id=contract_document_id):
            raise ValidationPlatformError("Contract document not found.")
    s, _ = StaffArrangement.objects.update_or_create(member=member, defaults={
        "role": role, "schedule": schedule or "", "duties": duties or "", "qualifications": qualifications or "", "emergency_contact": emergency_contact or "",
        "arrangement_reference": arrangement_reference or "", "contract_document_id": contract_document_id or None})
    _log(household, account, "staff_arrangement_set", "Staff arrangement recorded", {"member": str(member.id), "role": role})
    return s


def add_staff_review(*, account, household, view, arrangement: StaffArrangement, note: str) -> StaffArrangement:
    _need(view, "coordinate_staff")
    if not (note or "").strip():
        raise ValidationPlatformError("Write the review note.")
    arrangement.review_notes = [*arrangement.review_notes, {"at": timezone.now().isoformat(), "by": account.username, "note": note.strip()}]
    arrangement.save(update_fields=["review_notes", "updated_at"])
    return arrangement


# --- inventory (§9) ---------------------------------------------------------------------------


def can_see_item(view, account, item: InventoryItem) -> bool:
    if item.holding == InventoryItem.Holding.PERSONAL:
        return item.owner_person_id == account.person_id  # rule 11: not even household managers
    if view.level == "limited":
        return item.holding == InventoryItem.Holding.STAFF or item.responsible_id == account.id
    if item.holding == InventoryItem.Holding.RESTRICTED:
        return view.can("manage_supplies") or item.responsible_id == account.id
    return True


def _can_change_item(view, account, item) -> bool:
    if item.holding == InventoryItem.Holding.PERSONAL:
        return item.owner_person_id == account.person_id
    return view.can("manage_supplies") or item.responsible_id == account.id


def add_item(*, account, household, view, name, category="general", unit="each", quantity=0, reorder_level=None, location="",
             holding="shared", expires_on=None, responsible=None) -> InventoryItem:
    if holding == InventoryItem.Holding.PERSONAL:
        _not_limited(view)  # anyone in the household may list their own belongings
    else:
        _need(view, "manage_supplies")
    if not (name or "").strip() or category not in InventoryItem.Category.values or holding not in InventoryItem.Holding.values:
        raise ValidationPlatformError("Name it and choose the category and who holds it.")
    if responsible is not None and not _in_household(household, responsible):
        raise ValidationPlatformError("The responsible person must be in this household.")
    item = InventoryItem.objects.create(household=household, name=name.strip(), category=category, unit=unit or "each",
                                        quantity=_qty(quantity or 0, allow_zero=True),
                                        reorder_level=_qty(reorder_level, "reorder level", allow_zero=True) if reorder_level not in (None, "") else None,
                                        location=location or "", holding=holding, expires_on=_date(expires_on, required=False),
                                        owner_person=account.person if holding == InventoryItem.Holding.PERSONAL else None,
                                        responsible=responsible)
    if item.quantity:
        StockMovement.objects.create(item=item, kind="add", quantity=item.quantity, note="Opening stock", by=account)
    return item


def move_stock(*, account, household, view, item: InventoryItem, kind, quantity, note="", to_item=None) -> InventoryItem:
    if item.household_id != household.id or not can_see_item(view, account, item):
        raise PermissionDeniedError("Item not found.")
    if kind not in StockMovement.Kind.values or kind == "transfer_in":
        raise ValidationPlatformError("Add, use, waste, adjust, count or transfer.")
    is_staff_use = view.level == "limited" and kind in ("use", "waste")
    if not (_can_change_item(view, account, item) or is_staff_use):
        raise PermissionDeniedError("You can't change this stock.")
    q = _qty(quantity, allow_zero=kind in ("adjust", "count"))
    with transaction.atomic():
        item = InventoryItem.objects.select_for_update().get(pk=item.pk)
        if kind == "add":
            item.quantity += q
        elif kind in ("use", "waste", "transfer_out"):
            item.quantity = max(item.quantity - q, Decimal(0))
        elif kind == "adjust":
            if not (note or "").strip():
                raise ValidationPlatformError("Say why the stock is adjusted.")
            item.quantity = q
        elif kind == "count":
            # A physical count: verified stock, and the estimate is corrected to it (rule 12).
            item.counted_quantity, item.counted_at, item.counted_by, item.quantity = q, timezone.now(), account, q
        if kind == "transfer_out":
            if to_item is None or to_item.id == item.id or to_item.household.family_group_id != household.family_group_id:
                raise ValidationPlatformError("Choose the item in the other household.")
            to_view = view_of(Ctx(account, household.family_group), to_item.household)
            if not to_view.can("manage_supplies"):
                raise PermissionDeniedError("You need supplies access in both households.")
            to_item.quantity += q
            to_item.save(update_fields=["quantity", "updated_at"])
            StockMovement.objects.create(item=to_item, kind="transfer_in", quantity=q, note=f"From {household.name}", by=account)
        if item.reorder_level is None or item.quantity > item.reorder_level:
            item.low_notified = False
        item.save()
        StockMovement.objects.create(item=item, kind=kind, quantity=q, note=note or "", by=account)
    _low_stock(item, account)
    return item


def _low_stock(item, account):
    """Low stock adds a request to the shopping list once; it still needs
    someone to approve it (rules 13, 18)."""
    if item.low_notified or item.reorder_level is None or item.quantity > item.reorder_level or item.holding == "personal":
        return
    h = item.household
    if not h.shopping.filter(item=item, status__in=["requested", "approved"]).exists():
        ShoppingItem.objects.create(household=h, name=item.name, item=item, unit=item.unit, quantity=max(item.reorder_level * 2 - item.quantity, Decimal(1)),
                                    requested_by=None, automatic=True, note="Low stock")
    _notify(_with_power(h, "manage_supplies") + _with_power(h, "approve_requests"), h, f"Low stock: {item.name} at {h.name}")
    item.low_notified = True
    item.save(update_fields=["low_notified", "updated_at"])


# --- shopping (§10) ------------------------------------------------------------------------------


def add_shopping(*, account, household, view, name, quantity=1, unit="each", item_id=None, priority="normal", preferred_brand="",
                 estimated_cost=None, note="") -> ShoppingItem:
    _not_limited(view)
    if view.level != "admin" and view.membership is None and not view.powers:
        raise PermissionDeniedError("Only people in the household request shopping.")
    if not (name or "").strip():
        raise ValidationPlatformError("What's needed?")
    item = None
    if item_id:
        item = household.inventory.filter(id=item_id).first()
        if item is None or not can_see_item(view, account, item):
            raise ValidationPlatformError("Item not found.")
    s = ShoppingItem.objects.create(household=household, name=name.strip(), quantity=_qty(quantity), unit=unit or "each", item=item,
                                    priority=priority if priority in ("urgent", "normal", "low") else "normal",
                                    preferred_brand=preferred_brand or "", note=note or "", requested_by=account,
                                    estimated_cost=_qty(estimated_cost, "estimate", allow_zero=True) if estimated_cost not in (None, "") else None)
    if no_other_approver(household, account):  # a home with one adult: nobody else could say yes, so it doesn't wait
        s.status, s.approved_by, s.shopper = ShoppingItem.Status.APPROVED, account, account
        s.save(update_fields=["status", "approved_by", "shopper", "updated_at"])
    return s


def no_other_approver(household, requester) -> bool:
    """True when the requester is an adult and nobody else in the household could approve shopping: a one-adult home."""
    from apps.platform.authz.audience import accounts_with_permission
    from apps.platform.authz.authority import is_minor

    from .services import PERM_ADMIN

    if requester is None or is_minor(requester.person):
        return False
    others = [*_with_power(household, "approve_requests"), *accounts_with_permission(household.family_group, PERM_ADMIN)]
    return not any(not same_human(a, requester) and not is_minor(a.person) for a in others)


def decide_shopping(*, account, household, view, entry: ShoppingItem, approve: bool, shopper=None, note="") -> ShoppingItem:
    _need(view, "approve_requests", "Only people who approve household requests decide shopping.")
    if entry.requested_by_id is not None and same_human(entry.requested_by, account) and not no_other_approver(household, account):
        raise PermissionDeniedError("Someone other than the person who asked approves it.")
    if entry.status != ShoppingItem.Status.REQUESTED:
        raise ValidationPlatformError("Already decided.")
    if not approve and not (note or "").strip():
        raise ValidationPlatformError("Say why it's declined.")
    entry.status = ShoppingItem.Status.APPROVED if approve else ShoppingItem.Status.DECLINED
    entry.approved_by, entry.note = account, (note or entry.note)
    if approve and shopper is not None:
        if not _in_household(household, shopper):
            raise ValidationPlatformError("The shopper must be in this household.")
        entry.shopper = shopper
        entry.task_id = _task(account, household, shopper, f"Buy {entry.quantity:g} {entry.unit} {entry.name}", entry.note, source=entry)
    entry.save()
    if approve and shopper is not None and not entry.task_id and shopper.id != account.id:
        _notify([shopper], household, f"Shopping for {household.name}: {entry.name}")  # a task already tells them once
    return entry


def mark_bought(*, account, household, view, entry: ShoppingItem, actual_cost=None, receipt_reference="") -> ShoppingItem:
    if entry.status != ShoppingItem.Status.APPROVED:
        raise ValidationPlatformError("Only approved shopping can be marked bought.")
    if not (entry.shopper_id == account.id or view.can("manage_supplies")):
        raise PermissionDeniedError("The shopper or the supplies manager records the purchase.")
    entry.status = ShoppingItem.Status.PURCHASED
    entry.actual_cost = _qty(actual_cost, "cost", allow_zero=True) if actual_cost not in (None, "") else None
    entry.receipt_reference = receipt_reference or ""
    entry.save()
    finish_work(entry.task_id, account, "Bought.")
    if entry.item_id:  # stock follows the purchase (estimated until counted)
        with transaction.atomic():
            item = InventoryItem.objects.select_for_update().get(pk=entry.item_id)
            item.quantity += entry.quantity
            if item.reorder_level is None or item.quantity > item.reorder_level:
                item.low_notified = False
            item.save()
            StockMovement.objects.create(item=item, kind="add", quantity=entry.quantity, note="Bought", by=account)
    return entry


# --- meals and dietary notes (§11) ----------------------------------------------------------------


def plan_meal(*, account, household, view, date, slot, dish, cook=None, alternatives="", ingredients="") -> MealPlan:
    _need(view, "organise_activities")
    if slot not in MealPlan.Slot.values or not (dish or "").strip():
        raise ValidationPlatformError("Choose the meal and the dish.")
    if cook is not None and not _in_household(household, cook):
        raise ValidationPlatformError("The cook must be in this household.")
    return MealPlan.objects.create(household=household, date=_date(date), slot=slot, dish=dish.strip(), cook=cook,
                                   alternatives=alternatives or "", ingredients=ingredients or "", created_by=account)


def add_dietary_note(*, account, household, view, kind, text, person=None, share_with_cooks=False, until=None) -> DietaryNote:
    person = person or account.person
    if person.id != account.person_id:
        _need(view, "manage_information", "Only the person, or a household coordinator, records dietary needs.")
    if not household.members.filter(person=person, status__in=HouseholdMember.CURRENT).exists():
        raise ValidationPlatformError("They must be in this household.")
    if kind not in DietaryNote.Kind.values or not (text or "").strip():
        raise ValidationPlatformError("Choose the kind and describe it.")
    return DietaryNote.objects.create(household=household, person=person, kind=kind, text=text.strip(), share_with_cooks=bool(share_with_cooks),
                                      until=_date(until, required=False), recorded_by=account)


def visible_dietary_notes(view, account, household) -> list[DietaryNote]:
    """Preferences and practices: the household. Allergies, medical and
    temporary needs: the person, coordinators, and cooks when shared."""
    out = []
    cooks = household.meals.filter(cook=account, date__gte=timezone.localdate() - datetime.timedelta(days=7)).exists()
    for n in household.dietary_notes.select_related("person"):
        sensitive = n.kind in ("allergy", "medical", "temporary")
        if n.person_id == account.person_id or view.can("manage_information"):
            out.append(n)
        elif view.level == "limited":
            if cooks and (n.share_with_cooks or not sensitive):
                out.append(n)
        elif not sensitive or (n.share_with_cooks and (cooks or view.can("organise_activities"))):
            out.append(n)
    return out


# --- repair requests (§15) -----------------------------------------------------------------------


def report_request(*, account, household, view, description, location="", urgency="normal") -> HouseholdRequest:
    if view.level is None:
        raise PermissionDeniedError("Household not found.")
    if not (description or "").strip():
        raise ValidationPlatformError("Describe the problem.")
    r = HouseholdRequest.objects.create(household=household, description=description.strip(), location=location or "",
                                        urgency=urgency if urgency in ("emergency", "urgent", "normal", "low") else "normal",
                                        reported_by=account)
    from .repairs import audience

    _notify(audience(household, account), household,
            f"Repair reported at {household.name}: {location or 'household'}", priority="high" if urgency in ("emergency", "urgent") else "normal")
    return r


def update_request(*, account, household, view, request: HouseholdRequest, status, note="", contractor="", estimated_cost=None) -> HouseholdRequest:
    _need(view, "report_maintenance")
    if request.status in ("escalated", "resolved", "cancelled"):
        raise ValidationPlatformError("This request is closed here." + (" Property management holds it now." if request.status == "escalated" else ""))
    if status not in ("acknowledged", "in_progress", "resolved", "cancelled"):
        raise ValidationPlatformError("Unknown status.")
    if status in ("resolved", "cancelled") and not (note or "").strip():
        raise ValidationPlatformError("Record the outcome.")
    request.status, request.coordinator = status, request.coordinator or account
    if contractor:
        request.contractor = contractor
    if estimated_cost not in (None, ""):
        request.estimated_cost = _qty(estimated_cost, "estimate", allow_zero=True)
    if note:
        request.resolution = note.strip()
    request.save()
    if status in ("resolved", "cancelled"):
        finish_work(request.task_id, account, "Repair dealt with.")
    return request


def escalate_to_property(*, account, household, view, request: HouseholdRequest, category="general") -> HouseholdRequest:
    """Building, structural and systems work belongs to D05 (§15.2). The D05
    request becomes the record; this one points to it."""
    from .repairs import pass_on

    _need(view, "report_maintenance")
    if request.property_request_id or request.status in ("resolved", "cancelled"):
        raise ValidationPlatformError("Already passed on or closed.")
    request = pass_on(account=account, household=household, request=request, category=category)
    _log(household, account, "request_escalated", "Repair passed to property management", {"property_request": str(request.property_request_id)})
    return request


def property_status(request: HouseholdRequest) -> str | None:
    from .repairs import progress

    return progress(request)["label"]


# --- visits (§21) ---------------------------------------------------------------------------------


def plan_visit(*, account, household, view, guest_name, arrives_on, leaves_on=None, accommodation="", requirements="",
               staff_preparation="", host=None) -> Visit:
    _not_limited(view)
    host = host or account
    if host.id != account.id:
        _need(view, "manage_information")
    if not _in_household(household, host) and view.level != "admin":
        raise ValidationPlatformError("The host must be in this household.")
    arrives, leaves = _date(arrives_on, "arrival date"), _date(leaves_on, required=False)
    if leaves and leaves < arrives:
        raise ValidationPlatformError("They can't leave before they arrive.")
    if not (guest_name or "").strip():
        raise ValidationPlatformError("Who is visiting?")
    v = Visit.objects.create(household=household, guest_name=guest_name.strip(), arrives_on=arrives, leaves_on=leaves, host=host,
                             accommodation=accommodation or "", requirements=requirements or "", staff_preparation=staff_preparation or "")
    staff = [m.person.account for m in household.members.filter(occupancy__in=HouseholdMember.STAFF, status__in=HouseholdMember.CURRENT)
             .select_related("person") if hasattr(m.person, "account")] if staff_preparation else []
    _notify(staff, household, f"Visit to prepare for at {household.name} on {arrives:%d %b}")
    return v


def visit_status(*, account, household, view, visit: Visit, status) -> Visit:
    if not (visit.host_id == account.id or view.can("manage_information")):
        raise PermissionDeniedError("The host or a household coordinator updates the visit.")
    if status not in ("arrived", "departed", "cancelled"):
        raise ValidationPlatformError("Arrived, departed or cancelled.")
    visit.status = status
    visit.save(update_fields=["status", "updated_at"])
    return visit


def resolve(account, household_id, family_group):
    return get_household(account=account, household_id=household_id, family_group=family_group)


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


def generate_cleaning_occurrence(*, account, household, view, checklist: CleaningChecklist, due_on, assignee) -> CleaningOccurrence:
    """One occurrence for a date, assigned to a member. D09 gets the task the
    same way a routine does. Misses are marked later and kept."""
    _need(view, "organise_activities")
    _same_household(checklist, household)
    if assignee is None or not _in_household(household, assignee):
        raise ValidationPlatformError("Assign it to someone in this household.")
    due = _date(due_on, "date")
    if CleaningOccurrence.objects.filter(checklist=checklist, due_on=due).exists():
        raise ValidationPlatformError("That date already has an occurrence.")
    occ = CleaningOccurrence.objects.create(checklist=checklist, due_on=due, assignee=assignee, status=CleaningOccurrence.Status.PENDING)
    occ.task_id = _task(account, household, assignee, f"{checklist.name} ({household.name})",
                        "\n".join(f"- {label}" for label in (checklist.tasks or [])), due=due, source=checklist)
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
