"""D05 Stage 1: registration, access, interests, tenancy, maintenance."""

import datetime
from decimal import Decimal

import pytest
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.departments.properties import services as ps
from apps.departments.properties.models import MaintenanceRequest, PropertyEvent, RentCharge
from apps.departments.tasks.models import Task

PASSWORD = "CorrectHorseBattery1!"


def _member(username, family_group):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1980, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _grant(account, family_group, *codes):
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    role = Role.objects.create(family_group=family_group, code=f"r-{account.username}-{codes[0]}", name="r", department="D05")
    for code in codes:
        role.permissions.add(Permission.objects.get_or_create(code=code, defaults={"name": code, "department": "D05"})[0])
    RoleAssignment.objects.create(account=account, family_group=family_group, role=role)


def _client(username, family_group):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(request=request, username=username, password=PASSWORD,
                                   device_fingerprint=f"{username}-d", family_group_id=str(family_group.id))
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


@pytest.fixture
def ppl(family_group):
    people = {n: _member(n, family_group) for n in ("ama", "kofi", "esi", "yaw", "admin", "verifier")}
    _grant(people["admin"], family_group, ps.PERM_ADMIN)
    _grant(people["verifier"], family_group, ps.PERM_VERIFY)
    return people


def _family_house(ppl, family_group, **kw):
    prop = ps.propose_property(account=ppl["kofi"], family_group=family_group, name="East Legon House", city="Accra", **kw)
    if prop.review_status != "approved":  # a private property needs no review
        ps.review_registration(account=ppl["admin"], prop=prop, decision="approve")
    return prop


@pytest.mark.django_db
def test_registration_is_reviewed_by_someone_else_and_duplicates_are_caught(family_group, ppl):
    prop = ps.propose_property(account=ppl["kofi"], family_group=family_group, name="East Legon House", city="Accra",
                               title_reference="GA-123")
    assert prop.status == "proposed" and prop.review_status == "pending"
    assert "basic" not in ps.actions_for(ppl["ama"], prop)  # not visible to the family until approved
    with pytest.raises(ValidationPlatformError) as dup:
        ps.propose_property(account=ppl["ama"], family_group=family_group, name="east legon house", city="accra")
    assert dup.value.code == "possible_duplicate"
    with pytest.raises(ValidationPlatformError):
        ps.propose_property(account=ppl["ama"], family_group=family_group, name="Other", title_reference="ga-123")
    ps.propose_property(account=ppl["ama"], family_group=family_group, name="East Legon House", city="Accra", confirm_duplicate=True)
    _grant(ppl["kofi"], family_group, ps.PERM_ADMIN)
    with pytest.raises(PermissionDeniedError, match="other than"):
        ps.review_registration(account=ppl["kofi"], prop=prop, decision="approve")
    with pytest.raises(ValidationPlatformError, match="why"):
        ps.review_registration(account=ppl["verifier"], prop=prop, decision="needs_information")
    ps.review_registration(account=ppl["verifier"], prop=prop, decision="needs_information", note="Add the site plan")
    ps.resubmit(account=ppl["kofi"], prop=prop, note="Site plan uploaded")
    if prop.review_status != "approved":  # a private property needs no review
        ps.review_registration(account=ppl["verifier"], prop=prop, decision="approve")
    assert prop.status == "active" and ps.actions_for(ppl["ama"], prop) == {"basic"}
    actions = list(PropertyEvent.objects.filter(property=prop).values_list("action", flat=True))
    assert actions == ["proposed", "registration_needs_information", "resubmitted", "registration_approve"]


@pytest.mark.django_db
def test_individual_property_is_private_to_its_owner_and_grantees(family_group, ppl):
    prop = ps.propose_property(account=ppl["ama"], family_group=family_group, name="Ama's plot", ownership="individual",
                               property_type="land")
    assert prop.owner_person == ppl["ama"].person
    if prop.review_status != "approved":  # a private property needs no review
        ps.review_registration(account=ppl["verifier"], prop=prop, decision="approve")
    assert "owner" in ps.actions_for(ppl["ama"], prop)
    assert ps.actions_for(ppl["admin"], prop) == set()  # family administrators get nothing (§5.1)
    assert ps.actions_for(ppl["kofi"], prop) == set()
    with pytest.raises(PermissionDeniedError):
        ps.grant_access(account=ppl["kofi"], prop=prop, grantee=ppl["esi"], actions=["view"], purpose="x")
    with pytest.raises(ValidationPlatformError, match="what they may do"):
        ps.grant_access(account=ppl["ama"], prop=prop, grantee=ppl["kofi"], actions=["owner"], purpose="x")
    g = ps.grant_access(account=ppl["ama"], prop=prop, grantee=ppl["kofi"], actions=["view", "maintenance"], purpose="Caretaker")
    assert ps.actions_for(ppl["kofi"], prop) == {"basic", "view", "maintenance"}  # management isn't ownership
    with pytest.raises(PermissionDeniedError):
        ps.grant_access(account=ppl["kofi"], prop=prop, grantee=ppl["esi"], actions=["view"], purpose="x")
    ps.revoke_access(account=ppl["ama"], prop=prop, grant=g, reason="No longer caretaker")
    assert ps.actions_for(ppl["kofi"], prop) == set()
    expired = ps.grant_access(account=ppl["ama"], prop=prop, grantee=ppl["esi"], actions=["view"], purpose="Valuation")
    expired.expires_on = timezone.localdate() - datetime.timedelta(days=1)
    expired.save()
    assert ps.actions_for(ppl["esi"], prop) == set()
    ids = [p.id for p, _ in ps.visible_properties(account=ppl["kofi"], family_group=family_group)]
    assert prop.id not in ids


@pytest.mark.django_db
def test_interests_are_verified_independently_and_conflicts_are_not_resolved_silently(family_group, ppl):
    prop = _family_house(ppl, family_group)
    a = ps.record_interest(account=ppl["kofi"], prop=prop, interest_type="legal_ownership", holder_person=ppl["kofi"].person,
                           share_percentage="60")
    b = ps.record_interest(account=ppl["ama"], prop=prop, interest_type="legal_ownership", holder_name="Uncle Kwame", share_percentage="70")
    assert a.verification_status == "reported"
    _grant(ppl["kofi"], family_group, ps.PERM_VERIFY)
    with pytest.raises(PermissionDeniedError):  # recorder / holder
        ps.verify_interest(account=ppl["kofi"], interest=a, decision="verified", basis="Title deed")
    with pytest.raises(PermissionDeniedError):  # not a verifier
        ps.verify_interest(account=ppl["esi"], interest=a, decision="verified", basis="Title deed")
    with pytest.raises(ValidationPlatformError, match="basis"):
        ps.verify_interest(account=ppl["verifier"], interest=a, decision="verified", basis="")
    ps.verify_interest(account=ppl["verifier"], interest=a, decision="verified", basis="Land Commission search GA-123")
    with pytest.raises(ValidationPlatformError, match="total"):
        ps.verify_interest(account=ppl["verifier"], interest=b, decision="verified", basis="Letter")
    ps.verify_interest(account=ppl["verifier"], interest=b, decision="disputed", basis="Conflicts with verified title")
    b.refresh_from_db()
    assert b.verification_status == "disputed" and [h["action"] for h in b.history] == ["reported", "disputed"]
    e = ps.record_encumbrance(account=ppl["admin"], prop=prop, kind="mortgage", description="Bank loan", amount="50000")
    with pytest.raises(PermissionDeniedError):
        ps.review_encumbrance(account=ppl["admin"], encumbrance=e, status="verified", note="x")
    ps.review_encumbrance(account=ppl["verifier"], encumbrance=e, status="verified", note="Bank letter seen")
    assert e.status == "verified"


@pytest.mark.django_db
def test_a_member_sees_basics_but_not_tenancies_or_costs(family_group, ppl):
    prop = _family_house(ppl, family_group)
    ama = _client("ama", family_group)
    body = ama.get(f"/api/v1/properties/{prop.id}/").json()
    assert body["name"] == "East Legon House" and "tenancies" not in body and "interests" not in body
    assert ama.post(f"/api/v1/properties/{prop.id}/tenancies/", {"tenant_name": "x", "rent_amount": "1", "frequency": "monthly",
                                                                "starts_on": "2026-01-01"}, format="json").status_code == 403
    res = ama.post(f"/api/v1/properties/{prop.id}/maintenance/", {"category": "plumbing", "description": "Kitchen tap leaks"}, format="json")
    assert res.status_code == 201
    mine = res.json()["maintenance"]
    assert mine[0]["description"] == "Kitchen tap leaks" and "estimated_cost" not in mine[0]
    admin = _client("admin", family_group).get(f"/api/v1/properties/{prop.id}/").json()
    assert "tenancies" in admin and "grants" in admin and "estimated_cost" in admin["maintenance"][0]
    outsider_family = _client("ama", family_group)
    assert outsider_family.get("/api/v1/properties/00000000-0000-0000-0000-000000000000/").status_code == 403


@pytest.mark.django_db
def test_tenancy_rent_is_recorded_and_verified_by_someone_else(family_group, ppl):
    prop = _family_house(ppl, family_group)
    ps.grant_access(account=ppl["admin"], prop=prop, grantee=ppl["esi"], actions=["tenants"], purpose="Letting agent")
    ps.grant_access(account=ppl["admin"], prop=prop, grantee=ppl["yaw"], actions=["finance"], purpose="Bookkeeper")
    start = timezone.localdate() - datetime.timedelta(days=95)
    t = ps.create_tenancy(account=ppl["esi"], prop=prop, tenant_name="Mr Boateng", rent_amount="1500", frequency="monthly",
                          starts_on=start, deposit_amount="3000")
    assert t.status == "draft" and t.charges.count() == 0
    with pytest.raises(ValidationPlatformError):
        ps.record_payment(account=ppl["esi"], tenancy=t, amount="1500", paid_on=start)
    ps.change_tenancy(account=ppl["esi"], tenancy=t, action="activate")
    assert t.charges.count() == 4  # day 0, +1, +2, +3 months
    p1 = ps.record_payment(account=ppl["esi"], tenancy=t, amount="3000", paid_on=start, reference="MOMO-1")
    with pytest.raises(ValidationPlatformError, match="reference"):
        ps.record_payment(account=ppl["esi"], tenancy=t, amount="3000", paid_on=start, reference="momo-1")
    st = ps.statement(t)
    assert st["arrears"] == "6000.00" and st["awaiting_verification"] == "3000.00"
    with pytest.raises(PermissionDeniedError):
        ps.verify_payment(account=ppl["esi"], payment=p1, accept=True)
    ps.verify_payment(account=ppl["yaw"], payment=p1, accept=True)
    assert ps.statement(t)["arrears"] == "3000.00"
    ps.waive_charge(account=ppl["admin"], charge=t.charges.order_by("due_on").last(), reason="Roof leak compensation")
    assert ps.statement(t)["arrears"] == "1500.00"
    with pytest.raises(ValidationPlatformError, match="deductions"):
        ps.change_tenancy(account=ppl["esi"], tenancy=t, action="end", note="ok", deposit_returned="2000")
    ps.change_tenancy(account=ppl["esi"], tenancy=t, action="end", note="Broken window: GHS 1000 deducted; keys returned",
                      deposit_returned="2000")
    assert t.status == "ended" and t.deposit_returned == Decimal("2000.00")


@pytest.mark.django_db
def test_rent_schedules_handle_month_ends_weeks_and_upfront(family_group, ppl):
    prop = _family_house(ppl, family_group)
    t = ps.create_tenancy(account=ppl["admin"], prop=prop, tenant_name="A", rent_amount="100", frequency="monthly",
                          starts_on=datetime.date(2026, 1, 31))
    assert ps.due_dates(t, datetime.date(2026, 4, 30)) == [datetime.date(2026, 1, 31), datetime.date(2026, 2, 28),
                                                           datetime.date(2026, 3, 31), datetime.date(2026, 4, 30)]
    t.frequency = "weekly"
    assert len(ps.due_dates(t, datetime.date(2026, 2, 28))) == 5
    t.frequency, t.ends_on = "upfront", datetime.date(2028, 1, 31)
    assert ps.due_dates(t, datetime.date(2027, 1, 1)) == [datetime.date(2026, 1, 31)]


@pytest.mark.django_db
def test_maintenance_thresholds_splitting_and_separation(family_group, ppl):
    prop = _family_house(ppl, family_group)
    prop.maintenance_limit = Decimal(1000)
    prop.save()
    ps.grant_access(account=ppl["admin"], prop=prop, grantee=ppl["esi"], actions=["maintenance"], purpose="Property manager")
    ps.grant_access(account=ppl["admin"], prop=prop, grantee=ppl["yaw"], actions=["maintenance"], purpose="Deputy manager")
    r1 = ps.report_maintenance(account=ppl["ama"], prop=prop, category="plumbing", description="Leak")
    ps.plan_maintenance(account=ppl["esi"], request=r1, estimated_cost="800", contractor_account=ppl["kofi"])
    with pytest.raises(PermissionDeniedError):  # the manager pricing it
        ps.approve_maintenance(account=ppl["esi"], request=r1)
    with pytest.raises(PermissionDeniedError):  # the reporter
        ps.approve_maintenance(account=ppl["ama"], request=r1)
    ps.approve_maintenance(account=ppl["yaw"], request=r1)
    assert r1.approval_level == "manager" and Task.objects.get(id=r1.task_id).originating_department == "D05"
    assert Task.objects.get(id=r1.task_id).category.code == "maintenance"  # the Maintenance filter finds it
    # A second plumbing job within 30 days: 800 + 400 is over the limit.
    r2 = ps.report_maintenance(account=ppl["ama"], prop=prop, category="plumbing", description="Same leak, other pipe")
    ps.plan_maintenance(account=ppl["esi"], request=r2, estimated_cost="400")
    with pytest.raises(PermissionDeniedError, match="similar work"):
        ps.approve_maintenance(account=ppl["yaw"], request=r2)
    ps.approve_maintenance(account=ppl["admin"], request=r2)
    assert r2.approval_level == "owner"
    # Completion and verification.
    ps.progress_maintenance(account=ppl["kofi"], request=r1, action="start")
    ps.progress_maintenance(account=ppl["kofi"], request=r1, action="complete", actual_cost="950", note="Pipe replaced")
    with pytest.raises(PermissionDeniedError):
        ps.progress_maintenance(account=ppl["kofi"], request=r1, action="verify")  # contractor
    with pytest.raises(PermissionDeniedError, match="10%"):
        ps.progress_maintenance(account=ppl["esi"], request=r1, action="verify")
    ps.progress_maintenance(account=ppl["admin"], request=r1, action="verify")
    assert r1.status == "verified"


@pytest.mark.django_db
def test_emergency_repairs_start_now_and_are_reviewed_later(family_group, ppl):
    prop = _family_house(ppl, family_group)
    ps.grant_access(account=ppl["admin"], prop=prop, grantee=ppl["esi"], actions=["maintenance"], purpose="Manager")
    r = ps.report_maintenance(account=ppl["ama"], prop=prop, category="electrical", description="Sparking socket", priority="normal")
    with pytest.raises(ValidationPlatformError, match="emergency"):
        ps.emergency_start(account=ppl["esi"], request=r, reason="x", cost_limit="500")
    r.priority = "emergency"
    r.save()
    ps.emergency_start(account=ppl["esi"], request=r, reason="Fire risk", cost_limit="500")
    assert r.status == "approved" and r.approval_level == "emergency"
    with pytest.raises(PermissionDeniedError):
        ps.review_emergency(account=ppl["esi"], request=r, note="fine")
    ps.review_emergency(account=ppl["admin"], request=r, note="Justified")
    assert r.emergency_reviewed_by == ppl["admin"]


@pytest.mark.django_db
def test_daily_job_charges_rent_and_raises_overdue_preventive_work(family_group, ppl):
    prop = _family_house(ppl, family_group)
    ps.grant_access(account=ppl["admin"], prop=prop, grantee=ppl["esi"], actions=["maintenance"], purpose="Manager")
    s = ps.add_schedule(account=ppl["admin"], prop=prop, name="Water tank cleaning", category="water", every_months=6,
                        next_due=timezone.localdate() - datetime.timedelta(days=2), responsible=ppl["esi"])
    t = ps.create_tenancy(account=ppl["admin"], prop=prop, tenant_name="B", rent_amount="10", frequency="weekly",
                          starts_on=timezone.localdate())
    ps.change_tenancy(account=ppl["admin"], tenancy=t, action="activate")
    out = ps.property_daily(today=timezone.localdate() + datetime.timedelta(days=7))
    assert out["charges"] == 1 and out["overdue_schedules"] == 1 and out["insurance_reminders"] == 0
    req = MaintenanceRequest.objects.get(schedule=s)
    assert req.reported_by == ppl["esi"]
    assert ps.property_daily()["overdue_schedules"] == 0  # once
    ps.plan_maintenance(account=ppl["esi"], request=req, estimated_cost="200")
    ps.approve_maintenance(account=ppl["admin"], request=req)
    ps.progress_maintenance(account=ppl["esi"], request=req, action="complete", actual_cost="200", note="Cleaned")
    ps.progress_maintenance(account=ppl["admin"], request=req, action="verify")
    s.refresh_from_db()
    assert s.last_done == timezone.localdate() and s.next_due > timezone.localdate() and s.overdue_notified_on is None
    assert RentCharge.objects.filter(tenancy=t).count() == 2


@pytest.mark.django_db
def test_api_flow_and_households_see_only_visible_properties(family_group, ppl):
    kofi = _client("kofi", family_group)
    res = kofi.post("/api/v1/properties/", {"name": "Tema Shop", "property_type": "shop", "city": "Tema"}, format="json")
    assert res.status_code == 201 and res.json()["review_status"] == "pending"
    pid = res.json()["id"]
    assert kofi.post("/api/v1/properties/", {"name": "Tema Shop", "city": "Tema"}, format="json").json()["error"]["code"] == "possible_duplicate"
    admin = _client("admin", family_group)
    assert admin.post(f"/api/v1/properties/{pid}/actions/review/", {"decision": "approve"}, format="json").json()["status"] == "active"
    body = admin.post(f"/api/v1/properties/{pid}/actions/component/", {"name": "Unit 1", "component_type": "unit"}, format="json").json()
    assert body["components"][0]["name"] == "Unit 1"
    body = admin.post(f"/api/v1/properties/{pid}/actions/grant/", {"username": "esi", "actions": ["tenants"], "purpose": "Agent"},
                      format="json").json()
    assert body["grants"][0]["grantee"] == "esi"
    esi = _client("esi", family_group)
    body = esi.post(f"/api/v1/properties/{pid}/tenancies/", {"tenant_name": "Shopkeeper", "rent_amount": "500", "frequency": "monthly",
                                                            "starts_on": str(timezone.localdate())}, format="json").json()
    tid = body["tenancies"][0]["id"]
    body = esi.post(f"/api/v1/properties/{pid}/tenancies/{tid}/activate/", {}, format="json").json()
    assert body["tenancies"][0]["statement"]["arrears"] == "500.00"
    from apps.departments.properties.visibility import visible_properties

    private = ps.propose_property(account=ppl["ama"], family_group=family_group, name="Ama's flat", ownership="individual")
    assert list(visible_properties(account=ppl["kofi"], family_group=family_group, object_ids=[pid, str(private.id)])) == [
        __import__("uuid").UUID(pid)]


@pytest.mark.django_db
def test_an_owner_approves_work_on_their_own_property_but_a_contractor_never_does(family_group, ppl):
    prop = ps.propose_property(account=ppl["ama"], family_group=family_group, name="Ama's flat", ownership="individual")
    if prop.review_status != "approved":  # a private property needs no review
        ps.review_registration(account=ppl["verifier"], prop=prop, decision="approve")
    r = ps.report_maintenance(account=ppl["ama"], prop=prop, category="painting", description="Repaint bedroom")
    ps.plan_maintenance(account=ppl["ama"], request=r, estimated_cost="5000", contractor_account=ppl["kofi"])
    ps.approve_maintenance(account=ppl["ama"], request=r)
    assert r.approval_level == "owner"
    r2 = ps.report_maintenance(account=ppl["ama"], prop=prop, category="painting", description="Hall")
    ps.grant_access(account=ppl["ama"], prop=prop, grantee=ppl["kofi"], actions=["maintenance"], purpose="Handyman")
    ps.plan_maintenance(account=ppl["ama"], request=r2, estimated_cost="100", contractor_account=ppl["kofi"])
    with pytest.raises(PermissionDeniedError, match="contractor"):
        ps.approve_maintenance(account=ppl["kofi"], request=r2)


@pytest.mark.django_db
def test_verifiers_see_pending_claims_on_family_property_only_while_pending(family_group, ppl):
    prop = _family_house(ppl, family_group)
    assert "verify_interests" not in ps.actions_for(ppl["verifier"], prop)
    i = ps.record_interest(account=ppl["kofi"], prop=prop, interest_type="family_collective", holder_name="Family family")
    assert "verify_interests" in ps.actions_for(ppl["verifier"], prop)
    body = _client("verifier", family_group).get(f"/api/v1/properties/{prop.id}/").json()
    assert [x["id"] for x in body["interests"]] == [str(i.id)] and "tenancies" not in body
    ps.verify_interest(account=ppl["verifier"], interest=i, decision="verified", basis="Family council minutes")
    assert "verify_interests" not in ps.actions_for(ppl["verifier"], prop)


@pytest.mark.django_db
def test_the_owners_authority_never_approves_a_family_repair_it_raised_or_priced(family_group, ppl):
    """A second person approves a repair's cost on a family property."""
    prop = _family_house(ppl, family_group)
    r = ps.report_maintenance(account=ppl["admin"], prop=prop, category="painting", description="Repaint the hall")
    ps.plan_maintenance(account=ppl["admin"], request=r, estimated_cost="500")
    with pytest.raises(PermissionDeniedError):
        ps.approve_maintenance(account=ppl["admin"], request=r)
    second = _member("efua", family_group)
    _grant(second, family_group, ps.PERM_ADMIN)
    assert ps.approve_maintenance(account=second, request=r).status == "approved"


@pytest.mark.django_db
def test_an_emergency_over_its_cap_is_flagged_when_completed(family_group, ppl):
    """the owner's authority hears about it at once, not only at verify."""
    from apps.platform.notifications.models import Notification

    prop = _family_house(ppl, family_group)
    ps.grant_access(account=ppl["admin"], prop=prop, grantee=ppl["esi"], actions=["maintenance"], purpose="Manager")
    r = ps.report_maintenance(account=ppl["ama"], prop=prop, category="electrical", description="Sparking", priority="emergency")
    ps.emergency_start(account=ppl["esi"], request=r, reason="Fire risk", cost_limit="150")
    ps.progress_maintenance(account=ppl["esi"], request=r, action="complete", actual_cost="900", note="Rewired the room")
    r.refresh_from_db()
    assert any(h["action"] == "over_cap" for h in r.history)
    assert Notification.objects.filter(recipient=ppl["admin"], title__contains="went over its cap").exists()


@pytest.mark.django_db
def test_farm_records_wait_for_the_registration(family_group, ppl):
    """as parts and repairs, farm records need an approved registration."""
    prop = ps.propose_property(account=ppl["kofi"], family_group=family_group, name="Cocoa farm", property_type="farm")
    with pytest.raises(ValidationPlatformError, match="approved first"):
        ps.add_farm_unit(account=ppl["admin"], prop=prop, name="North plot", use="Cocoa")
    if prop.review_status != "approved":  # a private property needs no review
        ps.review_registration(account=ppl["admin"], prop=prop, decision="approve")
    assert ps.add_farm_unit(account=ppl["admin"], prop=prop, name="North plot", use="Cocoa").name == "North plot"
