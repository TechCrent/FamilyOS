import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.authn.models import RegisteredDevice
from apps.platform.authn.services import login_with_password
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.departments.families.models import FamilyMembership


@pytest.mark.django_db
def test_list_and_revoke_device(account, membership, family_group):
    factory = RequestFactory()
    request = factory.post("/api/v1/auth/login/")
    request.request_id = "test"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    session, token = login_with_password(
        request=request,
        username="ada",
        password="CorrectHorseBattery1!",
        family_group_id=str(family_group.id),
        device_fingerprint="laptop-fp-1",
        device_label="Ada Laptop",
    )
    assert session.device.status == RegisteredDevice.Status.AUTHORISED

    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    listed = client.get("/api/v1/auth/devices/")
    assert listed.status_code == 200
    body = listed.json()
    assert len(body) == 1
    assert body[0]["device_label"] == "Ada Laptop"
    assert body[0]["status"] == "authorised"

    revoked = client.post(
        f"/api/v1/auth/devices/{body[0]['id']}/revoke/",
        {"reason": "Lost device"},
        format="json",
    )
    assert revoked.status_code == 200
    assert revoked.json()["status"] == "revoked"

    session.refresh_from_db()
    assert session.is_active is False

    with pytest.raises(PermissionDeniedError, match="revoked"):
        login_with_password(
            request=request,
            username="ada",
            password="CorrectHorseBattery1!",
            device_fingerprint="laptop-fp-1",
            device_label="Ada Laptop",
        )


@pytest.mark.django_db
def test_cannot_revoke_another_accounts_device(
    account, other_account, membership, family_group
):
    FamilyMembership.objects.get_or_create(
        family_group=family_group,
        person=other_account.person,
        defaults={"status": FamilyMembership.MembershipStatus.ACTIVE},
    )
    factory = RequestFactory()
    request = factory.post("/api/v1/auth/login/")
    request.request_id = "test"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    login_with_password(
        request=request,
        username="ada",
        password="CorrectHorseBattery1!",
        device_fingerprint="ada-only",
        device_label="Ada",
    )
    _, other_token = login_with_password(
        request=request,
        username="other",
        password="CorrectHorseBattery1!",
        device_fingerprint="other-only",
        device_label="Other",
    )
    ada_device = RegisteredDevice.objects.get(account=account, device_label="Ada")

    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {other_token}")
    response = client.post(
        f"/api/v1/auth/devices/{ada_device.id}/revoke/",
        {"reason": "cross-account"},
        format="json",
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_error"
    ada_device.refresh_from_db()
    assert ada_device.status == RegisteredDevice.Status.AUTHORISED


@pytest.mark.django_db
def test_revoke_unknown_device_fails(account, membership, family_group):
    factory = RequestFactory()
    request = factory.post("/api/v1/auth/login/")
    request.request_id = "test"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(
        request=request,
        username="ada",
        password="CorrectHorseBattery1!",
        device_fingerprint="ok",
        device_label="Phone",
    )
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    # Valid UUID that does not belong to the account.
    response = client.post(
        "/api/v1/auth/devices/00000000-0000-0000-0000-000000000099/revoke/",
        {},
        format="json",
    )
    assert response.status_code == 400
    assert ValidationPlatformError


@pytest.mark.django_db
def test_last_used_follows_use_not_only_sign_in(account, membership, family_group):
    from datetime import timedelta

    from django.utils import timezone

    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "test"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    session, token = login_with_password(
        request=request, username="ada", password="CorrectHorseBattery1!",
        family_group_id=str(family_group.id), device_fingerprint="phone-fp-1", device_label="Ada Phone",
    )
    device = RegisteredDevice.objects.filter(pk=session.device_id)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    old = timezone.now() - timedelta(hours=3)

    # A screen refreshing by itself is not someone using the phone.
    device.update(last_seen_at=old)
    client.get("/api/v1/auth/devices/", HTTP_X_QUIET_REFRESH="1")
    assert device.get().last_seen_at == old

    client.get("/api/v1/auth/devices/")
    used = device.get().last_seen_at
    assert used > old
    # Not written again on every request.
    client.get("/api/v1/auth/devices/")
    assert device.get().last_seen_at == used
