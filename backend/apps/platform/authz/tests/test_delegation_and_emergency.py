"""Shared delegated-authority and emergency-access primitives.

specs/platform-delegated-authority-and-emergency-access.md §2-§4.
"""

import datetime

import pytest
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import APIClient

from apps.platform.audit.models import AuditRecord
from apps.platform.authz import authority
from apps.platform.authz.models import DelegatedAuthority
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

TODAY = datetime.date.today()


def _years_ago(years, days=0):
    try:
        d = TODAY.replace(year=TODAY.year - years)
    except ValueError:
        d = TODAY.replace(year=TODAY.year - years, day=28)
    return d - datetime.timedelta(days=days)


def _member(username, family_group, dob):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    person = Person.objects.create(legal_name=username.title(), date_of_birth=dob)
    account = UserAccount.objects.create_user(
        username=username, password="CorrectHorseBattery1!", person=person
    )
    FamilyMembership.objects.create(
        family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE
    )
    return account


def _grant_perm(account, family_group, code):
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    perm, _ = Permission.objects.get_or_create(code=code, defaults={"name": code, "department": "D13"})
    role = Role.objects.create(
        family_group=family_group, code=f"r-{account.username}-{code}", name=code, department="D13"
    )
    role.permissions.add(perm)
    RoleAssignment.objects.create(account=account, family_group=family_group, role=role)


SCOPES = [
    {"department": "D03", "resource_type": "SocialRelationship", "permitted_actions": ["view", "edit"]},
    {"department": "D08", "resource_type": "CalendarEvent", "permitted_actions": ["view"]},
]


@pytest.fixture
def people(family_group):
    adult = _member("adult", family_group, _years_ago(40))
    helper = _member("helper", family_group, _years_ago(35))
    approver = _member("approver", family_group, _years_ago(50))
    _grant_perm(approver, family_group, authority.PERM_APPROVE_DELEGATIONS)
    return adult, helper, approver


def _check(account, represented, family_group, dept="D03", rtype="SocialRelationship", action="view", at=None):
    return authority.has_delegated_authority(
        representative_account=account, represented_person=represented, family_group=family_group,
        department=dept, resource_type=rtype, action=action, at=at,
    )


# ---- delegation ----------------------------------------------------------------


@pytest.mark.django_db
def test_adult_granting_own_delegation_is_approved_immediately(family_group, people):
    adult, helper, _ = people
    d = authority.grant_delegation(
        family_group=family_group, represented=adult.person, representative=helper.person,
        basis="informal_family", scopes=SCOPES, granted_by=adult,
    )
    assert d.status == DelegatedAuthority.Status.APPROVED
    assert _check(helper, adult.person, family_group)
    assert _check(helper, adult.person, family_group, "D08", "CalendarEvent", "view")
    assert AuditRecord.objects.filter(action="delegation.granted", object_id=str(d.id)).exists()


@pytest.mark.django_db
def test_scope_and_action_and_restriction_are_enforced(family_group, people):
    adult, helper, _ = people
    authority.grant_delegation(
        family_group=family_group, represented=adult.person, representative=helper.person,
        basis="informal_family", scopes=SCOPES, granted_by=adult,
        restricted_actions=["D03:SocialRelationship:edit"],
    )
    assert not _check(helper, adult.person, family_group, action="delete")      # not permitted
    assert not _check(helper, adult.person, family_group, action="edit")        # explicitly denied
    assert not _check(helper, adult.person, family_group, "D07", "FinancialEntity")  # other dept
    assert not _check(helper, adult.person, family_group, "D08", "CalendarEvent", "edit")


@pytest.mark.django_db
def test_revoking_ends_every_scope_at_once(family_group, people):
    adult, helper, _ = people
    d = authority.grant_delegation(
        family_group=family_group, represented=adult.person, representative=helper.person,
        basis="informal_family", scopes=SCOPES, granted_by=adult,
    )
    authority.revoke_delegation(delegation=d, actor=adult, reason="No longer needed")
    assert not _check(helper, adult.person, family_group)
    assert not _check(helper, adult.person, family_group, "D08", "CalendarEvent", "view")
    with pytest.raises(ValidationPlatformError):
        authority.revoke_delegation(delegation=d, actor=adult, reason="again")


@pytest.mark.django_db
def test_revoke_needs_reason_and_authority(family_group, people):
    adult, helper, _ = people
    outsider = _member("outsider", family_group, _years_ago(30))
    d = authority.grant_delegation(
        family_group=family_group, represented=adult.person, representative=helper.person,
        basis="informal_family", scopes=SCOPES, granted_by=adult,
    )
    with pytest.raises(PermissionDeniedError):
        authority.revoke_delegation(delegation=d, actor=outsider, reason="x")
    with pytest.raises(ValidationPlatformError):
        authority.revoke_delegation(delegation=d, actor=helper, reason="")
    authority.revoke_delegation(delegation=d, actor=helper, reason="Stepping down")


@pytest.mark.django_db
def test_delegation_requested_by_someone_else_needs_independent_approval(family_group, people):
    adult, helper, approver = people
    d = authority.grant_delegation(
        family_group=family_group, represented=adult.person, representative=helper.person,
        basis="power_of_attorney", scopes=SCOPES, granted_by=helper,
    )
    assert d.status == DelegatedAuthority.Status.PENDING
    assert not _check(helper, adult.person, family_group)
    with pytest.raises(PermissionDeniedError):   # representative / requester
        authority.approve_delegation(delegation=d, actor=helper)
    with pytest.raises(PermissionDeniedError):   # no approval permission
        authority.approve_delegation(delegation=d, actor=adult)
    authority.approve_delegation(delegation=d, actor=approver)
    assert _check(helper, adult.person, family_group)


@pytest.mark.django_db
def test_approval_permission_does_not_let_you_approve_your_own_delegation(family_group, people):
    adult, helper, approver = people
    # Both the representative and the requester hold approval permission here,
    # so only separation of duties can stop them.
    _grant_perm(helper, family_group, authority.PERM_APPROVE_DELEGATIONS)
    d = authority.grant_delegation(
        family_group=family_group, represented=adult.person, representative=helper.person,
        basis="power_of_attorney", scopes=SCOPES, granted_by=approver,
    )
    with pytest.raises(PermissionDeniedError):   # representative
        authority.approve_delegation(delegation=d, actor=helper)
    with pytest.raises(PermissionDeniedError):   # requester
        authority.approve_delegation(delegation=d, actor=approver)


@pytest.mark.django_db
def test_expiry_and_start_dates(family_group, people):
    adult, helper, _ = people
    now = timezone.now()
    authority.grant_delegation(
        family_group=family_group, represented=adult.person, representative=helper.person,
        basis="informal_family", scopes=SCOPES, granted_by=adult,
        starts_at=now + datetime.timedelta(days=1), expires_at=now + datetime.timedelta(days=10),
    )
    assert not _check(helper, adult.person, family_group, at=now)
    assert _check(helper, adult.person, family_group, at=now + datetime.timedelta(days=2))
    assert not _check(helper, adult.person, family_group, at=now + datetime.timedelta(days=11))


@pytest.mark.django_db
def test_invalid_delegations_are_refused(family_group, other_family, people):
    adult, helper, _ = people
    stranger = _member("stranger", other_family, _years_ago(30))
    bad = [
        dict(represented=adult.person, representative=adult.person),   # self
        dict(represented=adult.person, representative=stranger.person),  # not a member
    ]
    for kw in bad:
        with pytest.raises(ValidationPlatformError):
            authority.grant_delegation(
                family_group=family_group, basis="informal_family", scopes=SCOPES, granted_by=adult, **kw
            )
    for scopes in ([], [{"department": "D99", "resource_type": "x", "permitted_actions": ["view"]}],
                   [{"department": "D03", "resource_type": "x", "permitted_actions": []}]):
        with pytest.raises(ValidationPlatformError):
            authority.grant_delegation(
                family_group=family_group, represented=adult.person, representative=helper.person,
                basis="informal_family", scopes=scopes, granted_by=adult,
            )


# ---- minors and coming of age --------------------------------------------------


@pytest.mark.django_db
def test_parental_authority_only_for_minors(family_group, people):
    adult, helper, _ = people
    with pytest.raises(ValidationPlatformError):
        authority.grant_delegation(
            family_group=family_group, represented=adult.person, representative=helper.person,
            basis="parental_authority", scopes=SCOPES, granted_by=helper,
        )


@pytest.mark.django_db
def test_guardian_delegation_expires_at_18th_birthday(family_group, people):
    _, parent, approver = people
    child = _member("child", family_group, _years_ago(12))
    d = authority.grant_delegation(
        family_group=family_group, represented=child.person, representative=parent.person,
        basis="parental_authority", scopes=SCOPES, granted_by=parent,
        expires_at=timezone.now() + datetime.timedelta(days=365 * 20),  # asked for longer
    )
    birthday = authority.eighteenth_birthday(child.person)
    assert timezone.localtime(d.expires_at).date() == birthday
    authority.approve_delegation(delegation=d, actor=approver)
    assert _check(parent, child.person, family_group)


@pytest.mark.django_db
def test_guardian_access_stops_at_18_even_before_the_daily_task(family_group, people):
    _, parent, approver = people
    child = _member("child", family_group, _years_ago(18, days=-1))  # turns 18 tomorrow
    d = authority.grant_delegation(
        family_group=family_group, represented=child.person, representative=parent.person,
        basis="parental_authority", scopes=SCOPES, granted_by=parent,
    )
    authority.approve_delegation(delegation=d, actor=approver)
    # Simulate the record surviving past its expiry (e.g. date of birth corrected later).
    DelegatedAuthority.objects.filter(id=d.id).update(expires_at=None)
    assert _check(parent, child.person, family_group)
    assert not _check(parent, child.person, family_group, at=timezone.now() + datetime.timedelta(days=2))


@pytest.mark.django_db
def test_coming_of_age_task_ends_guardianship_and_notifies(family_group, people):
    _, parent, approver = people
    teen = _member("teen", family_group, _years_ago(18, days=-1))   # turns 18 tomorrow
    younger = _member("younger", family_group, _years_ago(10))
    ending = authority.grant_delegation(
        family_group=family_group, represented=teen.person, representative=parent.person,
        basis="parental_authority", scopes=SCOPES, granted_by=parent,
    )
    staying = authority.grant_delegation(
        family_group=family_group, represented=younger.person, representative=parent.person,
        basis="parental_authority", scopes=SCOPES, granted_by=parent,
    )
    for d in (ending, staying):
        authority.approve_delegation(delegation=d, actor=approver)

    assert authority.end_guardianship_at_coming_of_age(today=TODAY) == 0
    assert authority.end_guardianship_at_coming_of_age(today=TODAY + datetime.timedelta(days=1)) == 1

    ending.refresh_from_db()
    staying.refresh_from_db()
    assert ending.status == DelegatedAuthority.Status.ENDED
    assert staying.status == DelegatedAuthority.Status.APPROVED
    assert Notification.objects.filter(recipient=teen, title="You are now an adult account").exists()
    assert Notification.objects.filter(recipient=parent, title="Guardian access ended").exists()
    assert AuditRecord.objects.filter(
        action="delegation.ended_coming_of_age", object_id=str(ending.id)
    ).exists()


def test_born_on_29_february():
    from apps.platform.identity.models import Person

    p = Person(legal_name="Leap", date_of_birth=datetime.date(2008, 2, 29))
    assert authority.eighteenth_birthday(p) == datetime.date(2026, 2, 28)
    assert authority.is_minor(p, on=datetime.date(2026, 2, 27))
    assert not authority.is_minor(p, on=datetime.date(2026, 2, 28))


# ---- emergency access ------------------------------------------------------------


@pytest.fixture
def responder(family_group):
    account = _member("responder", family_group, _years_ago(45))
    _grant_perm(account, family_group, authority.PERM_REQUEST_EMERGENCY)
    return account


@pytest.fixture
def reviewer(family_group):
    account = _member("reviewer", family_group, _years_ago(55))
    _grant_perm(account, family_group, authority.PERM_REVIEW_EMERGENCY)
    return account


def _break_glass(family_group, account, **kw):
    params = dict(
        family_group=family_group, account=account, department="D15", resource_type="WelfareCase",
        resource_id="case-1", justification="Member hospitalised; need emergency contacts",
        verification_method="Phone call with hospital", duration=datetime.timedelta(hours=2),
    )
    params.update(kw)
    return authority.request_emergency_access(**params)


@pytest.mark.django_db
def test_emergency_access_requires_explicit_permission(family_group, people):
    adult, _, _ = people
    with pytest.raises(PermissionDeniedError):
        _break_glass(family_group, adult)


@pytest.mark.django_db
def test_emergency_access_is_audited_at_grant_and_notifies(family_group, responder, people):
    adult, _, _ = people
    grant = _break_glass(family_group, responder, notify=[adult])
    assert grant.audit_record is not None
    assert grant.audit_record.action == "emergency_access.granted"
    n = Notification.objects.get(recipient=adult, title="Emergency access used")
    assert n.priority == Notification.Priority.URGENT


@pytest.mark.django_db
def test_emergency_access_is_scoped_and_time_boxed(family_group, responder):
    grant = _break_glass(family_group, responder)
    kw = dict(account=responder, family_group=family_group, department="D15", resource_type="WelfareCase")
    assert authority.has_emergency_access(**kw, resource_id="case-1")
    assert not authority.has_emergency_access(**kw, resource_id="case-2")
    assert not authority.has_emergency_access(
        account=responder, family_group=family_group, department="D12", resource_type="VaultEntry"
    )
    assert not authority.has_emergency_access(
        **kw, resource_id="case-1", at=grant.expires_at + datetime.timedelta(seconds=1)
    )
    authority.revoke_emergency_access(grant=grant, actor=responder)
    assert not authority.has_emergency_access(**kw, resource_id="case-1")


@pytest.mark.django_db
def test_emergency_access_validation(family_group, responder, settings):
    settings.EMERGENCY_ACCESS_MAX_HOURS = 24
    for kw in (
        dict(justification=""),
        dict(verification_method=""),
        dict(duration=datetime.timedelta(hours=25)),
        dict(duration=datetime.timedelta(0)),
        dict(department="D99"),
    ):
        with pytest.raises(ValidationPlatformError):
            _break_glass(family_group, responder, **kw)


@pytest.mark.django_db
def test_emergency_access_review(family_group, responder, reviewer):
    grant = _break_glass(family_group, responder)
    assert list(authority.outstanding_reviews(family_group=family_group)) == [grant]
    with pytest.raises(PermissionDeniedError):     # no review permission
        authority.review_emergency_access(grant=grant, reviewer=responder, outcome="appropriate")
    _grant_perm(responder, family_group, authority.PERM_REVIEW_EMERGENCY)
    with pytest.raises(PermissionDeniedError):     # own grant
        authority.review_emergency_access(grant=grant, reviewer=responder, outcome="appropriate")
    with pytest.raises(ValidationPlatformError):   # inappropriate needs notes
        authority.review_emergency_access(grant=grant, reviewer=reviewer, outcome="inappropriate")
    authority.review_emergency_access(grant=grant, reviewer=reviewer, outcome="appropriate")
    assert list(authority.outstanding_reviews(family_group=family_group)) == []


@pytest.mark.django_db
def test_expired_grant_still_needs_review(family_group, responder):
    grant = _break_glass(family_group, responder, duration=datetime.timedelta(minutes=1))
    from apps.platform.authz.models import EmergencyAccessGrant

    EmergencyAccessGrant.objects.filter(id=grant.id).update(
        expires_at=timezone.now() - datetime.timedelta(minutes=1)
    )
    assert grant in list(authority.outstanding_reviews(family_group=family_group))


# ---- API -----------------------------------------------------------------------


def _client(username, family_group):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    from apps.platform.authn.services import login_with_password

    _, token = login_with_password(device_fingerprint="pytest-device", 
        request=request, username=username, password="CorrectHorseBattery1!",
        family_group_id=str(family_group.id),
    )
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


@pytest.mark.django_db
def test_delegation_api(family_group, people):
    adult, helper, approver = people
    outsider = _member("outsider", family_group, _years_ago(30))
    resp = _client("adult", family_group).post(
        "/api/v1/authz/delegations/",
        {
            "represented_person_id": str(adult.person_id),
            "representative_person_id": str(helper.person_id),
            "basis": "informal_family",
            "scopes": SCOPES,
        },
        format="json",
    )
    assert resp.status_code == 201, resp.content
    assert resp.json()["status"] == "approved"
    delegation_id = resp.json()["id"]

    assert len(_client("helper", family_group).get("/api/v1/authz/delegations/").json()) == 1
    assert _client("outsider", family_group).get("/api/v1/authz/delegations/").json() == []
    assert len(_client("approver", family_group).get("/api/v1/authz/delegations/").json()) == 1

    revoked = _client("adult", family_group).post(
        f"/api/v1/authz/delegations/{delegation_id}/revoke/", {"reason": "done"}, format="json"
    )
    assert revoked.json()["status"] == "revoked"
    assert outsider  # silence unused


@pytest.mark.django_db
def test_emergency_access_api(family_group, responder, reviewer):
    c = _client("responder", family_group)
    resp = c.post(
        "/api/v1/authz/emergency-access/",
        {
            "department": "D15",
            "resource_type": "WelfareCase",
            "justification": "Urgent",
            "verification_method": "In person",
            "duration_minutes": 60,
        },
        format="json",
    )
    assert resp.status_code == 201, resp.content
    grant_id = resp.json()["id"]
    outstanding = _client("reviewer", family_group).get("/api/v1/authz/emergency-access/?outstanding=1")
    assert [g["id"] for g in outstanding.json()] == [grant_id]
    reviewed = _client("reviewer", family_group).post(
        f"/api/v1/authz/emergency-access/{grant_id}/review/", {"outcome": "appropriate"}, format="json"
    )
    assert reviewed.json()["review_outcome"] == "appropriate"
