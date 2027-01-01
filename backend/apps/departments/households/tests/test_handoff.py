"""Household work that must reach someone: lost work, leavers, repairs that reach nobody, finished work that stays open."""

import datetime
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.departments.households import handoff
from apps.departments.households import operations as ops
from apps.departments.households import repairs
from apps.departments.households import services as hh
from apps.departments.households.models import HouseholdRequest, HouseholdRole, Responsibility, ShoppingItem
from apps.departments.households.presenters import overview
from apps.departments.tasks.models import Task
from apps.platform.common.exceptions import PermissionDeniedError
from apps.platform.notifications.models import Notification
from apps.platform.notifications.services import restricted_ids

from .test_households import _grant, _member
from .test_operations import V, house  # noqa: F401  (the fixture)


def _console(family_group):
    from apps.platform.identity.models import Person, UserAccount

    person = Person.objects.create(legal_name="Console", date_of_birth=datetime.date(1970, 1, 1))
    return UserAccount.objects.create_user(username="console", password="x", person=person, is_staff=True, is_console_holder=True)


def _said(account, text):
    return Notification.objects.filter(recipient=account, title__icontains=text).exists()


@pytest.mark.django_db
def test_a_task_is_made_by_a_coordinator_when_the_creator_left_and_a_coordinator_is_told_when_none_can_be(family_group, house):
    home, p = house
    ama = V(p, "ama", family_group, home)
    r = ops.add_responsibility(account=p["kofi"], household=home, view=V(p, "ama", family_group, home), name="Water the garden",
                               frequency="daily", next_due=timezone.localdate(), assignee=p["nanny"])
    Responsibility.objects.filter(id=r.id).update(created_by=p["kofi"])
    # Kofi leaves the family: the routine's creator is gone, yet the task is still made.
    from apps.departments.families.models import FamilyMembership
    FamilyMembership.objects.filter(person=p["kofi"].person).update(status="inactive")
    out = ops.routines_daily(today=timezone.localdate())
    assert out["occurrences"] == 1
    task = Task.objects.get(title__startswith="Water the garden")
    assert task.assignee == p["nanny"] and task.created_by != p["kofi"]
    # The assignee is gone too: the task waits unassigned and a coordinator is told.
    r.refresh_from_db()
    FamilyMembership.objects.filter(person=p["nanny"].person).update(status="inactive")
    made = handoff.make_task(p["kofi"], home, p["nanny"], "Sweep the yard")
    assert made and Task.objects.get(id=made).assignee is None
    assert _said(p["ama"], "Nobody can do this")
    assert ama.can("organise_activities")


@pytest.mark.django_db
def test_archived_households_stop_generating_work(family_group, house):
    home, p = house
    ops.add_responsibility(account=p["ama"], household=home, view=V(p, "ama", family_group, home), name="Sweep", frequency="daily",
                           next_due=timezone.localdate(), assignee=p["nanny"])
    home.status = "archived"
    home.save()
    assert ops.routines_daily(today=timezone.localdate())["occurrences"] == 0
    assert Task.objects.filter(title__startswith="Sweep").count() == 0


@pytest.mark.django_db
def test_leaving_a_household_ends_roles_and_returns_work(family_group, house):
    home, p = house
    av = V(p, "ama", family_group, home)
    ops.add_responsibility(account=p["ama"], household=home, view=av, name="Cook supper", frequency="daily",
                           next_due=timezone.localdate(), assignee=p["nanny"])
    ops.routines_daily(today=timezone.localdate())
    task = Task.objects.get(title__startswith="Cook supper")
    assert task.assignee == p["nanny"]
    # The nanny holds a role as well.
    hh.grant_role(account=p["admin"], household=home, view=hh.view_of(hh.Ctx(p["admin"], family_group), home), grantee=p["nanny"],
                  role="custom", title="Helper", powers=["organise_activities"])
    member = home.members.get(person=p["nanny"].person)
    hh.change_member_status(account=p["admin"], household=home, view=hh.view_of(hh.Ctx(p["admin"], family_group), home), member=member,
                            status="ended", reason="Moved away")
    task.refresh_from_db()
    assert task.assignee is None and task.status == "awaiting_assignment"
    assert Responsibility.objects.get(name="Cook supper").assignee is None
    assert not HouseholdRole.objects.filter(account=p["nanny"], revoked_at__isnull=True).exists()
    assert hh.view_of(hh.Ctx(p["nanny"], family_group), home).level is None
    assert _said(p["ama"], "no longer in")


@pytest.mark.django_db
def test_leaving_the_family_has_the_same_effect(family_group, house):
    from apps.departments.families.models import FamilyMembership
    from apps.departments.families.services import move_membership

    home, p = house
    ops.add_responsibility(account=p["ama"], household=home, view=V(p, "ama", family_group, home), name="Do the washing", frequency="daily",
                           next_due=timezone.localdate(), assignee=p["cook"])
    ops.routines_daily(today=timezone.localdate())
    m = FamilyMembership.objects.get(family_group=family_group, person=p["ama"].person)
    move_membership(account=p["admin"], fg=family_group, membership=m, status="inactive", reason="Moved abroad for good")
    assert not HouseholdRole.objects.filter(account=p["ama"], revoked_at__isnull=True).exists()
    assert home.members.get(person=p["ama"].person).status == "ended"
    # Her roles no longer count when the household looks for its coordinators.
    assert p["ama"] not in handoff.organisers(home)


@pytest.mark.django_db
def test_bought_and_cleaned_close_their_task_and_readings_come_back_each_period(family_group, house):
    home, p = house
    av, kv = V(p, "ama", family_group, home), V(p, "kofi", family_group, home)
    s = ops.add_shopping(account=p["ama"], household=home, view=av, name="Rice", quantity=2)
    s = ops.decide_shopping(account=p["kofi"], household=home, view=kv, entry=s, approve=True, shopper=p["cook"])
    task = Task.objects.get(id=s.task_id)
    assert Notification.objects.filter(recipient=p["cook"]).filter(title__icontains="Rice").count() == 1  # one notice, not two
    ops.mark_bought(account=p["cook"], household=home, view=V(p, "cook", family_group, home), entry=s)
    task.refresh_from_db()
    assert task.status == "completed"

    today = timezone.localdate()
    lst = ops.add_checklist(account=p["ama"], household=home, view=av, name="Kitchen", tasks=["Wipe"])
    occ = ops.generate_cleaning_occurrence(account=p["ama"], household=home, view=av, checklist=lst, due_on=today, assignee=p["cook"])
    ops.complete_cleaning(account=p["cook"], household=home, view=V(p, "cook", family_group, home), occurrence=occ)
    assert Task.objects.get(id=occ.task_id).status == "completed"

    util = ops.add_utility(account=p["ama"], household=home, view=av, kind="water", provider="GWCL", reference="123", next_reading_on=today,
                           assignee=p["cook"])
    first = util.task_id
    assert first
    ops.record_reading(account=p["cook"], household=home, view=V(p, "cook", family_group, home), utility=util, read_on=today, value="5", unit="m3")
    util.refresh_from_db()
    assert Task.objects.get(id=first).status == "completed" and util.task_id is None and util.next_reading_on > today
    assert ops.utility_reading_tasks(today=util.next_reading_on)["reading_tasks"] == 1
    util.refresh_from_db()
    assert util.task_id and util.task_id != first


@pytest.mark.django_db
def test_a_one_adult_home_approves_its_own_shopping(family_group):
    admin = _member("solo", family_group)
    _grant(admin, family_group, hh.PERM_ADMIN)
    home = hh.create_household(account=admin, family_group=family_group, data={"name": "Flat", "category": "family_residence"})
    view = hh.view_of(hh.Ctx(admin, family_group), home)
    s = ops.add_shopping(account=admin, household=home, view=view, name="Milk")
    assert s.status == ShoppingItem.Status.APPROVED and s.approved_by == admin
    # With another approver around, it still waits for them.
    other = _member("other", family_group)
    _grant(other, family_group, hh.PERM_ADMIN)
    s2 = ops.add_shopping(account=admin, household=home, view=view, name="Eggs")
    assert s2.status == ShoppingItem.Status.REQUESTED
    with pytest.raises(Exception):
        ops.decide_shopping(account=admin, household=home, view=view, entry=s2, approve=True)


@pytest.mark.django_db
def test_repairs_reach_someone_pass_on_without_opening_the_property_and_report_back(family_group, house):
    from apps.departments.properties.models import MaintenanceRequest, Property

    home, p = house
    nanny_view = V(p, "nanny", family_group, home)
    # Ama is only a coordinator now (no repairs power): she is still told.
    HouseholdRole.objects.filter(account=p["ama"]).update(powers=["organise_activities"])
    ops.report_request(account=p["nanny"], household=home, view=nanny_view, description="Tap leaks", location="Kitchen")
    assert _said(p["ama"], "Repair reported")
    # No coordinator at all: the console hears.
    console = _console(family_group)
    HouseholdRole.objects.filter(household=home).update(revoked_at=timezone.now())
    ops.report_request(account=p["nanny"], household=home, view=nanny_view, description="Door sticks", location="Hall")
    assert _said(console, "Repair reported")

    # A coordinator passes one on. The property stays closed to her, the nanny stays the reporter.
    HouseholdRole.objects.create(household=home, account=p["ama"], role="coordinator", powers=["report_maintenance", "organise_activities"],
                                 granted_by=p["admin"])
    prop = Property.objects.create(family_group=family_group, name="East Legon house", review_status="approved", status="active")
    hh.link_property(account=p["admin"], household=home, view=hh.view_of(hh.Ctx(p["admin"], family_group), home), property_id=prop.id,
                     basis="rented", is_primary=True)
    req = HouseholdRequest.objects.get(description="Tap leaks")
    ama_view = V(p, "ama", family_group, home)
    ops.escalate_to_property(account=p["ama"], household=home, view=ama_view, request=req, category="plumbing")
    req.refresh_from_db()
    pr = MaintenanceRequest.objects.get(id=req.property_request_id)
    assert pr.reported_by == p["nanny"] and req.status == "escalated"
    row = next(r for r in overview(home, nanny_view, p["nanny"])["requests"] if r["id"] == str(req.id))
    assert row["passed_on"] and row["progress"] == "open" and not row["can_say_not_fixed"]

    # Done in property maintenance: shown as resolved (read, not copied), the reporter is told once and may say it is not fixed.
    MaintenanceRequest.objects.filter(id=pr.id).update(status="verified")
    pr.refresh_from_db()
    assert repairs.maintenance_closed(pr) == 1 and repairs.maintenance_closed(pr) == 0
    assert _said(p["nanny"], "dealt with")
    row = next(r for r in overview(home, nanny_view, p["nanny"])["requests"] if r["id"] == str(req.id))
    assert row["status"] == "resolved" and row["can_say_not_fixed"] and HouseholdRequest.objects.get(id=req.id).status == "escalated"
    with pytest.raises(PermissionDeniedError):
        repairs.say_not_fixed(account=p["ama"], household=home, request=req)
    repairs.say_not_fixed(account=p["nanny"], household=home, request=req, note="Still dripping")
    assert _said(p["ama"], "Not fixed")
    row = next(r for r in overview(home, nanny_view, p["nanny"])["requests"] if r["id"] == str(req.id))
    pr.refresh_from_db()
    assert pr.status == "in_progress" and row["progress"] == "open" and not row["can_say_not_fixed"], "the repair is really open again"


@pytest.mark.django_db
def test_warranty_notice_is_not_restricted_for_a_coordinator(family_group, house):
    home, p = house
    today = timezone.localdate()
    ops.add_appliance(account=p["ama"], household=home, view=V(p, "ama", family_group, home), name="Fridge",
                      warranty_until=today + datetime.timedelta(days=5))
    ops.warranty_reminders(today=today)
    note = Notification.objects.get(recipient=p["ama"], title__icontains="Warranty")
    assert note.id not in restricted_ids([note], account=p["ama"])


@pytest.mark.django_db
def test_reviewers_include_the_console_and_leave_out_ended_roles(family_group):
    from apps.platform.authn import recovery
    from apps.platform.authz.models import RoleAssignment

    officer = _member("officer", family_group)
    _grant(officer, family_group, recovery.PERM_ASSIST)
    console = _console(family_group)
    assert {a.id for a in recovery.officers(family_group)} == {officer.id, console.id}
    assert {a.id for a in recovery.officers(family_group, exclude=[console])} == {officer.id}
    RoleAssignment.objects.filter(account=officer).update(is_archived=True)
    assert [a.id for a in recovery.officers(family_group)] == [console.id]


@pytest.mark.django_db
def test_a_recorded_death_gives_household_work_back_and_a_corrected_one_brings_them_home(family_group, house):
    from apps.departments.families import life_status
    from apps.departments.households.models import HouseholdMember

    home, p = house
    nanny = p["nanny"]
    member = HouseholdMember.objects.filter(household=home, person=nanny.person, status__in=HouseholdMember.CURRENT).first()
    assert member is not None
    HouseholdRole.objects.create(household=home, account=nanny, role="coordinator", powers=["organise_activities"], granted_by=p["admin"])
    row = life_status.report(account=p["admin"], family_group=family_group, person=nanny.person, kind="deceased", details="Passed away")
    life_status.confirm(account=p["kofi"], row=row)
    member.refresh_from_db()
    assert member.status == HouseholdMember.Status.ENDED and member.end_reason == handoff.DIED
    assert not HouseholdRole.objects.filter(account=nanny, revoked_at__isnull=True).exists()
    assert _said(p["ama"], "no longer in")

    life_status._apply(life_status.LifeStatusReport(family_group=family_group, person=nanny.person, kind="alive", reported_by=p["admin"]), p["ama"], "person")
    member.refresh_from_db()
    assert member.status == HouseholdMember.Status.ACTIVE and _said(p["ama"], "is back in")


@pytest.mark.django_db
def test_a_household_reporter_is_told_once_and_never_sent_to_the_property(family_group, house):
    from apps.departments.properties import services as props
    from apps.departments.properties.models import MaintenanceRequest, Property

    home, p = house
    ops.report_request(account=p["nanny"], household=home, view=V(p, "nanny", family_group, home), description="Tap leaks", location="Kitchen")
    prop = Property.objects.create(family_group=family_group, name="East Legon house", review_status="approved", status="active")
    fix = MaintenanceRequest.objects.create(property=prop, description="Tap leaks", status="verified", reported_by=p["nanny"])
    HouseholdRequest.objects.filter(description="Tap leaks").update(property_request_id=fix.id, status="escalated")
    props._tell_reporter(fix, prop, p["admin"], "complete")
    props._tell_reporter(fix, prop, p["admin"], "verify")
    mine = Notification.objects.filter(recipient=p["nanny"])
    assert mine.filter(title__icontains="dealt with").count() == 1
    assert not mine.filter(title__icontains="East Legon").exists()
