from datetime import timedelta

import pytest
from django.conf import settings
from django.test import RequestFactory, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.platform.authn.authentication import SessionTokenAuthentication
from apps.platform.authn.models import AuthSession
from apps.platform.authn.services import login_with_password
from apps.platform.common.exceptions import ValidationPlatformError


@pytest.mark.django_db
def test_login_requires_password(account, membership, family_group):
    factory = RequestFactory()
    request = factory.post("/api/v1/auth/login/")
    request.request_id = "test"
    with pytest.raises(ValidationPlatformError):
        login_with_password(device_fingerprint="pytest-device", request=request, username="ada", password="")


@pytest.mark.django_db
def test_login_and_session_token(account, membership, family_group):
    factory = RequestFactory()
    request = factory.post("/api/v1/auth/login/")
    request.request_id = "test"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    session, token = login_with_password(
        request=request,
        username="ada",
        password="CorrectHorseBattery1!",
        family_group_id=str(family_group.id),
        device_fingerprint="device-1",
        device_label="Ada Laptop",
    )
    assert token
    assert session.family_group_id == family_group.id
    assert session.device is not None
    # The sign-in is remembered on the account (shown as "Last signed in").
    account.refresh_from_db()
    assert account.last_login == session.created_at
    assert session.device.status == "authorised"


@pytest.mark.django_db
def test_login_binds_sole_family_membership(account, membership, family_group):
    factory = RequestFactory()
    request = factory.post("/api/v1/auth/login/")
    request.request_id = "test"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    session, token = login_with_password(
        request=request,
        username="ada",
        password="CorrectHorseBattery1!",
        device_fingerprint="device-sole",
    )
    assert token
    assert session.family_group_id == family_group.id


@pytest.mark.django_db
@override_settings(SESSION_IDLE_TIMEOUT_SECONDS=3600)
def test_idle_lock_and_reauth(account, membership, family_group):
    client = APIClient()
    factory = RequestFactory()
    request = factory.post("/api/v1/auth/login/")
    request.request_id = "test"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    session, token = login_with_password(device_fingerprint="pytest-device", 
        request=request,
        username="ada",
        password="CorrectHorseBattery1!",
        family_group_id=str(family_group.id),
    )

    # Force last activity into the past beyond the idle timeout.
    AuthSession.objects.filter(id=session.id).update(
        last_activity_at=timezone.now() - timedelta(seconds=settings.SESSION_IDLE_TIMEOUT_SECONDS + 5)
    )

    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    blocked = client.get("/api/v1/departments/")
    assert blocked.status_code == 401
    assert blocked.json()["error"]["code"] == "session_idle_locked"

    # Refresh/navigation cannot unlock, still locked.
    blocked_again = client.get("/api/v1/departments/")
    assert blocked_again.status_code == 401

    unlock = client.post(
        "/api/v1/auth/reauthenticate/", {"password": "CorrectHorseBattery1!"}
    )
    assert unlock.status_code == 200
    assert unlock.json()["is_locked"] is False

    ok = client.get("/api/v1/departments/")
    assert ok.status_code == 200
    session.refresh_from_db()
    assert session.is_locked is False


@pytest.mark.django_db
@override_settings(SESSION_IDLE_TIMEOUT_SECONDS=60)
def test_authentication_locks_idle_session(account, membership, family_group):
    factory = RequestFactory()
    request = factory.post("/api/v1/auth/login/")
    request.request_id = "test"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    session, token = login_with_password(device_fingerprint="pytest-device", 
        request=request,
        username="ada",
        password="CorrectHorseBattery1!",
        family_group_id=str(family_group.id),
    )
    AuthSession.objects.filter(id=session.id).update(
        last_activity_at=timezone.now() - timedelta(seconds=120)
    )
    auth_request = factory.get("/api/v1/departments/")
    auth_request.META["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    user, auth = SessionTokenAuthentication().authenticate(auth_request)
    assert user == account
    assert auth_request.session_idle_locked is True
    auth.refresh_from_db()
    assert auth.is_locked is True


@pytest.mark.django_db
def test_device_identifier_alone_is_not_login(account):
    assert AuthSession.objects.count() == 0
    client = APIClient()
    response = client.get(
        "/api/v1/departments/", HTTP_X_DEVICE_FINGERPRINT="device-1"
    )
    assert response.status_code in (401, 403)


def _signed_in(family_group):
    factory = RequestFactory()
    request = factory.post("/api/v1/auth/login/")
    request.request_id = "test"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    return login_with_password(device_fingerprint="pytest-device", request=request, username="ada",
                               password="CorrectHorseBattery1!", family_group_id=str(family_group.id))


@pytest.mark.django_db
@override_settings(SESSION_IDLE_TIMEOUT_SECONDS=3600)
def test_a_quiet_refresh_does_not_keep_the_session_open(account, membership, family_group):
    """Screens that refresh by themselves are not someone using the app."""
    session, token = _signed_in(family_group)
    before = timezone.now() - timedelta(minutes=50)
    AuthSession.objects.filter(id=session.id).update(last_activity_at=before)
    request = RequestFactory().get("/api/v1/departments/", HTTP_AUTHORIZATION=f"Bearer {token}",
                                   HTTP_X_QUIET_REFRESH="1")
    SessionTokenAuthentication().authenticate(request)
    session.refresh_from_db()
    assert abs((session.last_activity_at - before).total_seconds()) < 1
    assert not session.is_locked


@pytest.mark.django_db
@override_settings(SESSION_IDLE_TIMEOUT_SECONDS=3600)
def test_a_quiet_refresh_still_locks_an_idle_session(account, membership, family_group):
    session, token = _signed_in(family_group)
    AuthSession.objects.filter(id=session.id).update(last_activity_at=timezone.now() - timedelta(minutes=61))
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}", HTTP_X_QUIET_REFRESH="1")
    assert client.get("/api/v1/departments/").json()["error"]["code"] == "session_idle_locked"


@pytest.mark.django_db
@override_settings(SESSION_IDLE_TIMEOUT_SECONDS=3600)
def test_an_ordinary_request_still_counts_as_activity(account, membership, family_group):
    session, token = _signed_in(family_group)
    AuthSession.objects.filter(id=session.id).update(last_activity_at=timezone.now() - timedelta(minutes=50))
    request = RequestFactory().get("/api/v1/departments/", HTTP_AUTHORIZATION=f"Bearer {token}")
    SessionTokenAuthentication().authenticate(request)
    session.refresh_from_db()
    assert (timezone.now() - session.last_activity_at).total_seconds() < 5
