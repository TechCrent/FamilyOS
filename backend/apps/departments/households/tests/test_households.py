"""D17 Stage 1 (spec §3-6, §24, §30 business rules)."""

import datetime

import pytest
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.departments.households import services as hh
from apps.departments.households.models import HouseholdRule

PASSWORD = "CorrectHorseBattery1!"


def _member(username, family_group):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1985, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    if family_group is not None:
        FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _grant(account, family_group, code):
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    role = Role.objects.create(family_group=family_group, code=f"r-{account.username}-{code}", name=code, department="D17")
    role.permissions.add(Permission.objects.get_or_create(code=code, defaults={"name": code, "department": "D17"})[0])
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
def admin(family_group):
    a = _member("admin", family_group)
    _grant(a, family_group, hh.PERM_ADMIN)
    return a


@pytest.fixture
def home(family_group, admin):
    return hh.create_household(account=admin, family_group=family_group, data={"name": "East Legon house", "category": "family_residence"})


def _v(account, family_group, household):
    return hh.view_of(hh.Ctx(account, family_group), household)


@pytest.mark.django_db
def test_only_administrators_register_households(family_group, admin):
    kofi = _member("kofi", family_group)
    with pytest.raises(PermissionDeniedError):
        hh.create_household(account=kofi, family_group=family_group, data={"name": "x", "category": "individual"})
    with pytest.raises(ValidationPlatformError):
        hh.create_household(account=admin, family_group=family_group, data={"name": "x"})


@pytest.mark.django_db
def test_household_visibility(family_group, admin, home):
    resident = _member("resident", family_group)
    outsider_in_family = _member("cousin", family_group)
    staff = _member("staff", None)  # a domestic employee needn't be a family member
    admin_view = _v(admin, family_group, home)
    hh.add_member(account=admin, household=home, view=admin_view, person=resident.person, occupancy="permanent_resident")
    hh.add_member(account=admin, household=home, view=admin_view, person=staff.person, occupancy="domestic_employee")
    assert _v(resident, family_group, home).level == "member"
    assert _v(outsider_in_family, family_group, home).level is None  # family membership isn't household access
    # Staff aren't family members, so they have no access to the family workspace at all in Stage 1.
    assert _v(staff, family_group, home).level is None


@pytest.mark.django_db
def test_staff_and_guests_see_only_what_concerns_them(family_group, admin, home):
    resident = _member("resident", family_group)
    nanny = _member("nanny", family_group)  # a relative employed as a caregiver
    v = _v(admin, family_group, home)
    hh.add_member(account=admin, household=home, view=v, person=resident.person, occupancy="permanent_resident")
    hh.add_member(account=admin, household=home, view=v, person=nanny.person, occupancy="caregiver")
    for cat, title in (("kitchen", "Kitchen closes at 10pm"), ("expectations", "Family budget talk on Sundays")):
        rule = hh.draft_rule(account=admin, household=home, view=v, category=cat, title=title, text=title)
        hh.publish_rule(account=admin, household=home, view=v, rule=rule)
    nv = _v(nanny, family_group, home)
    assert nv.level == "limited"
    assert [r.title for r in hh.visible_rules(household=home, view=nv)] == ["Kitchen closes at 10pm"]
    body = _client("nanny", family_group).get(f"/api/v1/households/{home.id}/").json()
    assert "members" not in body  # nothing about the other occupants (§24.2)
    resident_body = _client("resident", family_group).get(f"/api/v1/households/{home.id}/").json()
    assert {m["name"] for m in resident_body["members"]} == {"Resident", "Nanny"}


@pytest.mark.django_db
def test_residents_must_be_family_members_but_staff_needn_t(family_group, admin, home):
    from apps.platform.identity.models import Person

    stranger = Person.objects.create(legal_name="Agency Cleaner", date_of_birth=datetime.date(1990, 1, 1))
    v = _v(admin, family_group, home)
    with pytest.raises(ValidationPlatformError):
        hh.add_member(account=admin, household=home, view=v, person=stranger, occupancy="permanent_resident")
    hh.add_member(account=admin, household=home, view=v, person=stranger, occupancy="domestic_employee")


@pytest.mark.django_db
def test_representatives_have_only_the_powers_granted(family_group, admin, home):
    """Rule 4 and §5.2: several representatives, each with explicit powers."""
    ama = _member("ama", family_group)
    yaw = _member("yaw", family_group)
    kofi = _member("kofi", family_group)
    v = _v(admin, family_group, home)
    hh.grant_role(account=admin, household=home, view=v, grantee=ama, role="head", powers=["manage_membership", "manage_rules"])
    hh.grant_role(account=admin, household=home, view=v, grantee=yaw, role="domestic_supervisor", powers=["coordinate_staff"])
    ama_v, yaw_v = _v(ama, family_group, home), _v(yaw, family_group, home)
    hh.add_member(account=ama, household=home, view=ama_v, person=kofi.person, occupancy="relative")
    with pytest.raises(PermissionDeniedError):
        hh.add_member(account=yaw, household=home, view=yaw_v, person=kofi.person, occupancy="guest")
    # A representative can pass on only powers they hold.
    with pytest.raises(PermissionDeniedError):
        hh.grant_role(account=ama, household=home, view=ama_v, grantee=kofi, role="coordinator", powers=["approve_requests"])
    hh.grant_role(account=ama, household=home, view=ama_v, grantee=kofi, role="coordinator", powers=["manage_rules"])
    # The head gets no other department's private records.
    from apps.platform.authz.services import has_permission

    for code in ("d07.finance.view", "d15.welfare.officer", "d11.documents.view_collective", hh.PERM_ADMIN):
        assert not has_permission(account=ama, family_group=family_group, permission_code=code)


@pytest.mark.django_db
def test_temporary_roles_expire_and_can_be_revoked(family_group, admin, home):
    helper = _member("helper", family_group)
    v = _v(admin, family_group, home)
    role = hh.grant_role(account=admin, household=home, view=v, grantee=helper, role="coordinator", powers=["organise_activities"],
                         purpose="Funeral arrangements", expires_at=timezone.now() + datetime.timedelta(days=7))
    assert "organise_activities" in _v(helper, family_group, home).powers
    role.expires_at = timezone.now() - datetime.timedelta(minutes=1)
    role.save()
    assert _v(helper, family_group, home).level is None
    role.expires_at = None
    role.save()
    with pytest.raises(ValidationPlatformError):
        hh.revoke_role(account=admin, household=home, view=v, role=role, reason="")
    hh.revoke_role(account=helper, household=home, view=_v(helper, family_group, home), role=role, reason="Stepping down")
    assert _v(helper, family_group, home).level is None


@pytest.mark.django_db
def test_departure_keeps_history(family_group, admin, home):
    kofi = _member("kofi", family_group)
    v = _v(admin, family_group, home)
    m = hh.add_member(account=admin, household=home, view=v, person=kofi.person, occupancy="temporary_resident")
    kv = _v(kofi, family_group, home)
    hh.change_member_status(account=kofi, household=home, view=kv, member=m, status="temporarily_absent")  # members record their own absence
    with pytest.raises(PermissionDeniedError):
        hh.change_member_status(account=kofi, household=home, view=kv, member=m, status="ended", reason="x")
    with pytest.raises(ValidationPlatformError):
        hh.change_member_status(account=admin, household=home, view=v, member=m, status="ended")
    hh.change_member_status(account=admin, household=home, view=v, member=m, status="ended", reason="Moved to Kumasi")
    m.refresh_from_db()
    assert m.status == "ended" and m.ended_on and m.end_reason == "Moved to Kumasi"
    assert _v(kofi, family_group, home).level is None  # access ends; the record remains
    assert home.members.filter(id=m.id).exists()


@pytest.mark.django_db
def test_rule_amendments_supersede_without_erasing(family_group, admin, home):
    v = _v(admin, family_group, home)
    r1 = hh.draft_rule(account=admin, household=home, view=v, category="quiet_hours", title="Quiet after 10pm", text="10pm-6am")
    hh.publish_rule(account=admin, household=home, view=v, rule=r1)
    r2 = hh.draft_rule(account=admin, household=home, view=v, category="quiet_hours", title="Quiet after 11pm", text="11pm-6am", supersedes=r1)
    resident = _member("resident", family_group)
    hh.add_member(account=admin, household=home, view=v, person=resident.person, occupancy="permanent_resident")
    rv = _v(resident, family_group, home)
    assert [r.title for r in hh.visible_rules(household=home, view=rv)] == ["Quiet after 10pm"]  # drafts hidden
    hh.publish_rule(account=admin, household=home, view=v, rule=r2)
    r1.refresh_from_db()
    assert r1.status == HouseholdRule.Status.SUPERSEDED and r1.text == "10pm-6am"
    assert [r.title for r in hh.visible_rules(household=home, view=rv)] == ["Quiet after 11pm"]


@pytest.mark.django_db
def test_property_link_is_occupancy_not_ownership(family_group, other_family, admin, home):
    from apps.departments.properties.models import Property, PropertyInterest

    prop = Property.objects.create(family_group=family_group, name="Plot 12, East Legon", review_status="approved", status="active")
    elsewhere = Property.objects.create(family_group=other_family, name="Someone else's house")
    v = _v(admin, family_group, home)
    link = hh.link_property(account=admin, household=home, view=v, property_id=prop.id, basis="rented", is_primary=True)
    assert link.basis == "rented" and link.property == prop
    # Occupancy creates no ownership interest in D05 (rules 1-2).
    assert not PropertyInterest.objects.filter(property=prop).exists()
    with pytest.raises(ValidationPlatformError):
        hh.link_property(account=admin, household=home, view=v, property_id=elsewhere.id, basis="rented")
    with pytest.raises(ValidationPlatformError):
        hh.link_property(account=admin, household=home, view=v, property_id=prop.id, basis="")


@pytest.mark.django_db
def test_other_families_see_nothing(family_group, other_family, admin, home):
    outsider = _member("outsider", other_family)
    _grant(outsider, other_family, hh.PERM_ADMIN)
    assert hh.view_of(hh.Ctx(outsider, family_group), home).level is None
    assert hh.view_of(hh.Ctx(outsider, other_family), home).level is None


@pytest.mark.django_db
def test_api_flow(family_group, admin):
    c = _client("admin", family_group)
    r = c.post("/api/v1/households/", {"name": "Kumasi house", "category": "multigenerational"}, format="json")
    assert r.status_code == 201, r.content
    hid = r.json()["id"]
    kofi = _member("kofi", family_group)
    assert c.post(f"/api/v1/households/{hid}/members/", {"person_id": str(kofi.person_id), "occupancy": "relative"}, format="json").status_code == 201
    assert c.post(f"/api/v1/households/{hid}/roles/", {"username": "kofi", "role": "head", "powers": ["manage_rules"]}, format="json").status_code == 201
    k = _client("kofi", family_group)
    listed = k.get("/api/v1/households/").json()
    assert listed["can_create"] is False and listed["households"][0]["my_powers"] == ["manage_rules"]
    rule = k.post(f"/api/v1/households/{hid}/rules/", {"category": "waste", "title": "Bins out Tuesday", "text": "Tuesday night"}, format="json").json()
    assert k.post(f"/api/v1/households/{hid}/rules/{rule['id']}/", {"action": "publish"}, format="json").json()["status"] == "in_effect"
    assert [e["action"] for e in k.get(f"/api/v1/households/{hid}/history/").json()][-2:] == ["rule_drafted", "rule_published"]


@pytest.mark.django_db
def test_only_the_owner_says_a_household_lives_in_a_private_property(family_group, admin, home):
    """Someone allowed to look at a private property can't tie it to their own household, which would stop its owner deleting it."""
    from apps.departments.properties import services as ps
    from apps.departments.properties.models import Property

    resident = _member("flatowner", family_group)
    flat = Property.objects.create(family_group=family_group, name="Flat", ownership="individual", owner_person=resident.person,
                                   review_status="approved", status="active")
    ps.grant_access(account=resident, prop=flat, grantee=admin, actions=["view"], purpose="To look")
    v = _v(admin, family_group, home)
    with pytest.raises(PermissionDeniedError, match="Only the owner"):
        hh.link_property(account=admin, household=home, view=v, property_id=flat.id, basis="rented")
    mine = Property.objects.create(family_group=family_group, name="Mine", ownership="individual", owner_person=admin.person,
                                   review_status="approved", status="active")
    assert hh.link_property(account=admin, household=home, view=v, property_id=mine.id, basis="individually_owned")
