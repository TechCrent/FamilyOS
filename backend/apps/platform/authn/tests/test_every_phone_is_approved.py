"""The console approves every phone before it's used, the first one included; Devices names the
exact phone; and spaces around a password never count."""

import pytest
from rest_framework.test import APIClient

from apps.platform.authn import device_names, first_setup
from apps.platform.authn.models import RegisteredDevice
from apps.platform.common.exceptions import DevicePendingError, PermissionDeniedError
from apps.platform.notifications.models import Notification

from .test_console_office import PASSWORD, _client, _holder, _login, _request

PENDING, AUTHORISED = RegisteredDevice.Status.PENDING, RegisteredDevice.Status.AUTHORISED


@pytest.mark.django_db
def test_the_first_phone_waits_for_the_console_then_works(account, membership):
    holder = _holder()
    _, holder_token = _login("holder", device="holder-laptop")  # the console's own first computer is trusted
    with pytest.raises(DevicePendingError) as pending:
        _login("ada", device="ada-phone")
    phone_id = pending.value.details["device_id"]
    assert Notification.objects.filter(recipient=holder, source_object_id=phone_id).count() == 1
    with pytest.raises(DevicePendingError):  # trying again changes nothing
        _login("ada", device="ada-phone")
    ok = _client(holder_token).post(f"/api/v1/auth/devices/{phone_id}/authorise/", {"password": PASSWORD}, format="json")
    assert ok.status_code == 200
    session, _ = _login("ada", device="ada-phone")
    assert session.device.verification_method == "approved_by_console"


@pytest.mark.django_db
def test_the_steward_is_no_exception(account, membership):
    """Holding the console doesn't approve the same person's family app phone."""
    from apps.platform.identity.models import ConsoleOffice

    ConsoleOffice.objects.filter(holder=_holder()).update(steward=account.person)
    with pytest.raises(DevicePendingError):
        _login("ada", device="ada-phone")


@pytest.mark.django_db
def test_an_authenticator_code_does_not_replace_approval(account, membership):
    from .test_authentication_hardening import _enable_totp, _login as _login_otp, _next_code

    _, token = _login_otp("laptop")
    secret, _ = _enable_totp(account, token)
    _holder()
    with pytest.raises(DevicePendingError):
        _login_otp("phone", otp=_next_code(secret, account))
    assert RegisteredDevice.objects.get(account=account, device_label="phone").status == PENDING


@pytest.mark.django_db
def test_spaces_around_a_password_never_count(account, membership):
    account.set_password(f"  {PASSWORD} ")
    account.save()
    for typed in (PASSWORD, f" {PASSWORD}", f"{PASSWORD}  "):
        assert account.check_password(typed)
    assert not account.check_password(PASSWORD.replace("H", " H"))  # a space inside is part of it
    assert not account.check_password("   ")
    session, _ = _login(" ada ", password=f" {PASSWORD}")
    assert session.account == account


@pytest.mark.django_db
def test_a_password_saved_with_its_spaces_still_works(account):
    from django.contrib.auth.hashers import make_password

    account.password = make_password(f" {PASSWORD}")
    assert account.check_password(f" {PASSWORD}")


@pytest.mark.django_db
def test_set_up_ignores_spaces_when_comparing_passwords():
    details = {"family_name": "Mensah", "legal_name": "Ama Mensah", "date_of_birth": "1980-01-01", "admin_username": "office",
               "admin_password": PASSWORD, "member_username": "ama", "member_password": f" {PASSWORD}"}
    with pytest.raises(Exception, match="different password"):
        first_setup.clean(details)


@pytest.mark.parametrize(("brand", "model", "name"), [
    ("samsung", "SM-S911B", "Samsung Galaxy S23"),
    ("google", "Pixel 8", "Google Pixel 8"),
    ("TECNO", "TECNO CK7n", "Tecno CAMON 20 Pro"),
    ("newmaker", "ZX-1", "Newmaker ZX-1"),
    ("samsung", "", ""),
])
def test_phones_are_named_as_they_are_sold(brand, model, name):
    assert device_names.phone_name(brand, model) == name


@pytest.mark.django_db
def test_the_phone_is_named_at_sign_in_and_an_old_name_is_replaced(account, membership):
    request = _request()
    request.META["HTTP_X_DEVICE_MODEL"] = "samsung|SM-S911B"
    from apps.platform.authn.services import login_with_password

    session, token = login_with_password(request=request, username="ada", password=PASSWORD, device_fingerprint="p", device_label="x")
    assert session.device.device_label == "Samsung Galaxy S23"
    device = session.device
    device.device_label = "Android app"  # registered before the apps sent their model
    device.save()
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}", HTTP_X_DEVICE_MODEL="samsung|SM-A155F")
    assert client.get("/api/v1/auth/session/").status_code == 200
    device.refresh_from_db()
    assert device.device_label == "Samsung Galaxy A15"
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}", HTTP_X_DEVICE_MODEL="google|Pixel 8")
    client.get("/api/v1/auth/session/")
    device.refresh_from_db()
    assert device.device_label == "Samsung Galaxy A15"  # a real name is never changed


@pytest.mark.django_db
def test_a_revoked_phone_stays_revoked(account, membership):
    _holder()
    RegisteredDevice.objects.create(account=account, device_label="Old", device_fingerprint_hash="h", status=AUTHORISED)
    with pytest.raises(DevicePendingError) as pending:
        _login("ada", device="phone")
    RegisteredDevice.objects.get(id=pending.value.details["device_id"]).revoke("lost")
    with pytest.raises(PermissionDeniedError, match="revoked"):
        _login("ada", device="phone")


@pytest.mark.django_db
def test_a_phone_recovered_on_still_waits(account, membership, family_group):
    from apps.platform.authn import recovery

    holder = _holder()
    device = RegisteredDevice.objects.create(account=account, device_label="Known", device_fingerprint_hash="k", status=AUTHORISED)
    recovery._trust_recovered_device(account, "new-phone", "New phone", _request())
    new = RegisteredDevice.objects.get(account=account, device_label="New phone")
    assert new.status == PENDING
    assert Notification.objects.filter(recipient=holder, source_object_id=str(new.id)).exists()
    device.refresh_from_db()
    assert device.status == AUTHORISED


@pytest.mark.django_db
@pytest.mark.parametrize(("scanned_before", "waits"), [(True, False), (False, True)])
def test_approving_a_circle_invite_approves_the_phone_that_scanned_it(family_group, scanned_before, waits):
    import datetime

    from apps.departments.circle import requests as circle
    from apps.departments.circle.models import CircleMemberType, CircleRequest
    from apps.departments.families.models import FamilyMembership
    from apps.platform.authn.services import login_with_password, reveal_enrolment
    from apps.platform.identity.models import Person, UserAccount

    ama = UserAccount.objects.create_user(username="ama", password=PASSWORD,
                                          person=Person.objects.create(legal_name="Ama", date_of_birth=datetime.date(1980, 1, 1)))
    FamilyMembership.objects.create(family_group=family_group, person=ama.person, status="active")
    holder = _holder()
    FamilyMembership.objects.create(family_group=family_group, person=holder.person, status="active")
    kind = CircleMemberType.objects.filter(family_group=family_group).first() or CircleMemberType.objects.create(
        family_group=family_group, name="Friend")
    invite = CircleRequest.objects.create(family_group=family_group, kind=CircleRequest.Kind.INVITE, requested_by=ama,
                                          legal_name="Kofi Mensah", code_hash=circle._hash("code"),
                                          expires_at=datetime.datetime.now(datetime.UTC) + datetime.timedelta(days=1))
    opened = lambda: circle.open_invite(code="code", device_fingerprint="kofi-phone", device_label="Samsung Galaxy S23")  # noqa: E731
    if scanned_before:
        opened()
    circle.decide(actor=holder, family_group=family_group, request_id=invite.id, approve=True, username="kofi.m",
                  date_of_birth=datetime.date(1970, 1, 1), type_ids=[str(kind.id)])
    password = reveal_enrolment(username="kofi.m", handoff_code=opened()["handoff_code"])
    signing_in = dict(request=_request(), username="kofi.m", password=password, device_fingerprint="kofi-phone", surface="outsider")
    if waits:
        with pytest.raises(DevicePendingError):
            login_with_password(**signing_in)
    else:
        session, _ = login_with_password(**signing_in)
        assert session.device.device_label == "Samsung Galaxy S23"
        with pytest.raises(DevicePendingError):  # and only that phone
            login_with_password(**{**signing_in, "device_fingerprint": "another"})
