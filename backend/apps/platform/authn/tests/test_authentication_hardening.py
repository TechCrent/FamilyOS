"""D13 Phase 2: device trust, authenticator MFA, failed-login protection,
password change and session management (D13 spec §4-§6)."""

import datetime

import pytest
from django.test import RequestFactory
from freezegun import freeze_time
from rest_framework.test import APIClient

from apps.platform.authn import services, totp
from apps.platform.authn.models import AuthSession, MfaRecoveryCode, RegisteredDevice, TotpAuthenticator
from apps.platform.common.exceptions import (
    DevicePendingError,
    MfaRequiredError,
    PermissionDeniedError,
    TooManyAttemptsError,
    ValidationPlatformError,
)

PASSWORD = "CorrectHorseBattery1!"


def _request():
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    return request


def _login(device="laptop", password=PASSWORD, otp="", username="ada"):
    return services.login_with_password(
        request=_request(), username=username, password=password,
        device_fingerprint=device, device_label=device, otp_code=otp,
    )


def _client(token):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return c


def _enable_totp(account, token):
    c = _client(token)
    setup = c.post("/api/v1/auth/mfa/totp/setup/", {"password": PASSWORD}, format="json").json()
    secret = setup["secret"]
    code = totp.code_at_step(secret, totp.current_step())
    confirmed = c.post("/api/v1/auth/mfa/totp/confirm/", {"code": code}, format="json").json()
    return secret, confirmed["recovery_codes"]


def _next_code(secret, account):
    """A code for a step after the last one used (codes can't be replayed)."""
    last = TotpAuthenticator.objects.get(account=account).last_used_step
    return totp.code_at_step(secret, max(totp.current_step(), last + 1))


# ---- TOTP algorithm -------------------------------------------------------------


def test_totp_matches_rfc6238_test_vector():
    # RFC 6238 Appendix B, SHA-1, T=59 -> 94287082 (8 digits); 6-digit form 287082.
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert totp.code_at_step(secret, 59 // 30) == "287082"


def test_totp_rejects_replay_and_bad_input():
    secret = totp.new_secret()
    step = totp.current_step()
    code = totp.code_at_step(secret, step)
    assert totp.verify(secret, code) == step
    assert totp.verify(secret, code, last_used_step=step) is None
    assert totp.verify(secret, "12345") is None
    assert totp.verify(secret, "abcdef") is None


# ---- devices -------------------------------------------------------------------


@pytest.mark.django_db
def test_device_identifier_is_required(account, membership):
    with pytest.raises(ValidationPlatformError, match="device identifier"):
        _login(device="")


@pytest.mark.django_db
def test_first_device_trusted_later_devices_need_approval(account, membership):
    first, token = _login("laptop")
    assert first.device.verification_method == "first_device"

    with pytest.raises(DevicePendingError) as pending:
        _login("phone")
    phone_id = pending.value.details["device_id"]
    assert RegisteredDevice.objects.get(id=phone_id).status == RegisteredDevice.Status.PENDING

    c = _client(token)
    wrong = c.post(f"/api/v1/auth/devices/{phone_id}/authorise/", {"password": "nope"}, format="json")
    assert wrong.status_code == 403
    own = c.post(f"/api/v1/auth/devices/{phone_id}/authorise/", {"password": PASSWORD}, format="json")
    assert own.status_code == 403
    assert RegisteredDevice.objects.get(id=phone_id).status == RegisteredDevice.Status.PENDING


@pytest.mark.django_db
def test_member_cannot_reauthorise_a_revoked_phone(account, membership):
    _, laptop_token = _login("laptop")
    with pytest.raises(DevicePendingError) as pending:
        _login("phone")
    phone_id = pending.value.details["device_id"]
    c = _client(laptop_token)
    refused = c.post(f"/api/v1/auth/devices/{phone_id}/authorise/", {"password": PASSWORD}, format="json")
    assert refused.status_code == 403
    c.post(f"/api/v1/auth/devices/{phone_id}/revoke/", {"reason": "lost"}, format="json")
    with pytest.raises(PermissionDeniedError, match="revoked"):
        _login("phone")


@pytest.mark.django_db
def test_session_without_a_device_is_refused(account, membership):
    session, raw = AuthSession.issue(account=account)  # legacy: no device
    assert session.device_id is None
    assert _client(raw).get("/api/v1/auth/session/").status_code in (401, 403)


# ---- authenticator MFA -----------------------------------------------------------


@pytest.mark.django_db
def test_totp_setup_needs_password_and_confirmation(account, membership):
    _, token = _login()
    c = _client(token)
    assert c.post("/api/v1/auth/mfa/totp/setup/", {"password": "nope"}, format="json").status_code == 403
    setup = c.post("/api/v1/auth/mfa/totp/setup/", {"password": PASSWORD}, format="json").json()
    assert setup["otpauth_uri"].startswith("otpauth://totp/")
    # Unconfirmed: sign-in is unchanged.
    _login()
    bad = c.post("/api/v1/auth/mfa/totp/confirm/", {"code": "000000"}, format="json")
    assert bad.status_code == 400
    # The secret is stored encrypted, never as plain text.
    stored = TotpAuthenticator.objects.get(account=account).secret_encrypted
    assert setup["secret"] not in stored


@pytest.mark.django_db
def test_sign_in_requires_the_second_factor_once_enabled(account, membership):
    _, token = _login()
    secret, recovery = _enable_totp(account, token)
    assert len(recovery) == 10
    assert c_status(token)["totp_enabled"] is True

    with pytest.raises(MfaRequiredError):
        _login()
    with pytest.raises(PermissionDeniedError):
        _login(otp="000000")

    session, _ = _login(otp=_next_code(secret, account))
    assert session.auth_methods == ["password", "totp"]
    assert session.auth_strength == "multi_factor"


def c_status(token):
    return _client(token).get("/api/v1/auth/mfa/").json()


@pytest.mark.django_db
def test_authenticator_code_cannot_be_reused(account, membership):
    _, token = _login()
    secret, _ = _enable_totp(account, token)
    code = _next_code(secret, account)
    _login(otp=code)
    with pytest.raises(PermissionDeniedError):
        _login(otp=code)


@pytest.mark.django_db
def test_recovery_code_works_once(account, membership):
    _, token = _login()
    _, recovery = _enable_totp(account, token)
    session, _ = _login(otp=recovery[0])
    assert session.auth_methods == ["password", "recovery_code"]
    with pytest.raises(PermissionDeniedError):
        _login(otp=recovery[0])
    assert MfaRecoveryCode.objects.filter(account=account, used_at__isnull=True).count() == 9


@pytest.mark.django_db
def test_authenticator_code_authorises_a_new_device(account, membership):
    _, token = _login("laptop")
    secret, _ = _enable_totp(account, token)
    session, _ = _login("phone", otp=_next_code(secret, account))
    assert session.device.verification_method == "totp"


@pytest.mark.django_db
def test_turning_off_mfa_needs_password_and_code(account, membership):
    _, token = _login()
    secret, _ = _enable_totp(account, token)
    c = _client(token)
    assert c.post(
        "/api/v1/auth/mfa/totp/disable/", {"password": PASSWORD, "code": "000000"}, format="json"
    ).status_code == 403
    ok = c.post(
        "/api/v1/auth/mfa/totp/disable/",
        {"password": PASSWORD, "code": _next_code(secret, account)},
        format="json",
    )
    assert ok.json() == {"totp_enabled": False}
    _login()  # password alone works again


# ---- failed-login protection -----------------------------------------------------


@pytest.mark.django_db
def test_lockout_after_repeated_failures_then_recovers(account, membership, settings):
    settings.LOGIN_MAX_FAILURES = 3
    settings.LOGIN_LOCKOUT_MINUTES = 15
    start = datetime.datetime(2026, 11, 9, 12, 0, tzinfo=datetime.timezone.utc)
    with freeze_time(start):
        for _ in range(3):
            with pytest.raises(PermissionDeniedError):
                _login(password="wrong-password")
        with pytest.raises(TooManyAttemptsError):
            _login()  # even the right password is refused while locked out
    with freeze_time(start + datetime.timedelta(minutes=16)):
        _login()


# ---- password change and sessions --------------------------------------------------


@pytest.mark.django_db
def test_password_change_ends_other_sessions(account, membership):
    current, token = _login("laptop")
    other, _ = _login("laptop")
    c = _client(token)
    assert c.post(
        "/api/v1/auth/password/change/",
        {"current_password": "nope", "new_password": "AnotherLongPassphrase9!"},
        format="json",
    ).status_code == 403
    weak = c.post(
        "/api/v1/auth/password/change/",
        {"current_password": PASSWORD, "new_password": "123"},
        format="json",
    )
    assert weak.status_code == 400
    ok = c.post(
        "/api/v1/auth/password/change/",
        {"current_password": PASSWORD, "new_password": "AnotherLongPassphrase9!"},
        format="json",
    )
    assert ok.json() == {"password_changed": True, "other_sessions_ended": 1}
    other.refresh_from_db()
    current.refresh_from_db()
    assert other.is_active is False and current.is_active is True
    _login(password="AnotherLongPassphrase9!")


@pytest.mark.django_db
def test_list_and_remotely_end_sessions(account, membership):
    _, token = _login("laptop")
    second, second_token = _login("laptop")
    c = _client(token)
    listed = c.get("/api/v1/auth/sessions/").json()
    assert len(listed) == 2
    assert sum(1 for s in listed if s["is_current"]) == 1
    c.post(f"/api/v1/auth/sessions/{second.id}/revoke/", {}, format="json")
    assert _client(second_token).get("/api/v1/auth/session/").status_code in (401, 403)
    assert len(c.get("/api/v1/auth/sessions/").json()) == 1
