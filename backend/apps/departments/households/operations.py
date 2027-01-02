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
from django.utils import timezone

from apps.platform.common.home import home_currency
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import (
    DietaryNote,
    HouseholdMember,
    HouseholdRequest,
    InventoryItem,
    MealPlan,
    Responsibility,
    RoutineOccurrence,
    ShoppingItem,
    StaffArrangement,
    StockMovement,
    Visit,
)
from apps.platform.authz.services import has_active_membership
from apps.surfaces.console import same_human

from .handoff import finish as finish_work
from .services import Ctx, _log, get_household, view_of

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


def _for(account, household, assignee, member_id):
    """(who has it, the member it is for when they can't open the app)."""
    from apps.departments.tasks import homes

    if not member_id:
        return assignee, None
    named, person = homes.for_member(household, member_id)
    if named is not None:
        return named, None
    if assignee is not None:
        homes.check_people([assignee], household)
    keeper = assignee or homes.organiser_for(household, account)
    if keeper is None:
        raise ValidationPlatformError("Choose who will pass it on to them.")
    return keeper, household.members.get(id=member_id, person=person)


def _task(account, household, assignee, title, description="", due=None, review=False, source=None, for_member=None):
    """D09 owns the task (§7.2, rule 7). If the maker can't make it, a coordinator does; if nobody can, a coordinator is told."""
    from .handoff import make_task

    return make_task(account, household, assignee, title, description, due, review, source, for_person=for_member.person if for_member else None)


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
                       standard="", needs_review=False, member_id=None) -> Responsibility:
    _need(view, "organise_activities")
    if not (name or "").strip():
        raise ValidationPlatformError("Name the responsibility.")
    if frequency not in Responsibility.Frequency.values or area not in Responsibility.Area.values:
        raise ValidationPlatformError("Choose how often, and the area.")
    assignee, member = _for(account, household, assignee, member_id)
    if assignee is not None and member is None and not _in_household(household, assignee):
        raise ValidationPlatformError("Assign it to someone in this household.")
    r = Responsibility.objects.create(household=household, name=name.strip(), area=area, description=description or "",
                                      standard=standard or "", assignee=assignee, for_member=member, frequency=frequency,
                                      next_due=_date(next_due, "first due date"), needs_review=bool(needs_review), created_by=account)
    _log(household, account, "responsibility_added", f"Responsibility {r.name}", {"id": str(r.id)})
    return r


def routines_daily(today=None) -> dict:
    """Open today's occurrences as D09 tasks; occurrences whose task wasn't
    finished by the next day are marked missed and stay listed (§7.3)."""
    from apps.departments.tasks.models import Task

    today = today or timezone.localdate()
    created = missed = 0
    for r in Responsibility.objects.filter(active=True, next_due__lte=today).exclude(household__status="archived").select_related("household", "assignee", "created_by", "for_member__person"):
        guard = 0
        while r.next_due and r.next_due <= today and guard < 400:
            occ, made = RoutineOccurrence.objects.get_or_create(responsibility=r, due_on=r.next_due)
            if made:
                # With nobody chosen it still becomes a task, so whoever lives there sees it and can take it.
                occ.task_id = _task(r.created_by or r.assignee, r.household, r.assignee, f"{r.name} ({r.household.name})",
                                    r.standard or r.description, due=r.next_due, review=r.needs_review, source=r, for_member=r.for_member)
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


# A household's cleaning lists, appliances, meters, vehicles and budgets. Kept in upkeep.py, reached from here as before.
from .upkeep import (  # noqa: E402,F401
    _coordinators, _finance_entity, _keeper, _labels, _money, _no_secrets, _notify_detail, _open_reading_task,
    _same_household, _when, add_appliance, add_budget, add_checklist, add_trip, add_utility, add_vehicle, checklists_daily,
    complete_cleaning, generate_cleaning_occurrence, record_reading, sees_trip_note, utility_reading_tasks,
    visible_appliances, visible_budgets, visible_cleaning, visible_transport, visible_utilities, warranty_reminders,
)
