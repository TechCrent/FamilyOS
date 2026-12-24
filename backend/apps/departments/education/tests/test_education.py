"""D16 Stage 1 (spec §4-7, §24, §30 business rules)."""

import datetime

import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.departments.education import services as ed
from apps.platform.search.models import SearchIndexEntry

PASSWORD = "CorrectHorseBattery1!"


def _member(username, family_group, born=datetime.date(1995, 1, 1)):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    person = Person.objects.create(legal_name=username.title(), date_of_birth=born)
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _grant(account, family_group, code):
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    role = Role.objects.create(family_group=family_group, code=f"r-{account.username}-{code}", name=code, department="D16")
    role.permissions.add(Permission.objects.get_or_create(code=code, defaults={"name": code, "department": "D16"})[0])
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
def efua(family_group):
    return _member("efua", family_group)


@pytest.fixture
def kofi(family_group):
    return _member("kofi", family_group)


@pytest.fixture
def uni(family_group, efua):
    return ed.create_institution(account=efua, family_group=family_group, data={"name": "University of Ghana", "kind": "university", "country": "Ghana"})


def _enrol(account, family_group, person, inst, **kw):
    return ed.create_enrolment(account=account, family_group=family_group, person=person, institution=inst,
                               data={"programme_name": "BSc Computer Science", **kw.pop("data", {})}, **kw)


@pytest.mark.django_db
def test_records_are_private_by_default_even_from_family_leadership(family_group, efua, kofi, uni):
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    boss = _member("boss", family_group)
    role = Role.objects.create(family_group=family_group, code="lead", name="Lead", department="D01")
    for code in ("d01.admin", "d14.governance.administer", "d02.members.manage"):
        role.permissions.add(Permission.objects.get_or_create(code=code, defaults={"name": code, "department": "D01"})[0])
    RoleAssignment.objects.create(account=boss, family_group=family_group, role=role)
    e = _enrol(efua, family_group, efua.person, uni, status="active")
    for viewer in (kofi, boss):
        assert not ed.view_of(account=viewer, person=efua.person, family_group=family_group).any
    assert _client("boss", family_group).get(f"/api/v1/education/profiles/{efua.person_id}/").status_code in (403, 404)
    assert _client("boss", family_group).get(f"/api/v1/education/enrolments/{e.id}/").status_code in (403, 404)
    assert not SearchIndexEntry.objects.filter(department="D16").exists()


@pytest.mark.django_db
def test_selective_family_visibility_and_shares(family_group, efua, kofi, uni):
    current = _enrol(efua, family_group, efua.person, uni, status="active", data={"notes": "Struggling with maths"})
    done = _enrol(efua, family_group, efua.person, uni, status="active", data={"programme_name": "Short course"})
    ed.change_status(account=efua, enrolment=done, status="completed", on=datetime.date(2025, 6, 1))
    ed.update_profile(account=efua, person=efua.person, family_group=family_group, changes={"family_visible_sections": ["current_study"]})
    view = ed.view_of(account=kofi, person=efua.person, family_group=family_group)
    assert view.sections == {"current_study"} and not view.full
    assert [e.id for e in ed.visible_enrolments(view=view, person=efua.person, family_group=family_group)] == [current.id]
    r = _client("kofi", family_group).get(f"/api/v1/education/profiles/{efua.person_id}/").json()
    assert "notes" not in r["enrolments"][0]  # notes are only for the person
    # A share adds qualifications for Kofi only, and can be revoked.
    share = ed.share_profile(account=efua, person=efua.person, family_group=family_group, recipient=kofi, sections=["qualifications"])
    view = ed.view_of(account=kofi, person=efua.person, family_group=family_group)
    assert {e.id for e in ed.visible_enrolments(view=view, person=efua.person, family_group=family_group)} == {current.id, done.id}
    ed.revoke_share(account=efua, person=efua.person, family_group=family_group, share_id=share.id)
    assert ed.view_of(account=kofi, person=efua.person, family_group=family_group).sections == {"current_study"}
    with pytest.raises(PermissionDeniedError):
        ed.share_profile(account=kofi, person=efua.person, family_group=family_group, recipient=kofi, sections=["history"])


@pytest.mark.django_db
def test_admission_enrolment_and_completion_are_distinct(family_group, efua, uni):
    e = _enrol(efua, family_group, efua.person, uni, status="application_submitted")
    with pytest.raises(ValidationPlatformError):
        ed.change_status(account=efua, enrolment=e, status="completed", on=datetime.date.today())  # admission isn't completion
    with pytest.raises(ValidationPlatformError):
        _enrol(efua, family_group, efua.person, uni, status="graduated")
    ed.change_status(account=efua, enrolment=e, status="admitted", on=datetime.date(2024, 8, 1))
    ed.change_status(account=efua, enrolment=e, status="enrolled", on=datetime.date(2024, 9, 1))
    ed.change_status(account=efua, enrolment=e, status="active")
    with pytest.raises(ValidationPlatformError, match="completion date"):
        ed.change_status(account=efua, enrolment=e, status="completed")
    with pytest.raises(ValidationPlatformError, match="reason"):
        ed.change_status(account=efua, enrolment=e, status="suspended")
    ed.change_status(account=efua, enrolment=e, status="completed", on=datetime.date(2028, 6, 30))
    ed.change_status(account=efua, enrolment=e, status="graduated")
    assert e.admitted_on == datetime.date(2024, 8, 1) and e.starts_on == datetime.date(2024, 9, 1)
    statuses = [h.changes["status"][1] for h in e.history.filter(action="status_changed")]
    assert statuses == ["admitted", "enrolled", "active", "completed", "graduated"]


@pytest.mark.django_db
def test_concurrent_programmes_and_history_survive(family_group, efua, uni):
    school = ed.create_institution(account=efua, family_group=family_group, data={"name": "Achimota School", "kind": "secondary", "country": "Ghana"})
    old = _enrol(efua, family_group, efua.person, school, status="active", data={"programme_name": "WASSCE"})
    ed.change_status(account=efua, enrolment=old, status="completed", on=datetime.date(2014, 6, 1))
    a = _enrol(efua, family_group, efua.person, uni, status="active")
    b = _enrol(efua, family_group, efua.person, uni, status="active", data={"programme_name": "Evening French"})
    view = ed.view_of(account=efua, person=efua.person, family_group=family_group)
    assert {x.id for x in ed.visible_enrolments(view=view, person=efua.person, family_group=family_group)} == {old.id, a.id, b.id}


@pytest.mark.django_db
def test_institutions_are_reused_not_duplicated(family_group, efua, kofi, uni):
    with pytest.raises(ValidationPlatformError):
        ed.create_institution(account=kofi, family_group=family_group, data={"name": "university of ghana", "kind": "university", "country": "ghana"})
    with pytest.raises(PermissionDeniedError):
        ed.update_institution(account=kofi, institution=uni, data={"name": "UG"})
    _grant(kofi, family_group, ed.PERM_MANAGE_INSTITUTIONS)
    ed.update_institution(account=kofi, institution=uni, data={"city": "Legon"})


@pytest.mark.django_db
def test_verification_is_independent_and_reset_by_changes(family_group, efua, kofi, uni):
    """Rules 3, 7, 18."""
    e = _enrol(efua, family_group, efua.person, uni, status="active")
    _grant(efua, family_group, ed.PERM_VERIFY)
    with pytest.raises(PermissionDeniedError):
        ed.verify(account=efua, enrolment=e, note="I promise")  # nobody verifies their own
    _grant(kofi, family_group, ed.PERM_VERIFY)
    with pytest.raises(PermissionDeniedError):
        ed.verify(account=kofi, enrolment=e, note="x")  # hasn't been shown it
    ed.share_profile(account=efua, person=efua.person, family_group=family_group, recipient=kofi, sections=["history"])
    with pytest.raises(ValidationPlatformError):
        ed.verify(account=kofi, enrolment=e, note="")
    ed.verify(account=kofi, enrolment=e, note="Saw the original admission letter")
    assert e.verification == "verified" and e.verified_by == kofi
    # Changing a key fact afterwards returns it to unverified.
    ed.update_enrolment(account=efua, enrolment=e, changes={"award": "First Class"})
    assert e.verification == "self_reported" and e.verified_by is None
    ed.update_enrolment(account=efua, enrolment=e, changes={"notes": "Private note"})  # not a key fact
    assert e.history.filter(action="updated").count() == 2


@pytest.mark.django_db
def test_parents_act_only_through_delegation_which_ends_at_18(family_group, kofi, uni):
    from apps.platform.authz.authority import grant_delegation

    today = datetime.date.today()
    child = _member("child", family_group, born=today.replace(year=today.year - 12))
    assert not ed.view_of(account=kofi, person=child.person, family_group=family_group).any
    with pytest.raises(PermissionDeniedError):
        _enrol(kofi, family_group, child.person, uni, status="active")
    grant_delegation(
        family_group=family_group, represented=child.person, representative=kofi.person, basis="parental_authority",
        granted_by=kofi, scopes=[{"department": "D16", "resource_type": "EducationRecord", "permitted_actions": ["view", "edit"]}],
    )
    from apps.platform.authz.models import DelegatedAuthority

    DelegatedAuthority.objects.update(status="approved")
    e = _enrol(kofi, family_group, child.person, uni, status="active", data={"programme_name": "JHS 1"})
    assert ed.view_of(account=kofi, person=child.person, family_group=family_group).edit
    assert e.person_id == child.person_id


@pytest.mark.django_db
def test_other_families_see_nothing(family_group, other_family, efua, uni):
    _enrol(efua, family_group, efua.person, uni, status="active")
    ed.update_profile(account=efua, person=efua.person, family_group=family_group, changes={"family_visible_sections": ["history"]})
    outsider = _member("outsider", other_family)
    assert not ed.view_of(account=outsider, person=efua.person, family_group=family_group).any
    assert not ed.view_of(account=outsider, person=efua.person, family_group=other_family).any


@pytest.mark.django_db
def test_api_flow(family_group, efua, kofi):
    c = _client("efua", family_group)
    inst = c.post("/api/v1/education/institutions/", {"name": "Sample University", "kind": "university", "country": "Ghana"}, format="json").json()
    prog = c.post(f"/api/v1/education/institutions/{inst['id']}/programmes/", {"name": "BSc Nursing", "qualification_type": "bachelors"}, format="json").json()
    r = c.post("/api/v1/education/profiles/me/enrolments/", {"institution_id": inst["id"], "programme_id": prog["id"],
                                                             "status": "active", "starts_on": "2025-09-01"}, format="json")
    assert r.status_code == 201, r.content
    eid = r.json()["id"]
    assert r.json()["programme_name"] == "BSc Nursing" and r.json()["verification"] == "self_reported"
    assert c.patch("/api/v1/education/profiles/me/", {"current_status": "tertiary", "family_visible_sections": ["current_study"]}, format="json").status_code == 200
    k = _client("kofi", family_group)
    people = k.get("/api/v1/education/people/").json()
    assert sorted(p["name"] for p in people) == ["Efua", "Kofi"]  # Efua's shared section, and Kofi's own profile
    seen = k.get(f"/api/v1/education/profiles/{efua.person_id}/").json()
    assert seen["current_status"] == "tertiary" and seen["enrolments"][0]["programme_name"] == "BSc Nursing"
    assert k.get(f"/api/v1/education/enrolments/{eid}/history/").status_code == 403
    assert [h["action"] for h in c.get(f"/api/v1/education/enrolments/{eid}/history/").json()] == ["created"]
