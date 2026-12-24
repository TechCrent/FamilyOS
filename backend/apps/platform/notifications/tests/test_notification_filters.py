import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.platform.notifications.models import Notification


@pytest.mark.django_db
def test_notification_filters_and_ack(account, membership, family_group):
    Notification.objects.create(
        recipient=account,
        family_group=family_group,
        department="D01",
        title="Urgent item",
        body="Please review",
        priority="urgent",
        status=Notification.Status.DELIVERED,
        requires_acknowledgement=True,
    )
    Notification.objects.create(
        recipient=account,
        family_group=family_group,
        department="D02",
        title="Normal item",
        body="FYI",
        priority="normal",
        status=Notification.Status.DELIVERED,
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

    urgent = client.get("/api/v1/notifications/?priority=urgent&unread=true")
    assert urgent.status_code == 200
    assert len(urgent.json()) == 1
    note_id = urgent.json()[0]["id"]

    ack = client.post(f"/api/v1/notifications/{note_id}/acknowledge/")
    assert ack.status_code == 200
    assert ack.json()["status"] == "acknowledged"
