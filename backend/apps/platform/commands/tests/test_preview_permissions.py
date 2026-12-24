"""D01 v1.0 reconciliation defect D-7 (command preview permissions)."""

import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.platform.commands.models import CommandDefinition


@pytest.fixture
def client(account, membership, family_group, role_assignment):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(device_fingerprint="pytest-device", 
        request=request,
        username="ada",
        password="CorrectHorseBattery1!",
        family_group_id=str(family_group.id),
    )
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


@pytest.mark.django_db
def test_preview_hides_command_user_cannot_use(client):
    CommandDefinition.objects.create(
        code="d07.payments.execute",
        title="Execute payment",
        department="D07",
        required_permissions=["d07.payments.execute"],
        risk_classification="critical",
    )
    resp = client.get("/api/v1/commands/d07.payments.execute/preview/")
    assert resp.status_code in (400, 403, 404)
    assert "Execute payment" not in resp.content.decode()


@pytest.mark.django_db
def test_preview_allowed_with_permission(client):
    CommandDefinition.objects.create(
        code="d02.open_members",
        title="Open members",
        department="D02",
        required_permissions=["d02.members.view"],
    )
    resp = client.get("/api/v1/commands/d02.open_members/preview/")
    assert resp.status_code == 200
    assert resp.json()["code"] == "d02.open_members"
