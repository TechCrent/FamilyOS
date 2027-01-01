"""Reviewers, one person one voice, the console never owns, private owners alone, contractors' own jobs."""

import datetime

import pytest

from apps.departments.properties import services as ps
from apps.departments.properties.tests.test_property_stage1 import _client, _grant, _member
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount
from apps.platform.notifications.models import Notification

PASSWORD = "CorrectHorseBattery1!"


def _console(steward):
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1975, 1, 1))
    account = UserAccount.objects.create_user(username="console", password=PASSWORD, person=person, is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=account, steward=steward.person)
    return account


def _told(account, text):
    return Notification.objects.filter(recipient=account, title__contains=text).count()


@pytest.fixture
def ppl(family_group):
    return {n: _member(n, family_group) for n in ("steward", "kofi", "ama", "yaw")}


def _approved(ppl, family_group, **kw):
    prop = ps.propose_property(account=ppl["ama"], family_group=family_group, name="Ama's flat", **kw)
    _grant(ppl["yaw"], family_group, ps.PERM_VERIFY)
    if kw.get("ownership") != "individual":  # a private property needs nobody's review
        ps.review_registration(account=ppl["yaw"], prop=prop, decision="approve")
    return prop


@pytest.mark.django_db
def test_the_console_names_the_owner_of_a_private_property_and_cannot_be_given_access(family_group, ppl):
    console = _console(ppl["steward"])
    with pytest.raises(ValidationPlatformError, match="Choose the family member who owns"):
        ps.propose_property(account=console, family_group=family_group, name="Flat", ownership="individual")
    prop = ps.propose_property(account=console, family_group=family_group, name="Flat", ownership="individual", owner_person=ppl["kofi"].person)
    assert prop.owner_person_id == ppl["kofi"].person_id
    family = ps.propose_property(account=console, family_group=family_group, name="Plot")
    assert family.ownership == "collective"
    with pytest.raises(ValidationPlatformError, match="console can't be given access"):
        ps.grant_access(account=ppl["kofi"], prop=prop, grantee=console, actions=["view"], purpose="x")


@pytest.mark.django_db
def test_registration_reaches_the_console_once_and_not_the_same_human(family_group, ppl):
    console = _console(ppl["steward"])
    _grant(ppl["yaw"], family_group, ps.PERM_ADMIN)
    ps.propose_property(account=ppl["steward"], family_group=family_group, name="Plot")
    assert _told(console, "registration to review") == 0  # the steward's own submission
    assert _told(ppl["yaw"], "registration to review") == 1
    ps.propose_property(account=ppl["kofi"], family_group=family_group, name="House")
    assert _told(console, "registration to review") + _told(ppl["steward"], "registration to review") == 1


@pytest.mark.django_db
def test_when_only_the_console_could_review_another_adult_may_and_it_waits_until_decided(family_group, ppl):
    console = _console(ppl["steward"])
    prop = ps.propose_property(account=console, family_group=family_group, name="Plot")
    with pytest.raises(PermissionDeniedError):
        ps.review_registration(account=console, prop=prop, decision="approve")
    assert "review" in ps.actions_for(ppl["kofi"], prop) and _told(ppl["kofi"], "registration to review") == 1
    ps.review_registration(account=ppl["kofi"], prop=prop, decision="needs_information", note="Add the title")
    with pytest.raises(ValidationPlatformError, match="waiting for the sender"):
        ps.review_registration(account=ppl["kofi"], prop=prop, decision="approve")
    ps.resubmit(account=console, prop=prop, note="Title added")
    assert _told(ppl["kofi"], "Sent again") == 1
    ps.review_registration(account=ppl["kofi"], prop=prop, decision="approve")
    with pytest.raises(ValidationPlatformError, match="Already decided"):
        ps.review_registration(account=ppl["kofi"], prop=prop, decision="reject", note="no")


@pytest.mark.django_db
def test_a_private_registration_never_opens_to_a_plain_adult(family_group, ppl):
    console = _console(ppl["steward"])
    prop = ps.propose_property(account=console, family_group=family_group, name="Flat", ownership="individual", owner_person=ppl["ama"].person)
    assert ps.actions_for(ppl["kofi"], prop) == set()


@pytest.mark.django_db
def test_a_claim_on_family_property_reaches_every_verifier_and_the_console_decides_nothing_of_its_stewards(family_group, ppl):
    console = _console(ppl["steward"])
    _grant(ppl["yaw"], family_group, ps.PERM_VERIFY)
    prop = ps.propose_property(account=ppl["kofi"], family_group=family_group, name="House")
    ps.review_registration(account=console, prop=prop, decision="approve")
    i = ps.record_interest(account=ppl["kofi"], prop=prop, interest_type="family_collective", holder_person=ppl["steward"].person)
    assert _told(ppl["yaw"], "Ownership claim") == 1
    assert _told(console, "Ownership claim") == 0  # the claim is the steward's own
    with pytest.raises(PermissionDeniedError):
        ps.verify_interest(account=console, interest=i, decision="verified", basis="Deed")
    ps.verify_interest(account=ppl["yaw"], interest=i, decision="verified", basis="Deed")
    with pytest.raises(ValidationPlatformError, match="Already decided"):
        ps.verify_interest(account=ppl["yaw"], interest=i, decision="rejected", basis="Again")


@pytest.mark.django_db
def test_a_private_owner_prices_approves_completes_and_verifies_alone_and_it_says_so(family_group, ppl):
    prop = _approved(ppl, family_group, ownership="individual")
    r = ps.report_maintenance(account=ppl["ama"], prop=prop, category="painting", description="Repaint")
    ps.plan_maintenance(account=ppl["ama"], request=r, estimated_cost="5000")
    api = _client("ama", family_group)
    body = api.get(f"/api/v1/properties/{prop.id}/").json()
    assert {"approve", "reject"} <= set(body["maintenance"][0]["allowed"])
    assert api.post(f"/api/v1/properties/{prop.id}/maintenance/{r.id}/approve/", {}, format="json").status_code == 200
    r.refresh_from_db()
    ps.progress_maintenance(account=ppl["ama"], request=r, action="complete", actual_cost="5000", note="Done")
    assert "verify" in _client("ama", family_group).get(f"/api/v1/properties/{prop.id}/").json()["maintenance"][0]["allowed"]
    ps.progress_maintenance(account=ppl["ama"], request=r, action="verify")
    r.refresh_from_db()
    assert r.status == "verified" and "owner alone" in str(r.history)


@pytest.mark.django_db
def test_a_private_owner_accepts_the_rent_they_recorded_but_family_rent_needs_a_second_person(family_group, ppl):
    prop = _approved(ppl, family_group, ownership="individual")
    ps.grant_access(account=ppl["ama"], prop=prop, grantee=ppl["kofi"], actions=["tenants"], purpose="x")
    t = ps.create_tenancy(account=ppl["ama"], prop=prop, tenant_name="T", rent_amount="100", frequency="monthly",
                          starts_on=datetime.date.today() - datetime.timedelta(days=40))
    ps.change_tenancy(account=ppl["ama"], tenancy=t, action="activate")
    p = ps.record_payment(account=ppl["ama"], tenancy=t, amount="100", paid_on=datetime.date.today())
    pay = _client("ama", family_group).get(f"/api/v1/properties/{prop.id}/").json()["tenancies"][0]["payments"][0]
    assert pay["allowed"] == ["accept", "reject"]
    ps.verify_payment(account=ppl["ama"], payment=p, accept=True)
    p.refresh_from_db()
    assert p.status == "verified" and "owner alone" in p.verify_note
    # Family property: the one who recorded it never accepts it.
    _grant(ppl["kofi"], family_group, ps.PERM_ADMIN)
    house = ps.propose_property(account=ppl["kofi"], family_group=family_group, name="House")
    ps.review_registration(account=ppl["yaw"], prop=house, decision="approve")
    t2 = ps.create_tenancy(account=ppl["kofi"], prop=house, tenant_name="T", rent_amount="100", frequency="monthly",
                           starts_on=datetime.date.today() - datetime.timedelta(days=40))
    ps.change_tenancy(account=ppl["kofi"], tenancy=t2, action="activate")
    p2 = ps.record_payment(account=ppl["kofi"], tenancy=t2, amount="100", paid_on=datetime.date.today())
    with pytest.raises(PermissionDeniedError):
        ps.verify_payment(account=ppl["kofi"], payment=p2, accept=True)


@pytest.mark.django_db
def test_an_assigned_contractor_opens_starts_and_completes_only_their_job_and_the_reporter_can_say_not_fixed(family_group, ppl):
    prop = ps.propose_property(account=ppl["kofi"], family_group=family_group, name="Kofi's flat", ownership="individual",
                               address_line="1 Palm Road", city="Accra")
    _grant(ppl["yaw"], family_group, ps.PERM_ADMIN)
    r = ps.report_maintenance(account=ppl["kofi"], prop=prop, category="plumbing", description="Leaking pipe")
    other = ps.report_maintenance(account=ppl["kofi"], prop=prop, category="roofing", description="Roof")
    ps.plan_maintenance(account=ppl["kofi"], request=r, estimated_cost="100", contractor_account=ppl["ama"])
    api = _client("ama", family_group)
    assert api.get("/api/v1/properties/jobs/").json() == []  # not approved yet
    ps.approve_maintenance(account=ppl["kofi"], request=r)
    assert _told(ppl["ama"], "New job for you") == 1
    jobs = api.get("/api/v1/properties/jobs/").json()
    assert len(jobs) == 1 and jobs[0]["property"] == {"name": "Kofi's flat", "address": "1 Palm Road, Accra"}
    assert jobs[0]["allowed"] == ["start", "complete"] and "estimated_cost" not in jobs[0]
    assert api.get(f"/api/v1/properties/{prop.id}/").status_code in (403, 404)  # no access to the property itself
    assert api.get(f"/api/v1/properties/jobs/{other.id}/").status_code in (403, 404)
    assert api.post(f"/api/v1/properties/jobs/{other.id}/start/", {}, format="json").status_code in (403, 404)
    assert api.post(f"/api/v1/properties/jobs/{r.id}/start/", {}, format="json").status_code == 200
    done = api.post(f"/api/v1/properties/jobs/{r.id}/complete/", {"note": "Fixed it", "actual_cost": "90"}, format="json")
    assert done.status_code == 200 and done.json()["status"] == "completed"
    assert _told(ppl["kofi"], "is done") == 1
    kofi = _client("kofi", family_group)
    seen = kofi.get(f"/api/v1/properties/{prop.id}/").json()["maintenance"]
    assert "not_fixed" in next(m for m in seen if m["id"] == str(r.id))["allowed"]
    assert kofi.post(f"/api/v1/properties/{prop.id}/maintenance/{r.id}/not_fixed/", {"note": "Still leaking"}, format="json").status_code == 200
    r.refresh_from_db()
    assert r.status == "in_progress"
    assert _told(ppl["ama"], "not fixed") == 1


@pytest.mark.django_db
def test_a_second_decision_on_a_repair_says_already_decided(family_group, ppl):
    prop = ps.propose_property(account=ppl["kofi"], family_group=family_group, name="House")
    _grant(ppl["yaw"], family_group, ps.PERM_ADMIN)
    _grant(ppl["kofi"], family_group, ps.PERM_ADMIN)
    ps.review_registration(account=ppl["yaw"], prop=prop, decision="approve")
    r = ps.report_maintenance(account=ppl["ama"], prop=prop, category="plumbing", description="Pipe")
    ps.plan_maintenance(account=ppl["kofi"], request=r, estimated_cost="10")
    ps.approve_maintenance(account=ppl["yaw"], request=r)
    with pytest.raises(ValidationPlatformError, match="Already decided"):
        ps.approve_maintenance(account=ppl["yaw"], request=r)


@pytest.mark.django_db
def test_a_household_repair_goes_through_completion_to_not_fixed_with_one_notice_each(family_group, ppl):
    from apps.departments.households import repairs
    from apps.departments.households.models import Household, HouseholdProperty, HouseholdRequest

    prop = ps.propose_property(account=ppl["kofi"], family_group=family_group, name="House")
    _grant(ppl["yaw"], family_group, ps.PERM_ADMIN)
    _grant(ppl["kofi"], family_group, ps.PERM_ADMIN)
    ps.review_registration(account=ppl["yaw"], prop=prop, decision="approve")
    home = Household.objects.create(family_group=family_group, name="Home", category="family_residence", created_by=ppl["kofi"])
    HouseholdProperty.objects.create(household=home, property=prop, basis="family_owned")
    req = HouseholdRequest.objects.create(household=home, description="Tap leaks", reported_by=ppl["ama"])
    repairs.pass_on(account=ppl["kofi"], household=home, request=req, category="plumbing")
    req.refresh_from_db()
    m = repairs.maintenance_of(req)
    assert m.reported_by_id == ppl["ama"].id
    ps.plan_maintenance(account=ppl["kofi"], request=m, estimated_cost="10")
    ps.approve_maintenance(account=ppl["yaw"], request=m)
    ps.progress_maintenance(account=ppl["kofi"], request=m, action="complete", actual_cost="10", note="Washer changed")
    assert Notification.objects.filter(recipient=ppl["ama"], title__contains="dealt with").count() == 1
    assert _told(ppl["ama"], "is done") == 0  # the household notice replaces the property one
    with pytest.raises(PermissionDeniedError):
        repairs.say_not_fixed(account=ppl["kofi"], household=home, request=req, note="x")
    repairs.say_not_fixed(account=ppl["ama"], household=home, request=req, note="Still dripping")
    m.refresh_from_db()
    assert m.status == "in_progress" and "not_fixed" in str(m.history)
    with pytest.raises(ValidationPlatformError):
        ps.reporter_not_fixed(account=ppl["ama"], request=m, note="again")
