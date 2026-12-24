"""D17 Stage 2: routines, staff, inventory, shopping, meals, repairs, visits."""

import datetime
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.departments.households import operations as ops
from apps.departments.households import services as hh
from apps.departments.households.models import RoutineOccurrence, ShoppingItem
from apps.departments.tasks.models import Task

from .test_households import _client, _grant, _member


@pytest.fixture
def house(family_group):
    admin = _member("admin", family_group)
    _grant(admin, family_group, hh.PERM_ADMIN)
    home = hh.create_household(account=admin, family_group=family_group, data={"name": "East Legon house", "category": "family_residence"})
    av = hh.view_of(hh.Ctx(admin, family_group), home)
    people = {"admin": admin}
    for name, occ in (("ama", "permanent_resident"), ("kofi", "permanent_resident"), ("nanny", "caregiver"), ("cook", "domestic_employee")):
        people[name] = _member(name, family_group)
        hh.add_member(account=admin, household=home, view=av, person=people[name].person, occupancy=occ)
    hh.grant_role(account=admin, household=home, view=av, grantee=people["ama"], role="coordinator",
                  powers=["organise_activities", "manage_supplies", "coordinate_staff", "report_maintenance", "manage_information"])
    hh.grant_role(account=admin, household=home, view=av, grantee=people["kofi"], role="financial_coordinator", powers=["approve_requests"])
    people["outsider"] = _member("cousin", family_group)
    return home, people


def V(people, name, fg, home):
    return hh.view_of(hh.Ctx(people[name], fg), home)


@pytest.mark.django_db
def test_routines_become_tasks_and_missed_ones_stay_visible(family_group, house):
    home, p = house
    with pytest.raises(PermissionDeniedError):
        ops.add_responsibility(account=p["kofi"], household=home, view=V(p, "kofi", family_group, home), name="x", frequency="daily",
                               next_due=timezone.localdate())
    with pytest.raises(ValidationPlatformError, match="household"):
        ops.add_responsibility(account=p["ama"], household=home, view=V(p, "ama", family_group, home), name="x", frequency="daily",
                               next_due=timezone.localdate(), assignee=p["outsider"])
    today = timezone.localdate()
    r = ops.add_responsibility(account=p["ama"], household=home, view=V(p, "ama", family_group, home), name="Sweep the compound",
                               frequency="daily", next_due=today - datetime.timedelta(days=1), assignee=p["nanny"], area="cleaning")
    out = ops.routines_daily(today=today)
    assert out["occurrences"] == 2 and out["missed"] == 1  # yesterday's was never done
    occ = RoutineOccurrence.objects.filter(responsibility=r).order_by("due_on")
    assert [o.status for o in occ] == ["missed", "open"]
    task = Task.objects.get(id=occ[1].task_id)
    assert task.assignee == p["nanny"] and task.originating_department == "D17"
    task.status = "completed"
    task.save()
    ops.routines_daily(today=today)
    occ[1].refresh_from_db()
    assert occ[1].status == "done"
    r.refresh_from_db()
    assert r.next_due == today + datetime.timedelta(days=1)
    ops.review_missed(account=p["ama"], household=home, view=V(p, "ama", family_group, home), occurrence=occ[0], note="Nanny was ill")


@pytest.mark.django_db
def test_staff_see_only_their_own_work(family_group, house):
    home, p = house
    av = V(p, "ama", family_group, home)
    ops.add_responsibility(account=p["ama"], household=home, view=av, name="Bath the children", frequency="daily",
                           next_due=timezone.localdate(), assignee=p["nanny"])
    ops.add_responsibility(account=p["ama"], household=home, view=av, name="Pay the utility bills", frequency="monthly",
                           next_due=timezone.localdate(), assignee=p["kofi"])
    nanny_member = home.members.get(person=p["nanny"].person)
    ops.set_staff_arrangement(account=p["ama"], household=home, view=av, member=nanny_member, role="nanny", schedule="Mon-Fri 7-5",
                              emergency_contact="Sister, 024…")
    with pytest.raises(ValidationPlatformError):
        ops.set_staff_arrangement(account=p["ama"], household=home, view=av, member=home.members.get(person=p["kofi"].person), role="cook")
    nv = V(p, "nanny", family_group, home)
    assert nv.level == "limited"
    from apps.departments.households.operations_views import overview

    o = overview(home, nv, p["nanny"])
    assert [r["name"] for r in o["responsibilities"]] == ["Bath the children"]
    assert len(o["staff"]) == 1 and o["staff"][0]["review_notes"] == []
    co = overview(home, V(p, "cook", family_group, home), p["cook"])
    assert co["staff"] == [] and co["responsibilities"] == []


@pytest.mark.django_db
def test_inventory_estimates_counts_low_stock_and_personal_items(family_group, house):
    home, p = house
    av = V(p, "ama", family_group, home)
    rice = ops.add_item(account=p["ama"], household=home, view=av, name="Rice", category="food", unit="kg", quantity=10, reorder_level=3)
    with pytest.raises(PermissionDeniedError):
        ops.add_item(account=p["kofi"], household=home, view=V(p, "kofi", family_group, home), name="Soap")
    ops.move_stock(account=p["cook"], household=home, view=V(p, "cook", family_group, home), item=rice, kind="use", quantity=4) \
        if ops.can_see_item(V(p, "cook", family_group, home), p["cook"], rice) else None
    rice = ops.move_stock(account=p["ama"], household=home, view=av, item=rice, kind="use", quantity=4)
    assert rice.quantity == Decimal("6.00") and rice.counted_quantity is None  # estimated, not verified
    rice = ops.move_stock(account=p["ama"], household=home, view=av, item=rice, kind="count", quantity=2.5)
    assert rice.counted_quantity == Decimal("2.50") and rice.quantity == Decimal("2.50") and rice.counted_by == p["ama"]
    auto = ShoppingItem.objects.get(item=rice)
    assert auto.automatic and auto.status == "requested"  # still needs approving (rule 13)
    rice = ops.move_stock(account=p["ama"], household=home, view=av, item=rice, kind="use", quantity=0.5)
    assert ShoppingItem.objects.filter(item=rice).count() == 1  # once
    with pytest.raises(ValidationPlatformError, match="why"):
        ops.move_stock(account=p["ama"], household=home, view=av, item=rice, kind="adjust", quantity=5)
    watch = ops.add_item(account=p["kofi"], household=home, view=V(p, "kofi", family_group, home), name="Kofi's watch", holding="personal")
    assert not ops.can_see_item(av, p["ama"], watch)  # household managers don't see personal belongings (rule 11)
    assert not ops.can_see_item(V(p, "admin", family_group, home), p["admin"], watch)
    with pytest.raises(PermissionDeniedError):
        ops.move_stock(account=p["ama"], household=home, view=av, item=watch, kind="use", quantity=1)


@pytest.mark.django_db
def test_shopping_needs_someone_else_to_approve_and_updates_stock(family_group, house):
    home, p = house
    av, kv = V(p, "ama", family_group, home), V(p, "kofi", family_group, home)
    oil = ops.add_item(account=p["ama"], household=home, view=av, name="Cooking oil", unit="litre", quantity=1)
    s = ops.add_shopping(account=p["ama"], household=home, view=av, name="Cooking oil", quantity=3, item_id=str(oil.id), estimated_cost=90)
    with pytest.raises(PermissionDeniedError):
        ops.decide_shopping(account=p["ama"], household=home, view=av, entry=s, approve=True)  # no approve power
    with pytest.raises(PermissionDeniedError):
        ops.add_shopping(account=p["nanny"], household=home, view=V(p, "nanny", family_group, home), name="x")
    k_own = ops.add_shopping(account=p["kofi"], household=home, view=kv, name="Batteries")
    with pytest.raises(PermissionDeniedError, match="other than"):
        ops.decide_shopping(account=p["kofi"], household=home, view=kv, entry=k_own, approve=True)
    ops.decide_shopping(account=p["kofi"], household=home, view=kv, entry=s, approve=True, shopper=p["cook"])
    assert s.status == "approved" and Task.objects.get(id=s.task_id).assignee == p["cook"]
    ops.mark_bought(account=p["cook"], household=home, view=V(p, "cook", family_group, home), entry=s, actual_cost=85, receipt_reference="R-1")
    oil.refresh_from_db()
    assert oil.quantity == Decimal("4.00") and s.status == "purchased"


@pytest.mark.django_db
def test_dietary_notes_are_shared_only_as_needed(family_group, house):
    home, p = house
    av = V(p, "ama", family_group, home)
    ops.add_dietary_note(account=p["kofi"], household=home, view=V(p, "kofi", family_group, home), kind="allergy", text="Peanuts",
                         share_with_cooks=True)
    ops.add_dietary_note(account=p["kofi"], household=home, view=V(p, "kofi", family_group, home), kind="medical", text="Low-salt diet")
    ops.add_dietary_note(account=p["kofi"], household=home, view=V(p, "kofi", family_group, home), kind="religious", text="No pork")
    with pytest.raises(PermissionDeniedError):
        ops.add_dietary_note(account=p["nanny"], household=home, view=V(p, "nanny", family_group, home), kind="allergy", text="x",
                             person=p["kofi"].person)
    cv = V(p, "cook", family_group, home)
    assert ops.visible_dietary_notes(cv, p["cook"], home) == []  # not cooking anything yet
    ops.plan_meal(account=p["ama"], household=home, view=av, date=timezone.localdate(), slot="dinner", dish="Jollof", cook=p["cook"],
                  alternatives="Plain rice for the children")
    seen = {n.text for n in ops.visible_dietary_notes(cv, p["cook"], home)}
    assert seen == {"Peanuts", "No pork"}  # the medical note wasn't shared
    nanny = {n.text for n in ops.visible_dietary_notes(V(p, "nanny", family_group, home), p["nanny"], home)}
    assert nanny == set()
    assert {n.text for n in ops.visible_dietary_notes(av, p["ama"], home)} == {"Peanuts", "Low-salt diet", "No pork"}


@pytest.mark.django_db
def test_repairs_escalate_to_property_without_a_second_record(family_group, house):
    home, p = house
    from apps.departments.properties import services as ps
    from apps.departments.properties.models import MaintenanceRequest

    r = ops.report_request(account=p["nanny"], household=home, view=V(p, "nanny", family_group, home), description="Ceiling leaking",
                           location="Children's room", urgency="urgent")
    av = V(p, "ama", family_group, home)
    with pytest.raises(ValidationPlatformError, match="property"):
        ops.escalate_to_property(account=p["ama"], household=home, view=av, request=r)
    _grant(p["admin"], family_group, ps.PERM_ADMIN)
    prop = ps.propose_property(account=p["kofi"], family_group=family_group, name="East Legon House")
    ps.review_registration(account=p["admin"], prop=prop, decision="approve")
    hh.link_property(account=p["admin"], household=home, view=V(p, "admin", family_group, home), property_id=str(prop.id),
                     basis="family_owned", is_primary=True)
    ops.escalate_to_property(account=p["ama"], household=home, view=av, request=r, category="roofing")
    pr = MaintenanceRequest.objects.get(id=r.property_request_id)
    assert r.status == "escalated" and pr.category == "roofing" and pr.priority == "urgent" and "Ceiling leaking" in pr.description
    assert ops.property_status(r) == "Reported"
    with pytest.raises(ValidationPlatformError, match="(?i)property management"):
        ops.update_request(account=p["ama"], household=home, view=av, request=r, status="resolved", note="fixed")


@pytest.mark.django_db
def test_visits_tell_staff_only_what_to_prepare(family_group, house):
    home, p = house
    kv = V(p, "kofi", family_group, home)
    with pytest.raises(PermissionDeniedError):
        ops.plan_visit(account=p["nanny"], household=home, view=V(p, "nanny", family_group, home), guest_name="x", arrives_on=timezone.localdate())
    v = ops.plan_visit(account=p["kofi"], household=home, view=kv, guest_name="Uncle Kwame", arrives_on=timezone.localdate(),
                       leaves_on=timezone.localdate() + datetime.timedelta(days=3), requirements="Diabetic; needs ground-floor room",
                       staff_preparation="Prepare the guest room")
    from apps.departments.households.operations_views import overview

    staff_view = overview(home, V(p, "cook", family_group, home), p["cook"])["visits"]
    assert staff_view == [{"id": str(v.id), "guest_name": "Uncle Kwame", "arrives_on": v.arrives_on, "leaves_on": v.leaves_on,
                           "accommodation": "", "staff_preparation": "Prepare the guest room"}]  # no health details
    with pytest.raises(PermissionDeniedError):
        ops.visit_status(account=p["cook"], household=home, view=V(p, "cook", family_group, home), visit=v, status="arrived")
    ops.visit_status(account=p["kofi"], household=home, view=kv, visit=v, status="arrived")


@pytest.mark.django_db
def test_api(family_group, house):
    home, _ = house
    ama = _client("ama", family_group)
    body = ama.post(f"/api/v1/households/{home.id}/operations/item/", {"name": "Sugar", "quantity": "2", "reorder_level": "1"}, format="json").json()
    assert body["inventory"][0]["name"] == "Sugar"
    sid = body["inventory"][0]["id"]
    res = ama.post(f"/api/v1/households/{home.id}/operations/stock/", {"id": sid, "kind": "use", "quantity": "1.5"}, format="json")
    assert res.status_code == 200, res.content
    body = res.json()
    assert body["inventory"][0]["low"] is True and body["shopping"][0]["automatic"] is True
    cousin = _client("cousin", family_group)
    assert cousin.get(f"/api/v1/households/{home.id}/operations/").status_code == 403
    nanny = _client("nanny", family_group).get(f"/api/v1/households/{home.id}/operations/").json()
    assert nanny["inventory"] == [] and nanny["shopping"] == [] and nanny["level"] == "limited"
    assert ama.post(f"/api/v1/households/{home.id}/operations/stock/", {"id": "not-a-uuid", "kind": "use", "quantity": "1"},
                    format="json").status_code == 403
