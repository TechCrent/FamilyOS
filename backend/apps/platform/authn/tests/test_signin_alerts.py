"""R2: sign-in alerts and "This wasn't me"."""
import pytest
from django.test import RequestFactory

from apps.platform.common.exceptions import DevicePendingError
from apps.platform.authn.models import AuthenticationEvent, AuthSession, RegisteredDevice
from apps.platform.authn.services import login_with_password
from apps.platform.authn.tests.test_console_security import PASSWORD, _client, setup  # noqa: F401
from apps.platform.common.exceptions import PermissionDeniedError
from apps.platform.notifications.models import Notification


def _login(username, device, ip="10.0.0.5", password=PASSWORD):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = ip
    return login_with_password(request=request, username=username, password=password, device_fingerprint=device,
                               device_label=device)


def _new_sign_in_notices(account):
    return Notification.objects.filter(recipient=account, title="New sign-in to your account")


def _approve(account, label):
    try:
        _login(account.username, label)
    except DevicePendingError:
        pass
    RegisteredDevice.objects.get(account=account, device_label=label).mark_authorised(method="console")


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_the_first_sign_in_and_a_familiar_one_tell_nobody(setup):
    holder, ada, kofi, akua, console = setup
    _login("kofi", "kofi-phone")
    _login("kofi", "kofi-phone")
    assert not _new_sign_in_notices(kofi).exists()


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_a_new_device_is_noticed_and_this_wasnt_me_ends_it(setup, family_group):
    holder, ada, kofi, akua, console = setup
    _, phone_token = _login("kofi", "kofi-phone")
    _approve(kofi, "kofi-tablet")
    tablet_session, _ = _login("kofi", "kofi-tablet")

    notice = _new_sign_in_notices(kofi).get()
    assert notice.source_object_type == "AuthSession" and notice.source_object_id == str(tablet_session.id)
    assert "kofi-tablet" in notice.body and "device it hasn't used before" in notice.body

    phone = _client(phone_token, family_group)
    rows = {r["id"]: r for r in phone.get("/api/v1/auth/sessions/").json()}
    assert rows[str(tablet_session.id)]["new_sign_in"] is True

    r = phone.post(f"/api/v1/auth/sessions/{tablet_session.id}/not-me/")
    assert r.status_code == 200 and "Change your password" in r.json()["detail"]
    assert not AuthSession.objects.get(id=tablet_session.id).is_active
    assert AuthenticationEvent.objects.filter(account=kofi, event_type="not_me_reported").exists()

    # The console sees it among the sign-in alerts.
    kinds = {a["kind"] for a in console.get("/api/v1/auth/console/sign-in-alerts/").json()}
    assert {"login_new_device", "not_me_reported"} <= kinds


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_this_wasnt_me_cant_end_the_session_asking(setup, family_group):
    holder, ada, kofi, akua, console = setup
    session, token = _login("kofi", "kofi-phone")
    r = _client(token, family_group).post(f"/api/v1/auth/sessions/{session.id}/not-me/")
    assert r.status_code == 400


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_a_new_network_is_noticed_without_naming_a_place(setup):
    holder, ada, kofi, akua, console = setup
    _login("kofi", "kofi-phone", ip="10.0.0.5")
    _login("kofi", "kofi-phone", ip="10.0.0.77")  # same network: quiet
    assert not _new_sign_in_notices(kofi).exists()
    _login("kofi", "kofi-phone", ip="192.168.4.20")
    notice = _new_sign_in_notices(kofi).get()
    assert "network it hasn't used before" in notice.body


@pytest.mark.django_db
def test_repeated_wrong_passwords_tell_the_owner_once(setup):
    holder, ada, kofi, akua, console = setup
    for _ in range(4):
        with pytest.raises(PermissionDeniedError):
            _login("kofi", "kofi-phone", password="wrong-password")
    notices = Notification.objects.filter(recipient=kofi, title="Several wrong sign-in attempts")
    assert notices.count() == 1
    # A name that doesn't exist tells nobody and doesn't fail.
    for _ in range(3):
        with pytest.raises(PermissionDeniedError):
            _login("nobody-here", "x", password="wrong-password")


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_this_wasnt_me_also_revokes_the_device_and_tells_the_console(setup, family_group):
    """The password alone can't sign in again from that device."""
    holder, ada, kofi, akua, console = setup
    _, phone_token = _login("kofi", "kofi-phone")
    _approve(kofi, "kofi-tablet")
    tablet_session, _ = _login("kofi", "kofi-tablet")
    assert _client(phone_token, family_group).post(f"/api/v1/auth/sessions/{tablet_session.id}/not-me/").status_code == 200
    tablet = RegisteredDevice.objects.get(account=kofi, device_label="kofi-tablet")
    assert tablet.status == RegisteredDevice.Status.REVOKED
    assert RegisteredDevice.objects.get(account=kofi, device_label="kofi-phone").status == RegisteredDevice.Status.AUTHORISED
    with pytest.raises(PermissionDeniedError):
        _login("kofi", "kofi-tablet")
    assert Notification.objects.filter(recipient=holder, title__contains="said a sign-in wasn't them").exists()


@pytest.mark.django_db
def test_only_a_few_phones_wait_for_approval_at_once(setup):
    """someone with the password can't fill the console's queue."""
    from apps.platform.authn.services import MAX_PENDING_DEVICES

    holder, ada, kofi, akua, console = setup
    for i in range(MAX_PENDING_DEVICES):
        with pytest.raises(DevicePendingError):
            _login("kofi", f"stranger-{i}")
    with pytest.raises(PermissionDeniedError):
        _login("kofi", "stranger-extra")
    with pytest.raises(DevicePendingError):  # a phone already waiting can still try again
        _login("kofi", "stranger-0")
    assert RegisteredDevice.objects.filter(account=kofi, status=RegisteredDevice.Status.PENDING).count() == MAX_PENDING_DEVICES
