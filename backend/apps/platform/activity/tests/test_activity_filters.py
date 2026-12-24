import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.activity.services import publish_activity_event
from apps.platform.authn.services import login_with_password


@pytest.mark.django_db
def test_activity_feed_filters(account, membership, family_group, role_assignment):
    from apps.platform.approvals.models import ApprovalRequest

    # Events about a record need a real record the user may see (ADR 0001).
    req = ApprovalRequest.objects.create(
        family_group=family_group, department="D01", title="Approval", requester=account
    )
    publish_activity_event(
        family_group=family_group,
        department="D02",
        event_type="member.added",
        title="Member added",
        actor=account,
        importance="normal",
        required_permissions=["d02.members.view"],
    )
    publish_activity_event(
        family_group=family_group,
        department="D01",
        event_type="approval.approve",
        title="Approval done",
        actor=account,
        importance="high",
        source_object_type="ApprovalRequest",
        source_object_id=str(req.id),
        required_permissions=[],
    )

    factory = RequestFactory()
    request = factory.post("/api/v1/auth/login/")
    request.request_id = "test"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(device_fingerprint="pytest-device", 
        request=request,
        username="ada",
        password="CorrectHorseBattery1!",
        family_group_id=str(family_group.id),
    )
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    client.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)

    high = client.get("/api/v1/activity/feed/?importance=high")
    assert high.status_code == 200
    assert len(high.json()) == 1
    assert high.json()[0]["event_type"] == "approval.approve"

    related = client.get(
        f"/api/v1/activity/feed/?source_object_type=ApprovalRequest&source_object_id={req.id}"
    )
    assert len(related.json()) == 1
