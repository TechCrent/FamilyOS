"""D17 Stage 3: cleaning checklists, appliances, utilities, transport, budgets.

Budgets point at D07. They do not post journals or read anyone's transactions.
"""

import datetime
import json
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.departments.finance.models import ExpenseClaim, Transaction
from apps.departments.households import operations as ops
from apps.departments.households import services as hh
from apps.departments.households.models import CleaningOccurrence, UtilityReading
from apps.departments.households.operations_views import overview
from apps.platform.notifications.models import Notification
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


def _dump(payload) -> str:
    return json.dumps(payload, default=str)


@pytest.mark.django_db
def test_missed_checklist_is_kept(family_group, house):
    home, p = house
    av = V(p, "ama", family_group, home)
    with pytest.raises(PermissionDeniedError):
        ops.add_checklist(account=p["kofi"], household=home, view=V(p, "kofi", family_group, home), name="x", tasks=["x"])
    checklist = ops.add_checklist(account=p["ama"], household=home, view=av, name="Saturday clean", tasks=["Mop the hall", "Empty the bins"])
    yesterday = timezone.localdate() - datetime.timedelta(days=1)
    occ = ops.generate_cleaning_occurrence(account=p["ama"], household=home, view=av, checklist=checklist, due_on=yesterday, assignee=p["nanny"])
    assert occ.status == "pending"
    task = Task.objects.get(id=occ.task_id)
    assert task.assignee == p["nanny"] and task.originating_department == "D17"
    assert "Mop the hall" in task.description
    ops.checklists_daily(today=timezone.localdate())
    occ.refresh_from_db()
    assert occ.status == "missed"
    assert CleaningOccurrence.objects.filter(id=occ.id).count() == 1
    with pytest.raises(ValidationPlatformError, match="stays on record"):
        ops.complete_cleaning(account=p["ama"], household=home, view=av, occurrence=occ)
    occ.refresh_from_db()
    assert occ.status == "missed"
    nanny = overview(home, V(p, "nanny", family_group, home), p["nanny"])
    assert [row["status"] for row in nanny["cleaning_occurrences"]] == ["missed"]
    cook = overview(home, V(p, "cook", family_group, home), p["cook"])
    assert cook["cleaning_occurrences"] == []


@pytest.mark.django_db
def test_staff_and_guests_cannot_see_utility_references(family_group, house):
    home, p = house
    av = V(p, "ama", family_group, home)
    guest = _member("visitor", family_group)
    hh.add_member(account=p["admin"], household=home, view=V(p, "admin", family_group, home), person=guest.person, occupancy="guest")
    ref = "ACC-44521"
    with pytest.raises(ValidationPlatformError, match="password"):
        ops.add_utility(account=p["ama"], household=home, view=av, kind="electricity", provider="GridCo", reference="password=hunter2")
    today = timezone.localdate()
    util = ops.add_utility(account=p["ama"], household=home, view=av, kind="electricity", provider="GridCo", reference=ref,
                           next_reading_on=today, assignee=p["nanny"])
    task = Task.objects.get(id=util.task_id)
    assert ref not in task.title and ref not in task.description
    nanny = overview(home, V(p, "nanny", family_group, home), p["nanny"])
    guest_view = overview(home, hh.view_of(hh.Ctx(guest, family_group), home), guest)
    cook = overview(home, V(p, "cook", family_group, home), p["cook"])
    ama = overview(home, av, p["ama"])
    for body in (nanny, guest_view, cook):
        assert ref not in _dump(body)
        assert body["utilities"] == []
        assert "GridCo" not in _dump(body)
    assert nanny["readings_due"] == [{"id": str(util.id), "kind": "electricity", "due_on": today, "task_id": str(util.task_id)}]
    assert "reference" not in nanny["readings_due"][0] and "provider" not in nanny["readings_due"][0]
    assert guest_view["readings_due"] == [] and cook["readings_due"] == []
    assert ref in _dump(ama["utilities"])
    old = today - datetime.timedelta(days=60)  # earlier readings, so this period's task is still open for the nanny
    ops.record_reading(account=p["ama"], household=home, view=av, utility=util, read_on=old, value="10", unit="kWh")
    ops.record_reading(account=p["nanny"], household=home, view=V(p, "nanny", family_group, home), utility=util, read_on=old, value="12", unit="kWh")
    assert list(UtilityReading.objects.filter(account=util).order_by("created_at").values_list("value", flat=True)) == [Decimal("10.00"), Decimal("12.00")]
    with pytest.raises(PermissionDeniedError):
        ops.record_reading(account=p["cook"], household=home, view=V(p, "cook", family_group, home), utility=util,
                           read_on=today, value="1", unit="kWh")
    client = _client("nanny", family_group)
    res = client.get(f"/api/v1/households/{home.id}/operations/")
    assert res.status_code == 200 and ref.encode() not in res.content
    posted = client.post(f"/api/v1/households/{home.id}/operations/reading/",
                         {"id": str(util.id), "date": today.isoformat(), "value": "13", "unit": "kWh"}, format="json")
    assert posted.status_code == 200 and ref.encode() not in posted.content
    assert _client("cook", family_group).post(
        f"/api/v1/households/{home.id}/operations/reading/",
        {"id": str(util.id), "date": today.isoformat(), "value": "1", "unit": "kWh"}, format="json",
    ).status_code == 403


@pytest.mark.django_db
def test_warranty_reminder_is_not_a_claim(family_group, house):
    home, p = house
    av = V(p, "ama", family_group, home)
    today = timezone.localdate()
    with pytest.raises(ValidationPlatformError, match="password"):
        ops.add_appliance(account=p["ama"], household=home, view=av, name="Safe", notes="panel password=hunter2")
    item = ops.add_appliance(account=p["ama"], household=home, view=av, name="Fridge", location="Kitchen",
                             warranty_until=today + datetime.timedelta(days=10), notes="Bought from the shop on the corner")
    far = ops.add_appliance(account=p["ama"], household=home, view=av, name="Pump", warranty_until=today + datetime.timedelta(days=40))
    before_tx, before_claims = Transaction.objects.count(), ExpenseClaim.objects.count()
    assert ops.warranty_reminders(today=today) == {"warranty_reminders": 1}
    item.refresh_from_db()
    far.refresh_from_db()
    assert item.warranty_reminded and not far.warranty_reminded
    note = Notification.objects.get(source_object_type="Household", source_object_id=str(home.id), department="D17", metadata__reminder="warranty")
    assert note.recipient == p["ama"]
    assert note.metadata["appliance_id"] == str(item.id)
    assert "not proof of a warranty claim" in note.body
    assert note.metadata["is_claim"] is False
    assert Transaction.objects.count() == before_tx and ExpenseClaim.objects.count() == before_claims
    ops.warranty_reminders(today=today)
    assert Notification.objects.filter(metadata__appliance_id=str(item.id)).count() == 1
    shown = overview(home, av, p["ama"])["appliances"]
    assert {row["name"]: row["warranty_is_claim"] for row in shown} == {"Fridge": False, "Pump": False}
    assert overview(home, V(p, "nanny", family_group, home), p["nanny"])["appliances"] == []


@pytest.mark.django_db
def test_trip_private_note_hidden_from_regular_occupant(family_group, house):
    home, p = house
    av = V(p, "ama", family_group, home)
    keeper = home.members.get(person=p["ama"].person)
    vehicle = ops.add_vehicle(account=p["ama"], household=home, view=av, name="School car", kind="car", keeper=keeper)
    secret = "Taking Ama's mother; she asked this stay private"
    ops.add_trip(account=p["ama"], household=home, view=av, vehicle=vehicle, when=timezone.now(), purpose="School run",
                 driver=p["kofi"], private_note=secret)
    kofi = overview(home, V(p, "kofi", family_group, home), p["kofi"])
    assert kofi["vehicles"][0]["name"] == "School car"
    assert kofi["trips"][0]["purpose"] == "School run"
    assert kofi["trips"][0]["private_note"] is None
    assert secret not in _dump(kofi)
    assert "latitude" not in kofi["trips"][0] and "destination" not in kofi["trips"][0]
    assert secret in overview(home, av, p["ama"])["trips"][0]["private_note"]
    assert secret in overview(home, V(p, "admin", family_group, home), p["admin"])["trips"][0]["private_note"]
    nanny = overview(home, V(p, "nanny", family_group, home), p["nanny"])
    assert nanny["trips"] == [] and secret not in _dump(nanny)


@pytest.mark.django_db
def test_budget_does_not_create_a_finance_transaction(family_group, house):
    home, p = house
    today = timezone.localdate()
    end = today + datetime.timedelta(days=30)
    kv = V(p, "kofi", family_group, home)
    with pytest.raises(PermissionDeniedError):
        ops.add_budget(account=p["ama"], household=home, view=V(p, "ama", family_group, home), name="Food",
                       period_start=today, period_end=end, planned_amount="500")
    before = Transaction.objects.count()
    budget = ops.add_budget(account=p["kofi"], household=home, view=kv, name="Food", period_start=today, period_end=end,
                            planned_amount="500")
    assert Transaction.objects.count() == before
    assert budget.finance_entity_id == "" and budget.currency == "GHS"
    row = overview(home, kv, p["kofi"])["budgets"][0]
    assert row["planned_amount"] == "500.00" and row["figures"] == "figures live in Finance" and "spent" not in row
    assert overview(home, V(p, "nanny", family_group, home), p["nanny"])["budgets"] == []
    from apps.departments.finance.services import create_financial_entity

    entity = create_financial_entity(account=p["kofi"], family_group=family_group, name="Kofi", entity_type="person")
    after_entity = Transaction.objects.count()
    linked = ops.add_budget(account=p["kofi"], household=home, view=kv, name="Utilities plan", period_start=today, period_end=end,
                            planned_amount="200", finance_entity_id=str(entity.id))
    assert linked.finance_entity_id == str(entity.id)
    assert Transaction.objects.count() == after_entity
    with pytest.raises(PermissionDeniedError, match="can't view"):
        ops.add_budget(account=p["admin"], household=home, view=V(p, "admin", family_group, home), name="Not yours",
                       period_start=today, period_end=end, planned_amount="1", finance_entity_id=str(entity.id))
    assert Transaction.objects.count() == after_entity


@pytest.mark.django_db
def test_cross_household_isolation(family_group, house):
    home, p = house
    other = hh.create_household(account=p["admin"], family_group=family_group, data={"name": "Kumasi house", "category": "individual"})
    ov = hh.view_of(hh.Ctx(p["admin"], family_group), other)
    ref = "OTHER-77"
    util = ops.add_utility(account=p["admin"], household=other, view=ov, kind="water", provider="GWCL", reference=ref)
    checklist = ops.add_checklist(account=p["admin"], household=other, view=ov, name="Deep clean", tasks=["Windows"])
    home_body = overview(home, V(p, "admin", family_group, home), p["admin"])
    assert ref not in _dump(home_body)
    assert all(row["name"] != "Deep clean" for row in home_body["checklists"])
    with pytest.raises(PermissionDeniedError):
        ops.resolve(p["ama"], other.id, family_group)
    with pytest.raises(PermissionDeniedError):
        ops.record_reading(account=p["admin"], household=home, view=V(p, "admin", family_group, home), utility=util,
                           read_on=timezone.localdate(), value="1", unit="m3")
    with pytest.raises(PermissionDeniedError):
        ops.generate_cleaning_occurrence(account=p["admin"], household=home, view=V(p, "admin", family_group, home),
                                        checklist=checklist, due_on=timezone.localdate(), assignee=p["ama"])


@pytest.mark.django_db
def test_personal_belongings_remain_owner_only(family_group, house):
    home, p = house
    watch = ops.add_item(account=p["kofi"], household=home, view=V(p, "kofi", family_group, home), name="Kofi's watch", holding="personal")
    ama = overview(home, V(p, "ama", family_group, home), p["ama"])
    admin = overview(home, V(p, "admin", family_group, home), p["admin"])
    assert all(item["name"] != "Kofi's watch" for item in ama["inventory"])
    assert all(item["name"] != "Kofi's watch" for item in admin["inventory"])
    assert not ops.can_see_item(V(p, "ama", family_group, home), p["ama"], watch)
    assert not ops.can_see_item(V(p, "admin", family_group, home), p["admin"], watch)
    assert ops.can_see_item(V(p, "kofi", family_group, home), p["kofi"], watch)
    assert any(item["name"] == "Kofi's watch" for item in overview(home, V(p, "kofi", family_group, home), p["kofi"])["inventory"])
