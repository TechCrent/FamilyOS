import pytest

from apps.platform.approvals.models import ApprovalAssignment, ApprovalRequest
from apps.platform.approvals.services import record_decision
from apps.platform.common.exceptions import PermissionDeniedError


@pytest.mark.django_db
def test_requester_cannot_approve_own_request(account, other_account, family_group, membership):
    request = ApprovalRequest.objects.create(
        family_group=family_group,
        department="D02",
        title="Add member",
        requester=account,
        status=ApprovalRequest.Status.IN_REVIEW,
    )
    ApprovalAssignment.objects.create(request=request, assignee=account)
    with pytest.raises(PermissionDeniedError, match="Self-approval"):
        record_decision(
            request=request,
            actor=account,
            decision="approve",
            reason="I approve myself",
        )


@pytest.mark.django_db
def test_assignee_can_approve(account, other_account, family_group, membership):
    from apps.departments.families.models import FamilyMembership

    FamilyMembership.objects.create(
        family_group=family_group,
        person=other_account.person,
        status=FamilyMembership.MembershipStatus.ACTIVE,
    )
    request = ApprovalRequest.objects.create(
        family_group=family_group,
        department="D02",
        title="Add member",
        requester=account,
        status=ApprovalRequest.Status.IN_REVIEW,
    )
    ApprovalAssignment.objects.create(request=request, assignee=other_account)
    decision = record_decision(
        request=request,
        actor=other_account,
        decision="approve",
        reason="Looks correct",
    )
    assert decision.content_hash
    assert decision.actor_id == other_account.id
