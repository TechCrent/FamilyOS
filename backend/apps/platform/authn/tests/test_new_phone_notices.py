"""New phones: the console is told a phone is
waiting, the person is told when it's approved or not, and the waiting phone can ask, privately,
whether it's been approved."""

import pytest
from rest_framework.test import APIClient

from apps.platform.common.exceptions import DevicePendingError
from apps.platform.notifications.models import Notification

from .test_console_office import PASSWORD, _client, _holder, _login


def _status(device_id, fingerprint):
    return APIClient().post("/api/v1/auth/device-status/", {"device_id": device_id, "device_fingerprint": fingerprint}, format="json").json()["status"]


@pytest.mark.django_db
def test_waiting_phone_is_announced_approved_and_can_ask(account, membership):
    holder = _holder()
    _, holder_token = _login("holder", device="holder-laptop")
    with pytest.raises(DevicePendingError) as pending:
        _login("ada", device="ada-new-phone")
    phone_id = pending.value.details["device_id"]

    told = Notification.objects.get(recipient=holder, source_object_id=phone_id)
    assert "new phone is waiting for approval" in told.title and told.department == "D13"
    assert _status(phone_id, "ada-new-phone") == "waiting"
    # Without the phone's own number, or for a made-up id, nothing is said.
    assert _status(phone_id, "someone-else") == "unknown"
    assert _status("not-an-id", "ada-new-phone") == "unknown"

    approved = _client(holder_token).post(f"/api/v1/auth/devices/{phone_id}/authorise/", {"password": PASSWORD}, format="json")
    assert approved.status_code == 200
    assert _status(phone_id, "ada-new-phone") == "approved"
    assert Notification.objects.filter(recipient=account, title="Your new phone was approved").exists()
    told.refresh_from_db()
    assert told.read_at is not None  # the console's "waiting" notice is settled


@pytest.mark.django_db
def test_refused_phone_is_told(account, membership):
    _holder()
    _, holder_token = _login("holder", device="holder-laptop")
    with pytest.raises(DevicePendingError) as pending:
        _login("ada", device="ada-odd-phone")
    phone_id = pending.value.details["device_id"]
    _client(holder_token).post(f"/api/v1/auth/devices/{phone_id}/revoke/", {"password": PASSWORD, "reason": "Not hers"}, format="json")
    assert _status(phone_id, "ada-odd-phone") == "refused"
    assert Notification.objects.filter(recipient=account, title="Your new phone wasn't approved").exists()


@pytest.mark.django_db
def test_a_phone_with_an_authenticator_code_is_announced_too(account, membership):
    """An authenticator code proves who is signing in; the console still approves the phone."""
    from .test_authentication_hardening import _enable_totp, _login as _login_otp, _next_code

    _, token = _login("ada", device="ada-laptop")
    secret, _ = _enable_totp(account, token)
    holder = _holder()
    with pytest.raises(DevicePendingError):
        _login_otp(device="ada-totp-phone", otp=_next_code(secret, account))
    assert Notification.objects.filter(recipient=holder, title__contains="waiting for approval").exists()
