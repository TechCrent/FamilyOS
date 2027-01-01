"""How a household's operations are shown to one person, filtered to what they may see (moved out of
operations_views.py for FamilyAI stage 1, unchanged, so the screens and the assistant share one rule)."""

import datetime

from django.utils import timezone

from apps.platform.identity.models import UserAccount

from . import operations as ops
from .models import RoutineOccurrence, StaffArrangement

def _s(v):
    return str(v) if v is not None else None


def _u(a):
    return a.username if a else None


def _user(username):
    return UserAccount.objects.filter(username=username or "").select_related("person").first() if username else None


def _stage3(household, view, account) -> dict:
    """Stage 3, already filtered. Utility references and trip private notes are
    omitted for anyone who may not see them."""
    lists, occurrences = ops.visible_cleaning(household, view, account)
    appliances = ops.visible_appliances(household, view)
    accounts, due = ops.visible_utilities(household, view, account)
    vehicles, trips = ops.visible_transport(household, view, account)
    budgets = ops.visible_budgets(household, view)
    return {
        "checklists": [{"id": str(c.id), "name": c.name, "tasks": c.tasks} for c in lists],
        "cleaning_occurrences": [{"id": str(o.id), "checklist_id": str(o.checklist_id), "name": o.checklist.name,
                                  "tasks": o.checklist.tasks, "due_on": o.due_on, "status": o.status,
                                  "assignee": _u(o.assignee), "task_id": _s(o.task_id)} for o in occurrences],
        "appliances": [{"id": str(a.id), "name": a.name, "location": a.location, "purchased_on": a.purchased_on,
                        "warranty_until": a.warranty_until, "notes": a.notes, "warranty_is_claim": False}
                       for a in appliances],
        "utilities": [{"id": str(u.id), "kind": u.kind, "provider": u.provider, "reference": u.reference,
                       "next_reading_on": u.next_reading_on, "assignee": _u(u.assignee),
                       "readings": [{"read_on": r.read_on, "value": str(r.value), "unit": r.unit}
                                    for r in u.readings.all()]} for u in accounts],
        "readings_due": [{"id": str(u.id), "kind": u.kind, "due_on": u.next_reading_on, "task_id": _s(u.task_id)}
                         for u in due],
        "vehicles": [{"id": str(v.id), "name": v.name, "kind": v.kind, "keeper": v.keeper.person.display_name}
                     for v in vehicles],
        "trips": [{"id": str(t.id), "vehicle_id": str(t.vehicle_id), "vehicle": t.vehicle.name, "when": t.when,
                   "purpose": t.purpose, "driver": _u(t.driver),
                   "private_note": t.private_note if ops.sees_trip_note(view, account, household, t.vehicle) else None}
                  for t in trips],
        "budgets": [{"id": str(b.id), "name": b.name, "finance_entity_id": b.finance_entity_id or None,
                     "period_start": b.period_start, "period_end": b.period_end, "planned_amount": str(b.planned_amount),
                     "currency": b.currency, "figures": ops.FIGURES_LIVE_IN_FINANCE} for b in budgets],
    }


def _request_row(r, me) -> dict:
    """A repair report. A passed-on repair shows what the property record says; nothing of that is copied."""
    from . import repairs

    p = repairs.progress(r)
    return {"id": str(r.id), "description": r.description, "location": r.location, "urgency": r.urgency, "status": repairs.shown_status(r),
            "reported_by": _u(r.reported_by), "coordinator": _u(r.coordinator), "resolution": r.resolution,
            "property_status": p["label"], "progress": p["state"], "can_say_not_fixed": repairs.can_say_not_fixed(r, me),
            "passed_on": bool(r.property_request_id)}


def overview(household, view, account) -> dict:
    limited = view.level == "limited"
    me = account
    today = timezone.localdate()
    resp = household.responsibilities.select_related("assignee")
    if limited:
        resp = resp.filter(assignee=me)
    occ = RoutineOccurrence.objects.filter(responsibility__in=resp).select_related("responsibility")
    occ = occ.filter(due_on__gte=today - datetime.timedelta(days=30))
    items = [i for i in household.inventory.filter(archived=False).select_related("owner_person", "responsible")
             if ops.can_see_item(view, me, i)]
    shopping = household.shopping.select_related("requested_by", "approved_by", "shopper")
    if limited:
        shopping = shopping.filter(shopper=me)
    meals = household.meals.filter(date__gte=today - datetime.timedelta(days=1)).select_related("cook")
    if limited:
        meals = meals.filter(cook=me)
    visits = household.visits.filter(status__in=["expected", "arrived"]).select_related("host")
    requests = household.requests.select_related("reported_by", "coordinator")
    if limited:
        requests = requests.filter(reported_by=me)
    staff = StaffArrangement.objects.filter(member__household=household).select_related("member__person")
    if not view.can("coordinate_staff"):
        staff = staff.filter(member__person=me.person)
    data = {
        "powers": sorted(view.powers) if view.level != "admin" else ["all"],
        "level": view.level,
        "responsibilities": [{"id": str(r.id), "name": r.name, "area": r.area, "frequency": r.frequency, "next_due": r.next_due,
                              "assignee": _u(r.assignee), "standard": r.standard, "active": r.active} for r in resp],
        "occurrences": [{"id": str(o.id), "name": o.responsibility.name, "due_on": o.due_on, "status": o.status,
                         "task_id": _s(o.task_id), "reviewed_note": o.reviewed_note} for o in occ],
        "staff": [{"id": str(s.id), "member_id": str(s.member_id), "name": s.member.person.display_name, "role": s.role, "schedule": s.schedule,
                   "duties": s.duties, "emergency_contact": s.emergency_contact, "arrangement_reference": s.arrangement_reference,
                   "review_notes": s.review_notes if view.can("coordinate_staff") else []} for s in staff],
        "inventory": [{"id": str(i.id), "name": i.name, "category": i.category, "unit": i.unit, "quantity": str(i.quantity),
                       "counted_quantity": _s(i.counted_quantity), "counted_at": i.counted_at, "reorder_level": _s(i.reorder_level),
                       "low": i.reorder_level is not None and i.quantity <= i.reorder_level, "location": i.location, "holding": i.holding,
                       "expires_on": i.expires_on, "expired": bool(i.expires_on and i.expires_on < today),
                       "mine": i.owner_person_id == me.person_id} for i in items],
        "shopping": [{"id": str(x.id), "name": x.name, "quantity": str(x.quantity), "unit": x.unit, "status": x.status, "priority": x.priority,
                      "automatic": x.automatic, "requested_by": _u(x.requested_by), "approved_by": _u(x.approved_by), "shopper": _u(x.shopper),
                      "estimated_cost": None if limited else _s(x.estimated_cost), "actual_cost": None if limited else _s(x.actual_cost),
                      "note": x.note} for x in shopping[:200]],
        "meals": [{"id": str(m.id), "date": m.date, "slot": m.slot, "dish": m.dish, "alternatives": m.alternatives, "cook": _u(m.cook)} for m in meals],
        "dietary_notes": [{"id": str(n.id), "person": n.person.display_name, "kind": n.kind, "text": n.text, "share_with_cooks": n.share_with_cooks}
                          for n in ops.visible_dietary_notes(view, me, household)],
        "requests": [_request_row(r, me) for r in requests[:100]],
        "visits": [({"id": str(v.id), "guest_name": v.guest_name, "arrives_on": v.arrives_on, "leaves_on": v.leaves_on,
                     "accommodation": v.accommodation, "staff_preparation": v.staff_preparation}
                    if limited else
                    {"id": str(v.id), "guest_name": v.guest_name, "arrives_on": v.arrives_on, "leaves_on": v.leaves_on, "host": _u(v.host),
                     "accommodation": v.accommodation, "requirements": v.requirements, "staff_preparation": v.staff_preparation,
                     "status": v.status})
                   for v in visits if not limited or v.staff_preparation],
    }
    data.update(_stage3(household, view, account))
    return data
