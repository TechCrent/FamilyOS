"""D15 Stage 3: assessments, eligibility, care, safeguarding, bereavement, volunteers."""

import datetime
import json

import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.activity.models import ActivityEvent
from apps.platform.authn.services import login_with_password
from apps.platform.authz.services import user_permission_codes
from apps.platform.common.exceptions import ValidationPlatformError
from apps.platform.notifications.models import Notification
from apps.platform.search.models import SearchIndexEntry
from apps.departments.welfare import services as wf
from apps.departments.welfare import stage3
from apps.departments.welfare.models import (
    Assistance,
    CareArrangement,
    EligibilityDecision,
    SafeguardingConcern,
    VolunteerAssignment,
    WelfareCategory,
)
from apps.departments.welfare.visibility import PERM_SAFEGUARDING

PASSWORD = "CorrectHorseBattery1!"
ANSWER = "three-months-behind-at-osu-market"
CORRECTION = "rent-caught-up-after-family-help"
SITUATION = "landlord-notice-private-situation"
CONCERN = "allegation-not-for-the-case-list"
CARE_TASK = "weekday-school-run-and-evening-meal"
CARE_SECRET = "private-note-about-the-household"


def _member(username, family_group, *, name=None):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    person = Person.objects.create(legal_name=name or username.title(), date_of_birth=datetime.date(1980, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _grant(account, family_group, *codes):
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    role = Role.objects.create(
        family_group=family_group, code=f"r-{account.username}-{codes[0]}", name="r", department="D15"
    )
    for code in codes:
        role.permissions.add(Permission.objects.get_or_create(code=code, defaults={"name": code, "department": "D15"})[0])
    RoleAssignment.objects.create(account=account, family_group=family_group, role=role)


def _client(username, family_group):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(
        request=request, username=username, password=PASSWORD,
        device_fingerprint=f"{username}-d", family_group_id=str(family_group.id),
    )
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    client.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return client


def _cat():
    return WelfareCategory.objects.get(family_group=None, code="financial-hardship").id


def _case(account, family_group, *, person=None, details=SITUATION, confidential=False, summary="Help with rent"):
    return wf.create_case(
        account=account, family_group=family_group, category_id=_cat(), summary=summary, details=details,
        beneficiary_person=person, reporting_basis="They asked for it to be recorded." if person and person.id != account.person_id else "",
        confidential=confidential,
    )


@pytest.fixture
def ama(family_group):
    return _member("ama", family_group, name="Ama Mensah")


@pytest.fixture
def kofi(family_group):
    return _member("kofi", family_group, name="Kofi Mensah")


@pytest.fixture
def officer(family_group):
    account = _member("officer", family_group, name="Abena Officer")
    _grant(account, family_group, wf.PERM_OFFICER)
    return account


@pytest.fixture
def officer2(family_group):
    account = _member("officer2", family_group, name="Kwesi Officer")
    _grant(account, family_group, wf.PERM_OFFICER)
    return account


def _template(officer, family_group):
    return stage3.create_template(
        account=officer, family_group=family_group, name="Rent check",
        questions=[{"key": "rent", "prompt": "What is the rent situation?"}],
    )


@pytest.mark.django_db
def test_reporter_at_summary_level_cannot_read_assessment_answers(family_group, ama, kofi, officer):
    case = _case(kofi, family_group, person=ama.person)
    template = _template(officer, family_group)
    officer_client = _client("officer", family_group)
    created = officer_client.post(
        f"/api/v1/welfare/cases/{case.id}/assessments/",
        {"template_id": str(template.id), "answers": {"rent": ANSWER}, "submit": True},
        format="json",
    )
    assert created.status_code == 201, created.content
    assessment_id = created.json()["id"]

    reporter = _client("kofi", family_group).get(f"/api/v1/welfare/cases/{case.id}/assessments/")
    assert reporter.status_code == 200
    body = reporter.json()
    assert ANSWER not in json.dumps(body)
    assert body["can_read_answers"] is False
    assert "answers" not in body["results"][0]

    beneficiary = _client("ama", family_group).get(f"/api/v1/welfare/cases/{case.id}/assessments/").json()
    assert beneficiary["can_read_answers"] is True
    assert beneficiary["results"][0]["answers"]["rent"] == ANSWER

    corrected = officer_client.post(
        f"/api/v1/welfare/cases/{case.id}/assessments/{assessment_id}/corrections/",
        {"answers": {"rent": CORRECTION}, "note": "Checked again with Ama."},
        format="json",
    )
    assert corrected.status_code == 201, corrected.content
    from apps.departments.welfare.models import Assessment

    saved = Assessment.objects.get(id=assessment_id)
    assert saved.answers["rent"] == ANSWER
    assert saved.corrections.get().answers["rent"] == CORRECTION
    hidden = _client("kofi", family_group).get(f"/api/v1/welfare/cases/{case.id}/assessments/").json()
    dumped = json.dumps(hidden)
    assert ANSWER not in dumped and CORRECTION not in dumped
    visible = _client("ama", family_group).get(f"/api/v1/welfare/cases/{case.id}/assessments/").json()
    assert ANSWER in json.dumps(visible) and CORRECTION in json.dumps(visible)


@pytest.mark.django_db
def test_eligibility_does_not_create_assistance(family_group, ama, officer, officer2):
    case = _case(officer, family_group, person=ama.person)
    wf.assign_owner(account=officer, case=case, owner=officer)
    rule = stage3.create_rule(
        account=officer, family_group=family_group, name="Rent support",
        description="Help when rent is overdue.", conditions="Active member, and the need is explained by an officer.",
    )
    status_before = case.status
    assistance_before = Assistance.objects.count()

    decision = stage3.record_decision(
        account=officer2, case=case, rule_id=rule.id, outcome="eligible", reason="The need was explained."
    )
    case.refresh_from_db()
    assert decision.outcome == EligibilityDecision.Outcome.ELIGIBLE
    assert case.status == status_before
    assert Assistance.objects.count() == assistance_before
    assert not Assistance.objects.filter(case=case).exists()

    held = stage3.record_decision(
        account=officer2, case=case, rule_id=rule.id, outcome="insufficient_information",
        reason="The dates of the arrears are still missing.",
    )
    case.refresh_from_db()
    assert held.outcome == "insufficient_information"
    assert case.status == status_before
    assert case.status != "ineligible"
    assert Assistance.objects.filter(case=case).count() == 0

    with pytest.raises(ValidationPlatformError):
        stage3.record_decision(account=officer, case=case, rule_id=rule.id, outcome="ineligible", reason="Owner trying.")
    _grant(ama, family_group, wf.PERM_OFFICER)
    with pytest.raises(ValidationPlatformError):
        stage3.record_decision(account=ama, case=case, rule_id=rule.id, outcome="ineligible", reason="Beneficiary trying.")
    case.refresh_from_db()
    assert case.status == status_before


@pytest.mark.django_db
def test_caregiver_gains_no_permission_code(family_group, ama, officer):
    from apps.platform.authz.models import DelegatedAuthority, RoleAssignment

    yaa = _member("yaa", family_group, name="Yaa Mensah")
    case = _case(officer, family_group, person=ama.person, details=CARE_SECRET)
    before_codes = user_permission_codes(account=yaa, family_group=family_group)
    before_delegations = DelegatedAuthority.objects.count()
    before_roles = RoleAssignment.objects.filter(account=yaa).count()

    with pytest.raises(ValidationPlatformError):
        stage3.arrange_care(
            account=officer, case=case, caregiver_username="yaa", schedule="Weekdays", tasks=CARE_TASK,
            start="2026-11-19", status="active",
        )
    row = stage3.arrange_care(
        account=officer, case=case, caregiver_username="yaa", schedule="Weekdays", tasks=CARE_TASK,
        start="2026-11-19", status="active", consented_by="ama",
    )
    assert row.consented_by_id == ama.id and row.consented_at is not None
    assert user_permission_codes(account=yaa, family_group=family_group) == before_codes
    assert PERM_SAFEGUARDING not in user_permission_codes(account=yaa, family_group=family_group)
    assert wf.PERM_OFFICER not in user_permission_codes(account=yaa, family_group=family_group)
    assert DelegatedAuthority.objects.count() == before_delegations
    assert RoleAssignment.objects.filter(account=yaa).count() == before_roles

    client = _client("yaa", family_group)
    case_response = client.get(f"/api/v1/welfare/cases/{case.id}/")
    assert case_response.status_code == 403
    assert CARE_SECRET.encode() not in case_response.content
    mine = client.get("/api/v1/welfare/care-arrangements/")
    assert mine.status_code == 200
    dumped = mine.content.decode()
    assert CARE_TASK in dumped and CARE_SECRET not in dumped
    assert "notes" not in mine.json()[0]

    ended = stage3.end_care(account=officer, arrangement=row)
    assert CareArrangement.objects.filter(id=ended.id, status="ended").exists()


@pytest.mark.django_db
def test_officer_without_safeguarding_permission_gets_404(family_group, ama, officer, officer2):
    _grant(officer, family_group, PERM_SAFEGUARDING)
    case = _case(officer, family_group, person=ama.person)
    concern = stage3.record_concern(
        account=officer, family_group=family_group, summary=CONCERN, case=case, person_username="ama",
    )
    assert concern.restricted is True
    outsider = _client("officer2", family_group)
    detail = outsider.get(f"/api/v1/welfare/safeguarding/{concern.id}/")
    assert detail.status_code == 404
    assert CONCERN.encode() not in detail.content
    listed = outsider.get("/api/v1/welfare/safeguarding/").json()
    assert CONCERN not in json.dumps(listed)
    cases = outsider.get("/api/v1/welfare/cases/").json()
    assert CONCERN not in json.dumps(cases)
    for note in Notification.objects.filter(recipient=ama):
        assert CONCERN not in note.body and CONCERN not in note.title and CONCERN not in note.locked_preview
    assert not Notification.objects.filter(body__icontains=CONCERN).exists()


@pytest.mark.django_db
def test_recorder_cannot_close_their_own_concern(family_group, ama, officer, officer2):
    _grant(officer, family_group, PERM_SAFEGUARDING)
    _grant(officer2, family_group, PERM_SAFEGUARDING)
    concern = stage3.record_concern(
        account=officer, family_group=family_group, summary=CONCERN, person_username="ama",
    )
    recorder = _client("officer", family_group)
    reviewer = _client("officer2", family_group)
    url = f"/api/v1/welfare/safeguarding/{concern.id}/close/"
    refused = recorder.post(url, {"note": "I recorded it, so I will close it."}, format="json")
    assert refused.status_code == 400
    concern.refresh_from_db()
    assert concern.status == SafeguardingConcern.Status.RECORDED
    missing = reviewer.post(url, {"note": "  "}, format="json")
    assert missing.status_code == 400
    closed = reviewer.post(url, {"note": "Reviewed with a second officer. No further family action."}, format="json")
    assert closed.status_code == 200, closed.content
    concern.refresh_from_db()
    assert concern.status == "closed" and concern.closed_by_id == officer2.id
    assert concern.closure_note.startswith("Reviewed")
    for note in Notification.objects.all():
        assert CONCERN not in (note.body or "") and CONCERN not in (note.title or "")


@pytest.mark.django_db
def test_volunteer_assignment_does_not_include_situation_notes(family_group, ama, kofi, officer):
    case = _case(officer, family_group, person=ama.person, details=SITUATION)
    status_before = case.status
    volunteer = stage3.register_volunteer(
        account=officer, family_group=family_group, username="kofi", roles="Driving and school runs",
        availability="Weekday afternoons", skills="Driving",
    )
    assigned = _client("officer", family_group).post(
        f"/api/v1/welfare/cases/{case.id}/volunteers/",
        {"volunteer_id": str(volunteer.id), "role": "school run"},
        format="json",
    )
    assert assigned.status_code == 201, assigned.content
    assert SITUATION not in assigned.content.decode()
    assert assigned.json()["case_reference"] == case.reference
    assert assigned.json()["summary_only"] is True

    seen = _client("kofi", family_group).get("/api/v1/welfare/volunteer-assignments/")
    assert seen.status_code == 200
    dumped = seen.content.decode()
    assert SITUATION not in dumped
    assert seen.json()[0]["role"] == "school run"
    assert "details" not in seen.json()[0] and "notes" not in seen.json()[0]

    case_body = _client("kofi", family_group).get(f"/api/v1/welfare/cases/{case.id}/").json()
    assert case_body["my_access"] == "general"
    assert SITUATION not in json.dumps(case_body)
    assert "details" not in case_body
    case.refresh_from_db()
    assert case.status == status_before
    assert Assistance.objects.filter(case=case).count() == 0
    assert user_permission_codes(account=kofi, family_group=family_group) == set()

    secret = _case(officer, family_group, person=ama.person, confidential=True, details="hidden-confidential-case")
    secret.owner = officer
    secret.save(update_fields=["owner", "updated_at"])
    with pytest.raises(ValidationPlatformError):
        stage3.assign_volunteer(account=officer, case=secret, volunteer_id=volunteer.id, role="errand")
    assert not VolunteerAssignment.objects.filter(case=secret).exists()


@pytest.mark.django_db
def test_notification_body_has_no_assessment_text(family_group, ama, officer, officer2):
    case = _case(officer, family_group, person=ama.person)
    wf.assign_owner(account=officer, case=case, owner=officer)
    template = _template(officer, family_group)
    before = list(Notification.objects.values_list("id", flat=True))
    created = _client("officer2", family_group).post(
        f"/api/v1/welfare/cases/{case.id}/assessments/",
        {"template_id": str(template.id), "answers": {"rent": ANSWER}, "submit": True},
        format="json",
    )
    assert created.status_code == 201, created.content
    fresh = Notification.objects.exclude(id__in=before)
    assert fresh.exists()
    for note in fresh:
        assert note.body == ""
        assert ANSWER not in note.body and ANSWER not in note.title and ANSWER not in note.locked_preview
        assert note.locked_preview == "Welfare update"
    assert not SearchIndexEntry.objects.filter(indexed_text__icontains=ANSWER).exists()
    assert not ActivityEvent.objects.filter(summary__icontains=ANSWER).exists()
    assert not ActivityEvent.objects.filter(title__icontains=ANSWER).exists()


@pytest.mark.django_db
def test_cross_family_isolation(family_group, other_family, ama, kofi, officer):
    from apps.departments.families.models import FamilyMembership

    case = _case(officer, family_group, person=ama.person, details=SITUATION)
    template = _template(officer, family_group)
    stage3.create_assessment(
        account=officer, case=case, template_id=template.id, answers={"rent": ANSWER}, submit=True
    )
    rule = stage3.create_rule(
        account=officer, family_group=family_group, name="Family support", description="", conditions="Member of this family."
    )
    _grant(officer, family_group, PERM_SAFEGUARDING)
    concern = stage3.record_concern(account=officer, family_group=family_group, summary=CONCERN, person_username="kofi")
    volunteer = stage3.register_volunteer(account=officer, family_group=family_group, username="kofi", roles="Cooking")
    elder = _member("elder", family_group, name="Nana Efua")
    membership = FamilyMembership.objects.get(family_group=family_group, person=elder.person)
    elder.person.is_deceased = True
    elder.person.save(update_fields=["is_deceased", "updated_at"])
    membership.status = FamilyMembership.MembershipStatus.DECEASED
    membership.save(update_fields=["status", "updated_at"])
    identity_before = (elder.person.legal_name, elder.person.is_deceased, elder.person.date_of_death)
    support = stage3.record_bereavement(
        account=officer, case=case, membership_id=membership.id, kind="practical", notes="Collect the photographs.",
    )
    elder.person.refresh_from_db()
    assert (elder.person.legal_name, elder.person.is_deceased, elder.person.date_of_death) == identity_before

    living = FamilyMembership.objects.get(family_group=family_group, person=kofi.person)
    with pytest.raises(ValidationPlatformError):
        stage3.record_bereavement(account=officer, case=case, membership_id=living.id, kind="gathering", notes="no")
    kofi.person.refresh_from_db()
    assert kofi.person.is_deceased is False

    ama_view = _client("ama", family_group).get(f"/api/v1/welfare/cases/{case.id}/bereavement/").json()
    assert "Collect the photographs." not in json.dumps(ama_view)
    officer_view = _client("officer", family_group).get(f"/api/v1/welfare/cases/{case.id}/bereavement/").json()
    assert officer_view["results"][0]["notes"] == "Collect the photographs."
    assert officer_view["results"][0]["membership_id"] == str(support.membership_id)

    assert _client("kofi", family_group).get("/api/v1/welfare/assessment-templates/").status_code == 404

    outsider = _member("outsider", other_family)
    _grant(outsider, other_family, wf.PERM_OFFICER, PERM_SAFEGUARDING)
    client = _client("outsider", other_family)
    assert client.get(f"/api/v1/welfare/assessment-templates/{template.id}/").status_code == 404
    assert client.get(f"/api/v1/welfare/cases/{case.id}/assessments/").status_code == 404
    assert client.get(f"/api/v1/welfare/safeguarding/{concern.id}/").status_code == 404
    assert client.get(f"/api/v1/welfare/volunteers/{volunteer.id}/").status_code == 404
    assert client.get(f"/api/v1/welfare/cases/{case.id}/bereavement/").status_code == 404
    assert str(template.id) not in json.dumps(client.get("/api/v1/welfare/assessment-templates/").json())
    assert str(rule.id) not in json.dumps(client.get("/api/v1/welfare/eligibility-rules/").json())
    assert client.get("/api/v1/welfare/safeguarding/").json() == []
    assert ANSWER not in json.dumps(client.get("/api/v1/welfare/cases/").json())
