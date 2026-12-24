import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.platform.commands.models import CommandDefinition, CommandHistoryEntry


@pytest.mark.django_db
def test_assist_only_never_executes(account, membership, family_group, role_assignment):
    CommandDefinition.objects.create(
        code="d02.open_members",
        title="Open members",
        department="D02",
        required_permissions=["d02.members.view"],
        operation_interface="navigation",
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

    response = client.post(
        "/api/v1/commands/assist/",
        {"question": "members"},
        format="json",
    )
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "assist_only"
    assert body["execution_performed"] is False
    assert "must_not" in body["boundaries"]
    assert any(c["code"] == "d02.open_members" for c in body["recommended_commands"])
    assert CommandHistoryEntry.objects.filter(
        account=account, context__assist_only=True
    ).exists()
