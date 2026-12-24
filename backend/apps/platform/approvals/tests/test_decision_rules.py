"""D01 v1.0 reconciliation defects D-1, D-4 and D-5 (approvals)."""

import pytest

from apps.platform.activity.services import authorised_feed
from apps.platform.approvals.models import ApprovalAssignment, ApprovalPolicy, ApprovalRequest
from apps.platform.approvals.services import open_queue_for, record_decision, submit_request
from apps.platform.common.exceptions import ValidationPlatformError


def _grant(account, family_group, code):
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    perm, _ = Permission.objects.get_or_create(
        code=code, defaults={"name": code, "department": "D01"}
    )
    role = Role.objects.create(
        family_group=family_group,
        code=f"r-{account.username}-{code}",
        name=code,
        department="D01",
    )
    role.permissions.add(perm)
    RoleAssignment.objects.create(account=account, family_group=family_group, role=role)


def _member_account(username, family_group):
    import datetime

    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    person = Person.objects.create(
        legal_name=username.title(), date_of_birth=datetime.date(1990, 1, 1)
    )
    account = UserAccount.objects.create_user(
        username=username, password="CorrectHorseBattery1!", person=person
    )
    FamilyMembership.objects.create(
        family_group=family_group,
        person=person,
        status=FamilyMembership.MembershipStatus.ACTIVE,
    )
    return account


def _submitted(requester, family_group, assignees, policy=None, title="Request"):
    req = ApprovalRequest.objects.create(
        family_group=family_group,
        department="D07",
        title=title,
        requester=requester,
        policy=policy,
    )
    for assignee in assignees:
        ApprovalAssignment.objects.create(request=req, assignee=assignee)
    submit_request(request=req, actor=requester)
    return req


# ---- D-1: activity must not leak approval details ----------------------------


@pytest.mark.django_db
def test_approval_activity_hidden_from_members_who_cannot_open_request(
    account, family_group, membership
):
    approver = _member_account("approver", family_group)
    bystander = _member_account("bystander", family_group)
    for user in (account, approver, bystander):
        _grant(user, family_group, "d01.approvals.act")

    req = _submitted(account, family_group, [approver], title="Confidential loan")
    record_decision(request=req, actor=approver, decision="reject", reason="Private reason")

    bystander_feed = authorised_feed(account=bystander, family_group=family_group)
    assert all("Confidential loan" not in e.title for e in bystander_feed)
    assert all("Private reason" not in e.summary for e in bystander_feed)

    # The requester and the approver still see it.
    for user in (account, approver):
        feed = authorised_feed(account=user, family_group=family_group)
        assert any("Confidential loan" in e.title for e in feed)


# ---- D-4: decisions only on submitted requests --------------------------------


@pytest.mark.django_db
def test_cannot_decide_on_unsubmitted_draft(account, family_group, membership):
    approver = _member_account("approver", family_group)
    req = ApprovalRequest.objects.create(
        family_group=family_group, department="D05", title="Draft", requester=account
    )
    ApprovalAssignment.objects.create(request=req, assignee=approver)
    with pytest.raises(ValidationPlatformError):
        record_decision(request=req, actor=approver, decision="approve")
    req.refresh_from_db()
    assert req.status == ApprovalRequest.Status.DRAFT


@pytest.mark.django_db
def test_queue_excludes_unsubmitted_drafts(account, family_group, membership):
    approver = _member_account("approver", family_group)
    draft = ApprovalRequest.objects.create(
        family_group=family_group, department="D05", title="Draft", requester=account
    )
    ApprovalAssignment.objects.create(request=draft, assignee=approver)
    submitted = _submitted(account, family_group, [approver], title="Submitted")

    ids = {r.id for r in open_queue_for(account=approver, family_group=family_group)}
    assert submitted.id in ids
    assert draft.id not in ids


# ---- D-5: policy approval models ---------------------------------------------


def _policy(family_group, model, **definition):
    return ApprovalPolicy.objects.create(
        family_group=family_group,
        department="D07",
        code=f"p-{model}",
        name=model,
        decision_model=model,
        definition=definition,
    )


@pytest.mark.django_db
def test_unanimous_needs_every_approver(account, family_group, membership):
    a = _member_account("a1", family_group)
    b = _member_account("b1", family_group)
    req = _submitted(account, family_group, [a, b], policy=_policy(family_group, "unanimous"))

    record_decision(request=req, actor=a, decision="approve")
    req.refresh_from_db()
    assert req.status == ApprovalRequest.Status.IN_REVIEW

    record_decision(request=req, actor=b, decision="approve")
    req.refresh_from_db()
    assert req.status == ApprovalRequest.Status.APPROVED


@pytest.mark.django_db
def test_unanimous_rejected_by_any_approver(account, family_group, membership):
    a = _member_account("a1", family_group)
    b = _member_account("b1", family_group)
    req = _submitted(account, family_group, [a, b], policy=_policy(family_group, "unanimous"))
    record_decision(request=req, actor=a, decision="reject", reason="No")
    req.refresh_from_db()
    assert req.status == ApprovalRequest.Status.REJECTED


@pytest.mark.django_db
def test_majority(account, family_group, membership):
    a, b, c = (_member_account(n, family_group) for n in ("a1", "b1", "c1"))
    req = _submitted(account, family_group, [a, b, c], policy=_policy(family_group, "majority"))

    record_decision(request=req, actor=a, decision="approve")
    req.refresh_from_db()
    assert req.status == ApprovalRequest.Status.IN_REVIEW

    record_decision(request=req, actor=b, decision="reject", reason="No")
    req.refresh_from_db()
    assert req.status == ApprovalRequest.Status.IN_REVIEW  # still winnable

    record_decision(request=req, actor=c, decision="approve")
    req.refresh_from_db()
    assert req.status == ApprovalRequest.Status.APPROVED


@pytest.mark.django_db
def test_majority_rejected_once_unwinnable(account, family_group, membership):
    a, b, c = (_member_account(n, family_group) for n in ("a1", "b1", "c1"))
    req = _submitted(account, family_group, [a, b, c], policy=_policy(family_group, "majority"))
    record_decision(request=req, actor=a, decision="reject", reason="No")
    record_decision(request=req, actor=b, decision="reject", reason="No")
    req.refresh_from_db()
    assert req.status == ApprovalRequest.Status.REJECTED


@pytest.mark.django_db
def test_quorum(account, family_group, membership):
    a, b, c = (_member_account(n, family_group) for n in ("a1", "b1", "c1"))
    req = _submitted(
        account, family_group, [a, b, c], policy=_policy(family_group, "quorum", quorum=2)
    )
    record_decision(request=req, actor=a, decision="approve")
    req.refresh_from_db()
    assert req.status == ApprovalRequest.Status.IN_REVIEW
    record_decision(request=req, actor=b, decision="approve")
    req.refresh_from_db()
    assert req.status == ApprovalRequest.Status.APPROVED


@pytest.mark.django_db
def test_approver_changing_their_mind_counts_once(account, family_group, membership):
    a = _member_account("a1", family_group)
    b = _member_account("b1", family_group)
    req = _submitted(account, family_group, [a, b], policy=_policy(family_group, "unanimous"))
    record_decision(request=req, actor=a, decision="approve")
    record_decision(request=req, actor=a, decision="approve")
    req.refresh_from_db()
    assert req.status == ApprovalRequest.Status.IN_REVIEW


@pytest.mark.django_db
def test_unknown_policy_model_fails_safe_to_unanimous(account, family_group, membership):
    a = _member_account("a1", family_group)
    b = _member_account("b1", family_group)
    req = _submitted(account, family_group, [a, b], policy=_policy(family_group, "mystery"))
    record_decision(request=req, actor=a, decision="approve")
    req.refresh_from_db()
    assert req.status == ApprovalRequest.Status.IN_REVIEW


@pytest.mark.django_db
def test_request_without_policy_keeps_single_approver_behaviour(
    account, family_group, membership
):
    a = _member_account("a1", family_group)
    req = _submitted(account, family_group, [a])
    record_decision(request=req, actor=a, decision="approve")
    req.refresh_from_db()
    assert req.status == ApprovalRequest.Status.APPROVED


@pytest.mark.django_db
def test_after_voting_the_request_no_longer_waits_for_you(account, family_group, membership):
    """An approved request stayed "waiting for you" while others still had to decide."""
    a, b, c = (_member_account(n, family_group) for n in ("a2", "b2", "c2"))
    req = _submitted(account, family_group, [a, b, c], policy=_policy(family_group, "majority"))

    record_decision(request=req, actor=a, decision="approve")
    req.refresh_from_db()
    assert req.status == ApprovalRequest.Status.IN_REVIEW
    assert req.id not in {r.id for r in open_queue_for(account=a, family_group=family_group)}
    assert req.id in {r.id for r in open_queue_for(account=b, family_group=family_group)}


@pytest.mark.django_db
def test_sent_back_and_submitted_again_waits_for_you_again(account, family_group, membership):
    a, b = (_member_account(n, family_group) for n in ("a3", "b3"))
    req = _submitted(account, family_group, [a, b])
    record_decision(request=req, actor=a, decision="approve")
    assert req.id not in {r.id for r in open_queue_for(account=a, family_group=family_group)}
    ApprovalRequest.objects.filter(id=req.id).update(status=ApprovalRequest.Status.RETURNED)  # sent back
    req.refresh_from_db()
    submit_request(request=req, actor=account)  # a new submission asks everyone again
    assert req.id in {r.id for r in open_queue_for(account=a, family_group=family_group)}
