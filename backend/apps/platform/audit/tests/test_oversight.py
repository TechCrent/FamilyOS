"""Members watching the administrator, and who answers and votes."""
import datetime

import pytest
from django.utils import timezone

from apps.departments.families.models import FamilyMembership
from apps.departments.families.models_relationships import FamilyRelationship
from apps.departments.tasks.models import Task
from apps.departments.tasks.services import create_task
from apps.platform.approvals.models import ApprovalAssignment, ApprovalRequest
from apps.platform.approvals.services import record_decision, submit_request
from apps.platform.audit import oversight
from apps.platform.audit.models import AdminEditDispute, FullLogRequest
from apps.platform.audit.sealing import readable
from apps.platform.audit.services import record_audit
from apps.platform.authz import family_vote, private_access
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount
from apps.platform.notifications.models import Notification

PASSWORD = "CorrectHorseBattery1!"


def _member(family_group, username, dob=datetime.date(1985, 1, 1)):
    person = Person.objects.create(legal_name=username.title(), date_of_birth=dob)
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _console(steward):
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1975, 1, 1))
    account = UserAccount.objects.create_user(username="admin", password=PASSWORD, person=person, is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=account, steward=steward)
    return account


@pytest.fixture
def family(account, membership, family_group):
    """Ada is the steward. Kofi, Esi and Yaw are adult members."""
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    console = _console(membership.person)
    kofi, esi, yaw = (_member(family_group, n) for n in ("kofi", "esi", "yaw"))
    # Members who may see the family's tasks.
    perm, _ = Permission.objects.get_or_create(code="d09.tasks.view_collective", defaults={"name": "v", "department": "D09"})
    role = Role.objects.create(family_group=family_group, code="family-tasks", name="v", department="D09")
    role.permissions.add(perm)
    for member in (kofi, esi, yaw):
        RoleAssignment.objects.create(account=member, family_group=family_group, role=role)
    return console, account, kofi, esi, yaw


def _console_edit(console, family_group, summary="Moved the roof repair to May"):
    task = create_task(account=console, family_group=family_group, title="Fix the roof", owner_type=Task.OwnerType.FAMILY)
    return record_audit(department="D09", action="task.updated", summary=summary, actor=console, family_group=family_group,
                        object_type="Task", object_id=str(task.id))


def _vote_all(approval, voters, decision):
    for v in voters:
        family_vote.cast(approval=approval, actor=v, decision=decision)


# ---------------------------------------------------------------- disputes

@pytest.mark.django_db
def test_dispute_kept_then_the_family_votes_to_undo(family, family_group):
    console, ada, kofi, esi, yaw = family
    entry = _console_edit(console, family_group)
    d = oversight.raise_dispute(account=kofi, family_group=family_group, entry=entry, reason="We agreed on March")
    assert d.status == "open"
    with pytest.raises(ValidationPlatformError):
        oversight.call_dispute_vote(account=kofi, dispute=d)  # not before the administrator answers
    with pytest.raises(ValidationPlatformError):
        oversight.answer_dispute(actor=console, dispute=d, decision="keep", reason="")  # keeping needs a reason
    oversight.answer_dispute(actor=console, dispute=d, decision="keep", reason="The roofer is booked in May")
    d = oversight.call_dispute_vote(account=kofi, dispute=d)
    assignees = set(ApprovalAssignment.objects.filter(request=d.approval_request).values_list("assignee__username", flat=True))
    assert assignees == {"esi", "yaw"}  # the steward (the edit is theirs) and the member who disputed sit out
    _vote_all(d.approval_request, [esi, yaw], "approve")
    d.refresh_from_db()
    assert d.status == "upheld"
    oversight.answer_dispute(actor=console, dispute=d, decision="undo", reason="Moved it back to March")
    d.refresh_from_db()
    assert d.status == "undone" and d.closed_at


@pytest.mark.django_db
def test_a_dispute_vote_decided_from_the_approvals_queue_counts(family, family_group):
    console, ada, kofi, esi, yaw = family
    entry = _console_edit(console, family_group)
    d = oversight.raise_dispute(account=kofi, family_group=family_group, entry=entry, reason="No")
    oversight.answer_dispute(actor=console, dispute=d, decision="keep", reason="Needed")
    d = oversight.call_dispute_vote(account=kofi, dispute=d)
    # With two voters needing two approvals, one rejection settles it, and the vote ends early.
    record_decision(request=d.approval_request, actor=esi, decision="reject", reason="Keep it")
    d.refresh_from_db()
    assert d.status == "dismissed"
    assert ApprovalRequest.objects.get(id=d.approval_request_id).status == "rejected"


@pytest.mark.django_db
def test_only_admin_changes_are_disputed_and_only_by_members(family, family_group):
    console, ada, kofi, *_ = family
    own = record_audit(department="D09", action="x", summary="mine", actor=kofi, family_group=family_group)
    with pytest.raises(ValidationPlatformError):
        oversight.raise_dispute(account=kofi, family_group=family_group, entry=own, reason="r")
    entry = _console_edit(console, family_group)
    with pytest.raises(PermissionDeniedError):
        oversight.raise_dispute(account=console, family_group=family_group, entry=entry, reason="r")


# ---------------------------------------------------------------- the full log

@pytest.mark.django_db
def test_full_log_opens_for_24_hours_when_the_administrator_approves(family, family_group):
    console, ada, kofi, *_ = family
    private = create_task(account=ada, family_group=family_group, title="Ada's errand")
    entry = record_audit(department="D09", action="edit", summary="private edit", actor=ada, family_group=family_group,
                         object_type="Task", object_id=str(private.id))
    assert entry not in readable([entry], account=kofi, family_group=family_group)
    row = oversight.request_full_log(account=kofi, family_group=family_group, reason="Checking the accounts")
    oversight.decide_full_log(actor=console, row=row, decision="approve")
    row.refresh_from_db()
    assert row.status == "granted"
    assert abs((row.expires_at - row.granted_at) - datetime.timedelta(hours=24)) < datetime.timedelta(seconds=1)
    assert entry in readable([entry], account=kofi, family_group=family_group)
    FullLogRequest.objects.filter(id=row.id).update(expires_at=timezone.now() - datetime.timedelta(minutes=1))
    assert entry not in readable([entry], account=kofi, family_group=family_group)


@pytest.mark.django_db
def test_after_a_refusal_the_member_can_call_a_vote(family, family_group):
    console, ada, kofi, esi, yaw = family
    row = oversight.request_full_log(account=kofi, family_group=family_group, reason="Checking")
    with pytest.raises(ValidationPlatformError):
        oversight.call_full_log_vote(account=kofi, row=row)  # not yet: no refusal, and a day hasn't passed
    oversight.decide_full_log(actor=console, row=row, decision="refuse", answer="Not now")
    row = oversight.call_full_log_vote(account=kofi, row=row)
    voters = set(ApprovalAssignment.objects.filter(request=row.approval_request).values_list("assignee__username", flat=True))
    assert voters == {"esi", "yaw"}  # the refusal was the steward's, so they sit out
    told = Notification.objects.filter(title__startswith="Family vote")
    assert "You run the console" in told.get(recipient=ada).body  # and are told why
    assert not told.filter(recipient__in=[kofi, console]).exists()
    assert not any("console" in n.body for n in told.filter(recipient__in=[esi, yaw]))
    _vote_all(row.approval_request, [esi, yaw], "approve")
    row.refresh_from_db()
    assert row.status == "granted" and oversight.has_full_log(account=kofi, family_group=family_group)


@pytest.mark.django_db
def test_votes_lapse_at_their_deadline(family, family_group):
    console, ada, kofi, *_ = family
    row = oversight.request_full_log(account=kofi, family_group=family_group, reason="Checking")
    oversight.decide_full_log(actor=console, row=row, decision="refuse")
    row = oversight.call_full_log_vote(account=kofi, row=row)
    family_vote.cast(approval=row.approval_request, actor=family[3], decision="approve")
    ApprovalRequest.objects.filter(id=row.approval_request_id).update(deadline_at=timezone.now() - datetime.timedelta(minutes=1))
    assert oversight.expire_votes(family_group=family_group) == 1
    row.refresh_from_db()
    assert row.status == "rejected"


# ---------------------------------------------------------------- who answers private-access requests

@pytest.mark.django_db
def test_a_parent_answers_for_a_child(family, family_group):
    console, ada, kofi, esi, yaw = family
    child = _member(family_group, "akua", dob=timezone.localdate() - datetime.timedelta(days=365 * 10))
    FamilyRelationship.objects.create(family_group=family_group, from_person=kofi.person, to_person=child.person,
                                      relationship_type="biological_parent")
    task = create_task(account=child, family_group=family_group, title="Homework")
    row = private_access.create_request(actor=console, family_group=family_group, subject=child.person, resource_type="Task",
                                        resource_id=str(task.id), reason="Check on schoolwork", access_level="view")
    with pytest.raises(PermissionDeniedError):
        private_access.decide_consent(row=row, actor=child, decision="view")
    with pytest.raises(PermissionDeniedError):
        private_access.decide_consent(row=row, actor=esi, decision="view")
    assert row in private_access.visible_for(account=kofi, family_group=family_group)
    private_access.decide_consent(row=row, actor=kofi, decision="view")
    row.refresh_from_db()
    assert row.status == "approved"


@pytest.mark.django_db
def test_a_deceased_members_request_goes_straight_to_a_vote(family, family_group):
    console, ada, kofi, esi, yaw = family
    task = create_task(account=yaw, family_group=family_group, title="Yaw's papers")
    Person.objects.filter(id=yaw.person_id).update(is_deceased=True)
    FamilyMembership.objects.filter(person=yaw.person).update(status=FamilyMembership.MembershipStatus.DECEASED)
    yaw.person.refresh_from_db()
    row = private_access.create_request(actor=console, family_group=family_group, subject=yaw.person, resource_type="Task",
                                        resource_id=str(task.id), reason="Settling the estate", access_level="view")
    assert row.status == "vote"
    voters = set(ApprovalAssignment.objects.filter(request_id=row.approval_request_id).values_list("assignee__username", flat=True))
    assert "ada" not in voters  # the steward sits out a vote to give the console access


@pytest.mark.django_db
def test_the_console_cannot_ask_for_the_stewards_records(family, family_group):
    console, ada, *_ = family
    task = create_task(account=ada, family_group=family_group, title="Ada's errand")
    with pytest.raises(PermissionDeniedError):
        private_access.create_request(actor=console, family_group=family_group, subject=ada.person, resource_type="Task",
                                      resource_id=str(task.id), reason="r", access_level="view")


# ---------------------------------------------------------------- the console approving its own request

def _request(requester, family_group, assignees):
    req = ApprovalRequest.objects.create(family_group=family_group, department="D07", title="Pay the roofer", requester=requester)
    for a in assignees:
        ApprovalAssignment.objects.create(request=req, assignee=a)
    submit_request(request=req, actor=requester)
    return req


@pytest.mark.django_db
def test_the_console_approves_its_own_request_only_when_nobody_else_can(family, family_group):
    console, ada, kofi, *_ = family
    alone = _request(console, family_group, [console])
    decision = record_decision(request=alone, actor=console, decision="approve", reason="")
    assert decision.reason == "" and alone.decisions.count() == 1
    shared = _request(console, family_group, [console, kofi])
    with pytest.raises(PermissionDeniedError):
        record_decision(request=shared, actor=console, decision="approve", reason="")
    # A member still can't approve their own request, alone or not.
    own = _request(kofi, family_group, [kofi])
    with pytest.raises(PermissionDeniedError):
        record_decision(request=own, actor=kofi, decision="approve", reason="")
