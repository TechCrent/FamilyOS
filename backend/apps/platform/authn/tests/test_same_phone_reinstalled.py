"""Same phone after a reinstall: the console sees "Same phone, reinstalled" on the request and one
tap replaces the old entry. The phone id comes from the app, so it is only a hint: it never approves anything, never
points at another account's phone or at a refused or signed-out one."""

import pytest
from django.test import RequestFactory

from apps.platform.authn.models import AuthSession, RegisteredDevice
from apps.platform.authn.services import login_with_password
from apps.platform.common.exceptions import DevicePendingError
from apps.platform.identity.models import Person, UserAccount

from .test_console_office import PASSWORD, _client, _holder, _login

AUTHORISED, PENDING, REVOKED = (RegisteredDevice.Status.AUTHORISED, RegisteredDevice.Status.PENDING,
                                RegisteredDevice.Status.REVOKED)


def _sign_in(username, fingerprint, phone="", platform="android"):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    request.META["HTTP_X_DEVICE_PLATFORM"] = platform
    if phone:
        request.META["HTTP_X_PHONE_ID"] = phone
    return login_with_password(request=request, username=username, password=PASSWORD,
                               device_fingerprint=fingerprint, device_label=fingerprint)


def _waiting(username, fingerprint, phone, **kw):
    with pytest.raises(DevicePendingError):
        _sign_in(username, fingerprint, phone, **kw)
    return RegisteredDevice.objects.get(account__username=username, device_label=fingerprint)


def _approved_phone(account, fingerprint="old-install", phone="phone-1"):
    """An approved phone of `account`, as the console would have approved it."""
    waiting = _waiting(account.username, fingerprint, phone)
    waiting.mark_authorised(method="approved_by_console")
    return waiting


@pytest.fixture
def console(db):
    holder = _holder()
    _, token = _login("holder", device="holder-laptop")
    return holder, _client(token)


def _queue(client):
    people = client.get("/api/v1/auth/console/devices/").json()["people"]
    return {d["id"]: d for p in people for d in p["devices"]}


def _other_account():
    person = Person.objects.create(legal_name="Kofi Mensah", date_of_birth="1988-02-02")
    return UserAccount.objects.create_user(username="kofi", password=PASSWORD, person=person)


def test_a_reinstall_is_labelled_and_one_tap_replaces_the_old_entry(account, membership, console):
    holder, client = console
    old = _approved_phone(account)
    old_session, _ = _sign_in("ada", "old-install", "phone-1")
    new = _waiting("ada", "new-install", "phone-1")
    row = _queue(client)[str(new.id)]
    assert row["same_phone"]["label"] == "Same phone, reinstalled"
    assert row["same_phone"]["old_device_id"] == str(old.id)
    ok = client.post(f"/api/v1/auth/devices/{new.id}/authorise/", {"password": PASSWORD, "replace_old": True}, format="json")
    assert ok.status_code == 200
    new.refresh_from_db(), old.refresh_from_db()
    assert new.status == AUTHORISED and old.status == REVOKED
    assert not AuthSession.objects.get(id=old_session.id).is_active


def test_approving_without_the_tap_leaves_the_old_entry_alone(account, membership, console):
    _, client = console
    old = _approved_phone(account)
    new = _waiting("ada", "new-install", "phone-1")
    client.post(f"/api/v1/auth/devices/{new.id}/authorise/", {"password": PASSWORD}, format="json")
    old.refresh_from_db()
    assert old.status == AUTHORISED


def test_the_label_never_approves_anything(account, membership, console):
    _approved_phone(account)
    new = _waiting("ada", "new-install", "phone-1")
    assert new.status == PENDING
    with pytest.raises(DevicePendingError):  # signing in again still waits for the console
        _sign_in("ada", "new-install", "phone-1")


def test_another_account_sending_the_same_id_gets_no_label(account, membership, console):
    _, client = console
    _approved_phone(account)
    kofi = _other_account()
    spoofed = _waiting("kofi", "kofi-phone", "phone-1")
    assert _queue(client)[str(spoofed.id)]["same_phone"] is None
    client.post(f"/api/v1/auth/devices/{spoofed.id}/authorise/", {"password": PASSWORD, "replace_old": True}, format="json")
    assert RegisteredDevice.objects.get(account=account, device_label="old-install").status == AUTHORISED
    assert kofi.devices.count() == 1


@pytest.mark.parametrize("state", [REVOKED, RegisteredDevice.Status.SUSPENDED])
def test_a_blocked_or_signed_out_phone_is_not_offered_back(account, membership, console, state):
    _, client = console
    old = _approved_phone(account)
    RegisteredDevice.objects.filter(id=old.id).update(status=state)
    new = _waiting("ada", "new-install", "phone-1")
    assert _queue(client)[str(new.id)]["same_phone"] is None
    client.post(f"/api/v1/auth/devices/{new.id}/authorise/", {"password": PASSWORD, "replace_old": True}, format="json")
    old.refresh_from_db()
    assert old.status == state  # still as it was


def test_a_different_platform_or_no_id_gives_no_label(account, membership, console):
    _, client = console
    _approved_phone(account)
    ios = _waiting("ada", "ios-install", "phone-1", platform="ios")
    bare = _waiting("ada", "bare-install", "")
    queue = _queue(client)
    assert queue[str(ios.id)]["same_phone"] is None and queue[str(bare.id)]["same_phone"] is None


def test_the_console_is_told_in_words(account, membership, console):
    from apps.platform.notifications.models import Notification

    holder, _ = console
    _approved_phone(account)
    new = _waiting("ada", "new-install", "phone-1")
    note = Notification.objects.get(recipient=holder, source_object_id=str(new.id))
    assert "Same phone, reinstalled" in note.body
