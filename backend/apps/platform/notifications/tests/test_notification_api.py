import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.platform.notifications.services import create_notification


@pytest.mark.django_db
def test_notification_list_and_ack(account, membership, family_group, role_assignment):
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
    n = create_notification(
        recipient=account,
        department="D01",
        title="Action needed",
        body="Please review",
        family_group=family_group,
        requires_acknowledgement=True,
    )
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    listed = client.get("/api/v1/notifications/")
    assert listed.status_code == 200
    assert any(item["id"] == str(n.id) for item in listed.json())

    ack = client.post(f"/api/v1/notifications/{n.id}/acknowledge/")
    assert ack.status_code == 200
    assert ack.json()["status"] == "acknowledged"
