"""D15 Stage 1 (spec §3-5, §9.1, §22-23, §28 business rules)."""

import datetime

import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.audit.models import AuditRecord
from apps.platform.authn.services import login_with_password
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification
from apps.platform.search.models import SearchIndexEntry
from apps.departments.welfare import services as wf
from apps.departments.welfare.models import CaseEvent, WelfareCategory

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

    role = Role.objects.create(family_group=family_group, code=f"r-{account.username}-{len(codes)}-{codes[0]}", name="r", department="D15")
    for code in codes:
        role.permissions.add(Permission.objects.get_or_create(code=code, defaults={"name": code, "department": "D15"})[0])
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


def _cat(code="financial-hardship"):
    return WelfareCategory.objects.get(family_group=None, code=code).id


@pytest.fixture
def ama(family_group):
    return _member("ama", family_group)


@pytest.fixture
def officer(family_group):
    o = _member("officer", family_group)
    _grant(o, family_group, wf.PERM_OFFICER)
    return o


@pytest.fixture
def officer2(family_group):
    o = _member("officer2", family_group)
    _grant(o, family_group, wf.PERM_OFFICER)
    return o


@pytest.fixture
def approver(family_group):
    a = _member("approver", family_group)
    _grant(a, family_group, wf.PERM_APPROVE)
    return a


@pytest.fixture
def kofi(family_group):
    return _member("kofi", family_group)


def _level(account, family_group, case):
    return wf.access(wf.Ctx(account, family_group), case).level


@pytest.mark.django_db
def test_eighteen_categories_seeded():
    assert WelfareCategory.objects.filter(family_group=None, is_system=True).count() == 18


@pytest.mark.django_db
def test_cases_are_private_by_default(family_group, ama, officer, kofi):
    """Rules 1-2 and §22.3: family membership, family administration and every
    unrelated permission give nothing."""
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    boss = _member("boss", family_group)
    role = Role.objects.create(family_group=family_group, code="family-admin", name="Admin", department="D01")
    for code in ("d01.admin", "d02.members.manage", "d14.governance.administer", wf.PERM_ADMIN):
        role.permissions.add(Permission.objects.get_or_create(code=code, defaults={"name": code, "department": "D01"})[0])
    RoleAssignment.objects.create(account=boss, family_group=family_group, role=role)

    case = wf.create_case(account=ama, family_group=family_group, category_id=_cat(), summary="Rent arrears",
                          details="Landlord gave notice; owes 3 months", confidential=True)
    assert case.reference.startswith(f"WC-{datetime.date.today().year}-") and case.status == "submitted"
    assert _level(ama, family_group, case) == "full"  # the beneficiary
    assert _level(kofi, family_group, case) is None  # another member
    assert _level(officer, family_group, case) is None  # confidential: officers only once assigned
    # A welfare administrator sees only enough to make sure someone owns it.
    assert _level(boss, family_group, case) == "metadata"
    b = _client("boss", family_group).get(f"/api/v1/welfare/cases/{case.id}/").json()
    assert "summary" not in b and "details" not in b
    k = _client("kofi", family_group)
    assert k.get("/api/v1/welfare/cases/").json() == []
    # Never in shared search.
    assert not SearchIndexEntry.objects.filter(object_type="WelfareCase").exists()


@pytest.mark.django_db
def test_officers_see_non_confidential_cases_and_reporters_see_only_the_summary(family_group, ama, officer, kofi):
    case = wf.create_case(account=kofi, family_group=family_group, category_id=_cat("food-insecurity"),
                          summary="Ama's household short of food", details="Lost job last month",
                          beneficiary_person=ama.person, reporting_basis="Neighbour and cousin; Ama asked me to")
    assert _level(officer, family_group, case) == "full"
    assert _level(kofi, family_group, case) == "general"  # the reporter
    r = _client("kofi", family_group).get(f"/api/v1/welfare/cases/{case.id}/").json()
    assert r["summary"] and "details" not in r
    assert Notification.objects.filter(recipient=ama, source_object_id=str(case.id)).exists()
    officer_note = Notification.objects.get(recipient=officer, source_object_id=str(case.id))
    assert "Lost job" not in officer_note.title


@pytest.mark.django_db
def test_raising_a_case_for_someone_else_needs_a_basis(family_group, ama, kofi):
    with pytest.raises(ValidationPlatformError):
        wf.create_case(account=kofi, family_group=family_group, category_id=_cat(), summary="x", beneficiary_person=ama.person)


@pytest.mark.django_db
def test_every_active_case_needs_an_owner_and_owners_are_officers(family_group, ama, officer, kofi):
    case = wf.create_case(account=ama, family_group=family_group, category_id=_cat(), summary="Fees due")
    with pytest.raises(PermissionDeniedError):
        wf.change_status(account=ama, case=case, status="under_assessment")
    wf.change_status(account=officer, case=case, status="awaiting_review")
    with pytest.raises(ValidationPlatformError, match="owner"):
        wf.change_status(account=officer, case=case, status="under_assessment")
    with pytest.raises(ValidationPlatformError):
        wf.assign_owner(account=officer, case=case, owner=kofi)  # not a welfare officer
    wf.assign_owner(account=officer, case=case, owner=officer)
    wf.change_status(account=officer, case=case, status="under_assessment")
    assert case.status == "under_assessment"


@pytest.mark.django_db
def test_approval_is_separate_from_case_ownership(family_group, ama, officer, approver):
    """§9.1 and rule 3: a request is not an approval; the owner can't approve."""
    _grant(officer, family_group, wf.PERM_APPROVE)
    case = wf.create_case(account=ama, family_group=family_group, category_id=_cat(), summary="School fees")
    wf.assign_owner(account=officer, case=case, owner=officer)
    for status in ("under_assessment", "eligible", "awaiting_approval"):
        wf.change_status(account=officer, case=case, status=status)
    with pytest.raises(PermissionDeniedError):
        wf.change_status(account=officer, case=case, status="approved")  # the owner
    with pytest.raises(PermissionDeniedError):
        wf.change_status(account=ama, case=case, status="approved")  # the beneficiary
    wf.change_status(account=approver, case=case, status="approved")
    assert case.status == "approved"
    wf.change_status(account=officer, case=case, status="assistance_in_progress")
    with pytest.raises(ValidationPlatformError, match="outcome"):
        wf.change_status(account=officer, case=case, status="resolved")
    wf.change_status(account=officer, case=case, status="resolved", outcome="Fees paid by the education fund")
    statuses = list(case.events.filter(action="status_changed").values_list("to_status", flat=True))
    assert statuses == ["submitted", "under_assessment", "eligible", "awaiting_approval", "approved", "assistance_in_progress", "resolved"]


@pytest.mark.django_db
def test_emergencies_skip_straight_to_help(family_group, ama, officer):
    case = wf.create_case(account=ama, family_group=family_group, category_id=_cat("domestic-emergency"),
                          summary="House fire", urgency="emergency")
    wf.assign_owner(account=officer, case=case, owner=officer)
    wf.change_status(account=officer, case=case, status="assistance_in_progress")
    assert case.status == "assistance_in_progress"
    routine = wf.create_case(account=ama, family_group=family_group, category_id=_cat(), summary="Routine")
    wf.assign_owner(account=officer, case=routine, owner=officer)
    with pytest.raises(ValidationPlatformError):
        wf.change_status(account=officer, case=routine, status="assistance_in_progress")


@pytest.mark.django_db
def test_notes_keep_reported_and_verified_apart_and_corrections_keep_the_original(family_group, ama, officer):
    case = wf.create_case(account=ama, family_group=family_group, category_id=_cat(), summary="Medical bills")
    wf.assign_owner(account=officer, case=case, owner=officer)
    first = wf.add_note(account=officer, case=case, text="Bill is 2,000", source="reported", source_detail="Ama by phone")
    with pytest.raises(ValidationPlatformError):
        wf.add_note(account=officer, case=case, text="Bill is 2,400", source="verified")  # say what verified it
    wf.add_note(account=officer, case=case, text="Bill is 2,400", source="verified", source_detail="Hospital invoice", corrects=first)
    internal = wf.add_note(account=officer, case=case, text="Safeguarding concern noted", internal=True)
    texts = [n.text for n in case.notes.all()]
    assert "Bill is 2,000" in texts and "Bill is 2,400" in texts  # original kept
    ama_view = wf.visible_notes(acc=wf.access(wf.Ctx(ama, family_group), case), case=case)
    assert internal.id not in {n.id for n in ama_view} and len(ama_view) == 2
    # The beneficiary can add their own account, never an internal note.
    own = wf.add_note(account=ama, case=case, text="It is 2,400 now", internal=True)
    assert own.source == "beneficiary" and own.internal is False


@pytest.mark.django_db
def test_participants_get_only_the_access_they_were_given(family_group, ama, officer, kofi):
    case = wf.create_case(account=ama, family_group=family_group, category_id=_cat(), summary="Rent", details="Private detail", confidential=True)
    # A confidential case: an administrator would assign the owner; set it directly here.
    from apps.departments.welfare.models import WelfareCase

    WelfareCase.objects.filter(id=case.id).update(owner=officer)
    case.refresh_from_db()
    wf.add_participant(account=officer, case=case, participant=kofi, access_level="general", role="supporter")
    assert _level(kofi, family_group, case) == "general"
    r = _client("kofi", family_group).get(f"/api/v1/welfare/cases/{case.id}/").json()
    assert "details" not in r
    with pytest.raises(PermissionDeniedError):
        wf.add_note(account=kofi, case=case, text="x")


@pytest.mark.django_db
def test_emergency_access_is_read_only_and_recorded(family_group, ama, kofi):
    from apps.platform.authz.authority import request_emergency_access

    _grant(kofi, family_group, "d13.emergency_access.request")
    case = wf.create_case(account=ama, family_group=family_group, category_id=_cat("medical-coordination"),
                          summary="Hospitalised", details="Allergic to penicillin", confidential=True)
    assert _level(kofi, family_group, case) is None
    request_emergency_access(
        account=kofi, family_group=family_group, department="D15", resource_type="WelfareCase",
        resource_id=str(case.id), justification="Ama unconscious; hospital asking about allergies",
        verification_method="Called hospital switchboard", duration=datetime.timedelta(hours=2),
    )
    r = _client("kofi", family_group).get(f"/api/v1/welfare/cases/{case.id}/").json()
    assert r["via_emergency_access"] is True and r["details"] == "Allergic to penicillin"
    assert CaseEvent.objects.filter(case=case, action="viewed_under_emergency_access", via_emergency_access=True).exists()
    with pytest.raises(PermissionDeniedError):
        wf.change_status(account=kofi, case=case, status="declined", reason="x")


@pytest.mark.django_db
def test_audit_and_history_hold_no_welfare_content(family_group, ama, officer):
    case = wf.create_case(account=ama, family_group=family_group, category_id=_cat(), summary="Debt",
                          details="Owes the loan shark 5000")
    wf.assign_owner(account=officer, case=case, owner=officer)
    wf.update_case(account=officer, case=case, changes={"details": "Owes 6000 now"})
    for record in AuditRecord.objects.filter(department="D15"):
        blob = f"{record.summary} {record.before} {record.after} {record.metadata}"
        assert "loan shark" not in blob and "6000" not in blob
    assert case.events.filter(action="updated", reason="details").exists()


@pytest.mark.django_db
def test_drafts_belong_to_the_reporter(family_group, ama, officer):
    case = wf.create_case(account=ama, family_group=family_group, category_id=_cat(), summary="Thinking", submit=False)
    assert case.status == "draft"
    assert _level(officer, family_group, case) is None
    wf.change_status(account=ama, case=case, status="submitted")
    assert _level(officer, family_group, case) == "full"


@pytest.mark.django_db
def test_other_families_see_nothing(family_group, other_family, ama):
    case = wf.create_case(account=ama, family_group=family_group, category_id=_cat(), summary="x")
    outsider = _member("outsider", other_family)
    _grant(outsider, other_family, wf.PERM_OFFICER)
    assert wf.access(wf.Ctx(outsider, family_group), case).level is None
    assert wf.visible_cases(account=outsider, family_group=family_group) == []


@pytest.mark.django_db
def test_api_flow(family_group, ama, officer):
    a = _client("ama", family_group)
    cats = a.get("/api/v1/welfare/categories/").json()
    r = a.post("/api/v1/welfare/cases/", {"category_id": cats[0]["id"], "summary": "Need help with rent", "details": "Two months behind"}, format="json")
    assert r.status_code == 201, r.content
    cid = r.json()["id"]
    o = _client("officer", family_group)
    assert o.post(f"/api/v1/welfare/cases/{cid}/owner/", {"username": "officer"}, format="json").status_code == 200
    assert o.post(f"/api/v1/welfare/cases/{cid}/status/", {"status": "under_assessment"}, format="json").json()["status"] == "under_assessment"
    assert o.post(f"/api/v1/welfare/cases/{cid}/notes/", {"text": "Spoke to Ama", "source": "beneficiary"}, format="json").status_code == 201
    history = a.get(f"/api/v1/welfare/cases/{cid}/history/").json()
    assert [h["action"] for h in history][:3] == ["created", "status_changed", "owner_assigned"]
