"""Two people acting on one request at once. Each holds the copy they opened before the other acted."""

import pytest

from apps.platform.approvals import hooks
from apps.platform.approvals.models import ApprovalAssignment, ApprovalDecision, ApprovalRequest
from apps.platform.approvals.services import record_decision, withdraw_request
from apps.platform.authz import family_vote
from apps.platform.common.exceptions import ValidationPlatformError

pytestmark = pytest.mark.django_db


@pytest.fixture
def opened_twice(account, other_account, family_group):
    request = ApprovalRequest.objects.create(
        title="Add archive item", department="D02", family_group=family_group, requester=account,
        status=ApprovalRequest.Status.IN_REVIEW, source_object_type="TestRecord",
    )
    ApprovalAssignment.objects.create(request=request, assignee=other_account)
    return ApprovalRequest.objects.get(pk=request.pk), ApprovalRequest.objects.get(pk=request.pk)


def test_a_withdrawn_request_cannot_be_approved_from_an_old_copy(opened_twice, account, other_account):
    mine, theirs = opened_twice
    withdraw_request(request=mine, actor=account)
    with pytest.raises(ValidationPlatformError):
        record_decision(request=theirs, actor=other_account, decision="approve", reason="Fine")
    mine.refresh_from_db()
    assert mine.status == ApprovalRequest.Status.WITHDRAWN
    assert not ApprovalDecision.objects.filter(request=mine).exists()


def test_a_decided_request_cannot_be_withdrawn_from_an_old_copy(opened_twice, account, other_account):
    mine, theirs = opened_twice
    record_decision(request=theirs, actor=other_account, decision="approve", reason="Fine")
    with pytest.raises(ValidationPlatformError):
        withdraw_request(request=mine, actor=account)
    mine.refresh_from_db()
    assert mine.status == ApprovalRequest.Status.APPROVED


def test_the_feature_behind_a_request_hears_that_it_was_withdrawn(opened_twice, account, monkeypatch):
    heard = []
    monkeypatch.setattr(hooks, "_HANDLERS", {"TestRecord": [lambda request: heard.append(request.status)]})
    withdraw_request(request=opened_twice[0], actor=account)
    assert heard == [ApprovalRequest.Status.WITHDRAWN]


def test_a_late_hook_does_not_reopen_a_withdrawn_vote(opened_twice, account):
    mine, _ = opened_twice
    withdraw_request(request=mine, actor=account)
    assert family_vote.settle(mine) is None
    mine.refresh_from_db()
    assert mine.status == ApprovalRequest.Status.WITHDRAWN
