"""D14 Stage 1 (spec §3-6, §10, §17-18, §25 business rules)."""

import datetime

import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.platform.authz.services import has_permission
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.departments.governance import services as gov
from apps.departments.governance.models import Appointment, GovernanceEvent, InstrumentVersion

PASSWORD = "CorrectHorseBattery1!"


def _member(username, family_group, born=datetime.date(1980, 1, 1)):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    person = Person.objects.create(legal_name=username.title(), date_of_birth=born)
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _grant(account, family_group, code):
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    perm, _ = Permission.objects.get_or_create(code=code, defaults={"name": code, "department": "D14"})
    role = Role.objects.create(family_group=family_group, code=f"r-{account.username}-{code}", name=code, department="D14")
    role.permissions.add(perm)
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
    _grant(a, family_group, gov.PERM_ADMIN)
    return a


@pytest.fixture
def approver(family_group):
    a = _member("approver", family_group)
    _grant(a, family_group, gov.PERM_APPROVE)
    return a


@pytest.fixture
def kofi(family_group):
    return _member("kofi", family_group)


@pytest.fixture
def esi(family_group):
    return _member("esi", family_group)


def _council(admin, family_group, **kw):
    data = {"name": "Family Council", "kind": "family_council", "purpose": "Steer collective matters",
            "jurisdiction": "Family-wide policy", "visibility": "family"}
    data.update(kw)
    return gov.create_body(account=admin, family_group=family_group, data=data)


def _chair(admin, family_group, **kw):
    data = {"title": "Chairperson", "selection_method": "election", "term_months": 24,
            "delegable_powers": ["convene_meetings", "sign_correspondence"]}
    data.update(kw)
    return gov.create_office(account=admin, family_group=family_group, data=data)


@pytest.mark.django_db
def test_bodies_need_purpose_and_jurisdiction_and_only_admins_create_them(family_group, admin, kofi):
    with pytest.raises(PermissionDeniedError):
        _council(kofi, family_group)
    with pytest.raises(ValidationPlatformError):
        _council(admin, family_group, jurisdiction="")
    council = _council(admin, family_group)
    branch = gov.create_body(account=admin, family_group=family_group, parent=council, data={
        "name": "Kumasi branch", "kind": "branch_council", "purpose": "Branch affairs", "jurisdiction": "Kumasi branch only"})
    assert branch.parent == council
    with pytest.raises(ValidationPlatformError):
        gov.dissolve_body(account=admin, body=council, reason="Merging")  # still has an active subsidiary


@pytest.mark.django_db
def test_restricted_bodies_are_hidden_from_non_members(family_group, admin, kofi, esi):
    committee = _council(admin, family_group, name="Dispute committee", kind="committee", visibility="restricted")
    gov.add_body_member(account=admin, body=committee, person=kofi.person, role="chair", basis="Council resolution 3")
    assert gov.can_see_body(gov.Ctx(kofi, family_group), committee)
    assert not gov.can_see_body(gov.Ctx(esi, family_group), committee)
    e = _client("esi", family_group)
    assert e.get(f"/api/v1/governance/bodies/{committee.id}/").status_code in (403, 404)
    assert e.get("/api/v1/governance/bodies/").json() == []


@pytest.mark.django_db
def test_no_hereditary_or_automatic_leadership(family_group, admin, kofi):
    """Nobody holds an office until appointed with a recorded basis (§5.2)."""
    office = _chair(admin, family_group)
    assert office.appointments.count() == 0
    with pytest.raises(ValidationPlatformError):
        gov.appoint(account=admin, office=office, person=kofi.person, basis="")
    a = gov.appoint(account=admin, office=office, person=kofi.person, basis="Election 2026: 14 of 20 votes")
    assert a.ends_on == gov.add_months(a.starts_on, 24) - datetime.timedelta(days=1)


@pytest.mark.django_db
def test_a_title_grants_no_system_access(family_group, admin, kofi):
    """Rule 3: the chairperson gains no permissions and no private data."""
    office = _chair(admin, family_group)
    gov.appoint(account=admin, office=office, person=kofi.person, basis="Elected")
    for code in (gov.PERM_ADMIN, gov.PERM_APPROVE, "d11.documents.view_collective", "d09.tasks.manage_collective"):
        assert not has_permission(account=kofi, family_group=family_group, permission_code=code)
    with pytest.raises(PermissionDeniedError):
        _council(kofi, family_group)


@pytest.mark.django_db
def test_expired_terms_confer_nothing(family_group, admin, kofi):
    office = _chair(admin, family_group)
    start = datetime.date.today() - datetime.timedelta(days=800)
    a = gov.appoint(account=admin, office=office, person=kofi.person, basis="Elected", starts_on=start)
    assert not gov.is_current(a)  # term over, even before the daily task runs
    assert not gov.has_office_power(person=kofi.person, office=office, power="convene_meetings")
    assert gov.expire_terms() == 1
    a.refresh_from_db()
    assert a.status == Appointment.Status.EXPIRED


@pytest.mark.django_db
def test_seats_age_and_term_limits(family_group, admin, kofi, esi):
    office = _chair(admin, family_group, minimum_age=25, max_consecutive_terms=2, term_months=12)
    child = _member("child", family_group, born=datetime.date.today().replace(year=datetime.date.today().year - 16))
    with pytest.raises(ValidationPlatformError):
        gov.appoint(account=admin, office=office, person=child.person, basis="Elected")
    gov.appoint(account=admin, office=office, person=kofi.person, basis="Elected")
    with pytest.raises(ValidationPlatformError):
        gov.appoint(account=admin, office=office, person=esi.person, basis="Elected")  # one seat
    # Two consecutive past terms, then a third is refused.
    second = _chair(admin, family_group, title="Treasurer", max_consecutive_terms=2, term_months=12)
    d = datetime.date.today()
    gov.appoint(account=admin, office=second, person=esi.person, basis="2024", starts_on=d - datetime.timedelta(days=730))
    gov.appoint(account=admin, office=second, person=esi.person, basis="2025", starts_on=d - datetime.timedelta(days=365))
    gov.expire_terms()
    with pytest.raises(ValidationPlatformError, match="consecutive"):
        gov.appoint(account=admin, office=second, person=esi.person, basis="2026", starts_on=d)


@pytest.mark.django_db
def test_acting_appointments_fill_only_vacant_or_suspended_seats(family_group, admin, kofi, esi):
    office = _chair(admin, family_group)
    holder = gov.appoint(account=admin, office=office, person=kofi.person, basis="Elected")
    with pytest.raises(ValidationPlatformError):
        gov.appoint(account=admin, office=office, person=esi.person, kind="acting", basis="Interim")
    gov.set_suspended(account=admin, appointment=holder, suspended=True, reason="On leave")
    acting = gov.appoint(account=admin, office=office, person=esi.person, kind="acting", basis="Interim during leave")
    assert gov.is_current(acting) and not gov.is_current(holder)


@pytest.mark.django_db
def test_delegation_cannot_exceed_the_grantors_authority(family_group, admin, kofi, esi):
    office = _chair(admin, family_group)
    holder = gov.appoint(account=admin, office=office, person=kofi.person, basis="Elected")
    # Not the holder:
    with pytest.raises(PermissionDeniedError):
        gov.delegate_power(account=admin, appointment=holder, recipient=esi.person, powers=["convene_meetings"], purpose="x")
    # A power the office doesn't allow delegating:
    with pytest.raises(PermissionDeniedError):
        gov.delegate_power(account=kofi, appointment=holder, recipient=esi.person, powers=["dissolve_council"], purpose="x")
    link = gov.delegate_power(account=kofi, appointment=holder, recipient=esi.person, powers=["convene_meetings"], purpose="While travelling")
    d = link.delegation
    assert d.basis == "elected_office" and d.may_subdelegate is False
    assert d.expires_at.date() == holder.ends_on + datetime.timedelta(days=1)  # capped at the holder's term
    assert gov.has_office_power(person=esi.person, office=office, power="convene_meetings")
    assert not gov.has_office_power(person=esi.person, office=office, power="sign_correspondence")
    # When the holder's appointment ends, so does the delegation (§10.2).
    gov.end_appointment(account=kofi, appointment=holder, how="resigned", reason="Moving abroad")
    d.refresh_from_db()
    assert d.status == "ended"
    assert not gov.has_office_power(person=esi.person, office=office, power="convene_meetings")


@pytest.mark.django_db
def test_removal_needs_an_administrator_and_a_reason(family_group, admin, kofi):
    office = _chair(admin, family_group)
    a = gov.appoint(account=admin, office=office, person=kofi.person, basis="Elected")
    with pytest.raises(PermissionDeniedError):
        gov.end_appointment(account=kofi, appointment=a, how="removed", reason="x")
    with pytest.raises(ValidationPlatformError):
        gov.end_appointment(account=admin, appointment=a, how="removed", reason="")
    gov.end_appointment(account=admin, appointment=a, how="removed", reason="Resolution 7: breach of conduct code")
    assert a.status == "removed" and a.end_reason.startswith("Resolution 7")


@pytest.mark.django_db
def test_instrument_versions_and_amendments_are_traceable(family_group, admin, approver, kofi):
    constitution = gov.create_instrument(account=admin, family_group=family_group,
                                         data={"kind": "constitution", "title": "Sample Family Constitution", "precedence": 1},
                                         text="Article 1. The family council is elected every two years.")
    v1 = constitution.versions.get(number=1)
    assert constitution.status == "draft"
    gov.submit_version(account=admin, version=v1)
    with pytest.raises(ValidationPlatformError):
        gov.edit_draft(account=admin, version=v1, text="changed after proposing")  # proposals are fixed
    with pytest.raises(PermissionDeniedError):
        gov.approve_version(account=kofi, version=v1, approval_reference="x")
    with pytest.raises(ValidationPlatformError):
        gov.approve_version(account=approver, version=v1, approval_reference="")
    gov.approve_version(account=approver, version=v1, approval_reference="Family assembly, 1 Dec 2026, 31 of 40 in favour")
    constitution.refresh_from_db()
    v1.refresh_from_db()
    assert constitution.status == "in_force" and v1.status == "in_force"
    # Amendment: a new version; v1 stays in force until v2 takes effect.
    v2 = gov.draft_amendment(account=admin, instrument=constitution, text="Article 1. Every three years.", change_summary="Term length")
    with pytest.raises(ValidationPlatformError):
        gov.draft_amendment(account=admin, instrument=constitution, text="x", change_summary="y")  # one open draft at a time
    gov.submit_version(account=admin, version=v2)
    later = datetime.date.today() + datetime.timedelta(days=30)
    gov.approve_version(account=approver, version=v2, approval_reference="Assembly 2027", effective_from=later)
    v1.refresh_from_db()
    assert v1.status == "in_force" and InstrumentVersion.objects.get(id=v2.id).status == "approved"
    assert gov.activate_due_versions(on=later) == 1
    v1.refresh_from_db()
    assert v1.status == "superseded" and v1.text.endswith("every two years.")  # old text preserved
    assert constitution.versions.get(number=2).status == "in_force"
    actions = list(GovernanceEvent.objects.filter(object_id=str(constitution.id)).values_list("action", flat=True))
    assert actions[:3] == ["created", "version_proposed", "version_approved"]


@pytest.mark.django_db
def test_nobody_approves_their_own_constitution(family_group, admin):
    _grant(admin, family_group, gov.PERM_APPROVE)
    charter = gov.create_instrument(account=admin, family_group=family_group,
                                    data={"kind": "charter", "title": "Charter"}, text="Text")
    v = charter.versions.get()
    gov.submit_version(account=admin, version=v)
    with pytest.raises(PermissionDeniedError):
        gov.approve_version(account=admin, version=v, approval_reference="Me")
    # Ordinary policies don't need that separation.
    policy = gov.create_instrument(account=admin, family_group=family_group,
                                   data={"kind": "policy", "title": "Meeting policy"}, text="Text")
    pv = policy.versions.get()
    gov.submit_version(account=admin, version=pv)
    gov.approve_version(account=admin, version=pv, approval_reference="Council minute 4")


@pytest.mark.django_db
def test_drafts_are_not_visible_to_ordinary_members(family_group, admin, approver, kofi):
    i = gov.create_instrument(account=admin, family_group=family_group, data={"kind": "policy", "title": "Draft policy"}, text="Secret plan")
    v = i.versions.get()
    k = gov.Ctx(kofi, family_group)
    assert gov.can_see_instrument(k, i) and not gov.can_see_version(k, v)
    gov.submit_version(account=admin, version=v)
    gov.approve_version(account=approver, version=v, approval_reference="Council")
    v.refresh_from_db()
    assert gov.can_see_version(k, v)


@pytest.mark.django_db
def test_other_families_see_nothing(family_group, other_family, admin):
    _council(admin, family_group)
    outsider = _member("outsider", other_family)
    ctx = gov.Ctx(outsider, family_group)
    assert not ctx.member
    from apps.departments.governance.models import GovernanceBody

    assert not any(gov.can_see_body(ctx, b) for b in GovernanceBody.objects.all())


@pytest.mark.django_db
def test_api_flow(family_group, admin, approver, kofi):
    a = _client("admin", family_group)
    r = a.post("/api/v1/governance/bodies/", {"name": "Council", "kind": "family_council", "purpose": "p", "jurisdiction": "j"}, format="json")
    assert r.status_code == 201, r.content
    body_id = r.json()["id"]
    r = a.post("/api/v1/governance/offices/", {"title": "Secretary", "selection_method": "appointment", "body_id": body_id,
                                                "delegable_powers": ["keep_minutes"]}, format="json")
    office_id = r.json()["id"]
    r = a.post(f"/api/v1/governance/offices/{office_id}/appointments/", {"person_id": str(kofi.person_id), "basis": "Council decision 1"}, format="json")
    assert r.status_code == 201, r.content
    k = _client("kofi", family_group)
    mine = k.get("/api/v1/governance/my-authority/").json()
    assert [o["title"] for o in mine["offices"]] == ["Secretary"]
    assert k.get("/api/v1/governance/my-permissions/").json() == {"administer": False, "approve_instruments": False}
    r = a.post("/api/v1/governance/instruments/", {"kind": "policy", "title": "Minutes policy", "text": "Minutes within 7 days", "body_id": body_id}, format="json")
    vid = r.json()["versions"][0]["id"]
    assert a.post(f"/api/v1/governance/versions/{vid}/", {"action": "submit"}, format="json").status_code == 200
    ap = _client("approver", family_group)
    r = ap.post(f"/api/v1/governance/versions/{vid}/", {"action": "approve", "approval_reference": "Council minute 2"}, format="json")
    assert r.json()["status"] == "in_force"
    history = a.get(f"/api/v1/governance/history/?object_type=Office&object_id={office_id}").json()
    assert [h["action"] for h in history] == ["created", "appointed"]
