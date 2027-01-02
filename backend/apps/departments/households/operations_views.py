"""D17 Stage 2 API: one read of the household's operations, filtered to what
the viewer may see, and one action endpoint."""


from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.home import home_currency
from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import Person, UserAccount

from . import operations as ops
from .models import (
    CleaningChecklist,
    CleaningOccurrence,
    HouseholdMember,
    HouseholdRequest,
    HouseholdVehicle,
    InventoryItem,
    RoutineOccurrence,
    ShoppingItem,
    UtilityAccount,
    Visit,
)


from .presenters import _s, _stage3, _u, _user, overview  # noqa: F401  (moved out unchanged; the assistant uses them too)


def _valid(oid) -> bool:
    import uuid

    try:
        uuid.UUID(str(oid))
        return True
    except (ValueError, TypeError):
        return False


def _one(model, oid, **extra):
    obj = model.objects.filter(id=oid, **extra).first() if _valid(oid) else None
    if obj is None:
        raise PermissionDeniedError("Not found.")
    return obj


class OperationsView(APIView):
    def get(self, request, household_id):
        h, view, _ = ops.resolve(request.user, household_id, resolve_family_group(request))
        return Response(overview(h, view, request.user))

    def post(self, request, household_id, action):
        h, view, _ = ops.resolve(request.user, household_id, resolve_family_group(request))
        d, me = request.data, request.user
        if action == "responsibility":
            ops.add_responsibility(account=me, household=h, view=view, name=d.get("name"), frequency=d.get("frequency") or "",
                                   next_due=d.get("next_due"), assignee=_user(d.get("assignee")), member_id=d.get("member_id") or None, area=d.get("area") or "other",
                                   standard=d.get("standard") or "", needs_review=bool(d.get("needs_review")))
        elif action == "missed-review":
            ops.review_missed(account=me, household=h, view=view,
                              occurrence=_one(RoutineOccurrence, d.get("id"), responsibility__household=h), note=d.get("note") or "")
        elif action == "staff":
            ops.set_staff_arrangement(account=me, household=h, view=view, member=_one(HouseholdMember, d.get("member_id"), household=h),
                                      role=d.get("role") or "", schedule=d.get("schedule") or "", duties=d.get("duties") or "",
                                      emergency_contact=d.get("emergency_contact") or "",
                                      arrangement_reference=d.get("arrangement_reference") or "")
        elif action == "item":
            ops.add_item(account=me, household=h, view=view, name=d.get("name"), category=d.get("category") or "general",
                         unit=d.get("unit") or "each", quantity=d.get("quantity") or 0, reorder_level=d.get("reorder_level"),
                         location=d.get("location") or "", holding=d.get("holding") or "shared", expires_on=d.get("expires_on"))
        elif action == "stock":
            to_item = None
            if _valid(d.get("to_item_id")):
                to_item = InventoryItem.objects.filter(id=d["to_item_id"], household__family_group=h.family_group).select_related("household").first()
            ops.move_stock(account=me, household=h, view=view, item=_one(InventoryItem, d.get("id"), household=h), kind=d.get("kind") or "",
                           quantity=d.get("quantity"), note=d.get("note") or "", to_item=to_item)
        elif action == "shopping":
            ops.add_shopping(account=me, household=h, view=view, name=d.get("name"), quantity=d.get("quantity") or 1, unit=d.get("unit") or "each",
                             item_id=d.get("item_id"), priority=d.get("priority") or "normal", estimated_cost=d.get("estimated_cost"),
                             note=d.get("note") or "")
        elif action == "shopping-decide":
            ops.decide_shopping(account=me, household=h, view=view, entry=_one(ShoppingItem, d.get("id"), household=h),
                                approve=bool(d.get("approve")), shopper=_user(d.get("shopper")), note=d.get("note") or "")
        elif action == "shopping-bought":
            ops.mark_bought(account=me, household=h, view=view, entry=_one(ShoppingItem, d.get("id"), household=h),
                            actual_cost=d.get("actual_cost"), receipt_reference=d.get("receipt_reference") or "")
        elif action == "meal":
            ops.plan_meal(account=me, household=h, view=view, date=d.get("date"), slot=d.get("slot") or "", dish=d.get("dish") or "",
                          cook=_user(d.get("cook")), alternatives=d.get("alternatives") or "")
        elif action == "dietary":
            person = Person.objects.filter(id=d.get("person_id")).first() if _valid(d.get("person_id")) else None
            ops.add_dietary_note(account=me, household=h, view=view, kind=d.get("kind") or "", text=d.get("text") or "", person=person,
                                 share_with_cooks=bool(d.get("share_with_cooks")))
        elif action == "request":
            ops.report_request(account=me, household=h, view=view, description=d.get("description") or "", location=d.get("location") or "",
                               urgency=d.get("urgency") or "normal")
        elif action == "request-status":
            ops.update_request(account=me, household=h, view=view, request=_one(HouseholdRequest, d.get("id"), household=h),
                               status=d.get("status") or "", note=d.get("note") or "", contractor=d.get("contractor") or "",
                               estimated_cost=d.get("estimated_cost"))
        elif action == "request-escalate":
            ops.escalate_to_property(account=me, household=h, view=view, request=_one(HouseholdRequest, d.get("id"), household=h),
                                     category=d.get("category") or "general")
        elif action == "request-not-fixed":
            from .repairs import say_not_fixed

            say_not_fixed(account=me, household=h, request=_one(HouseholdRequest, d.get("id"), household=h), note=d.get("note") or "")
        elif action == "visit":
            ops.plan_visit(account=me, household=h, view=view, guest_name=d.get("guest_name"), arrives_on=d.get("arrives_on"),
                           leaves_on=d.get("leaves_on"), accommodation=d.get("accommodation") or "", requirements=d.get("requirements") or "",
                           staff_preparation=d.get("staff_preparation") or "")
        elif action == "visit-status":
            ops.visit_status(account=me, household=h, view=view, visit=_one(Visit, d.get("id"), household=h), status=d.get("status") or "")
        elif action == "checklist":
            ops.add_checklist(account=me, household=h, view=view, name=d.get("name"), tasks=d.get("tasks") or [])
        elif action == "checklist-occurrence":
            ops.generate_cleaning_occurrence(
                account=me, household=h, view=view, checklist=_one(CleaningChecklist, d.get("id"), household=h),
                due_on=d.get("due_on"), assignee=_user(d.get("assignee")), member_id=d.get("member_id") or None,
            )
        elif action == "checklist-done":
            ops.complete_cleaning(account=me, household=h, view=view,
                                  occurrence=_one(CleaningOccurrence, d.get("id"), checklist__household=h))
        elif action == "appliance":
            ops.add_appliance(account=me, household=h, view=view, name=d.get("name"), location=d.get("location") or "",
                              purchased_on=d.get("purchased_on"), warranty_until=d.get("warranty_until"), notes=d.get("notes") or "")
        elif action == "utility":
            ops.add_utility(account=me, household=h, view=view, kind=d.get("kind") or "", provider=d.get("provider") or "",
                            reference=d.get("reference") or "", next_reading_on=d.get("next_reading_on"),
                            assignee=_user(d.get("assignee")))
        elif action == "reading":
            ops.record_reading(account=me, household=h, view=view, utility=_one(UtilityAccount, d.get("id"), household=h),
                               read_on=d.get("date") or d.get("read_on"), value=d.get("value"), unit=d.get("unit") or "")
        elif action == "vehicle":
            keeper = h.members.filter(person__account__in=UserAccount.objects.filter(username=d.get("keeper") or ""), status__in=HouseholdMember.CURRENT).first()
            ops.add_vehicle(account=me, household=h, view=view, name=d.get("name"), kind=d.get("kind") or "car", keeper=keeper)
        elif action == "trip":
            ops.add_trip(account=me, household=h, view=view, vehicle=_one(HouseholdVehicle, d.get("id"), household=h),
                         when=d.get("when"), purpose=d.get("purpose") or "", driver=_user(d.get("driver")),
                         private_note=d.get("private_note") or "")
        elif action == "budget":
            ops.add_budget(account=me, household=h, view=view, name=d.get("name"), period_start=d.get("period_start"),
                           period_end=d.get("period_end"), planned_amount=d.get("planned_amount"),
                           currency=d.get("currency") or home_currency(), finance_entity_id=d.get("finance_entity_id"))
        else:
            raise ValidationPlatformError("Unknown action.")
        return Response(overview(h, view, me))



