"""ADR 0003: sessions remember their surface, and the console answers console sessions only."""

import datetime

import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.authn.models import AuthenticationEvent
from apps.platform.authn.services import login_with_password
from apps.surfaces.sessions import SURFACE_REFUSED
from apps.platform.common.exceptions import PermissionDeniedError
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

PASSWORD = "CorrectHorseBattery1!"


def _login(username, surface=None, device=None):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    return login_with_password(
        request=request,
        username=username,
        password=PASSWORD,
        device_fingerprint=device or f"{username}-device",
        device_label="test",
        surface=surface,
    )


def _client(token):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


def _holder():
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1975, 1, 1))
    account = UserAccount.objects.create_user(
        username="holder", password=PASSWORD, person=person, is_staff=True, is_console_holder=True
    )
    ConsoleOffice.objects.create(holder=account)
    return account


def _outsider():
    person = Person.objects.create(legal_name="Outside Accountant", date_of_birth=datetime.date(1980, 3, 3))
    return UserAccount.objects.create_user(username="outsider", password=PASSWORD, person=person, realm="outside")


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_each_account_gets_its_own_surface_when_none_is_asked_for(account, membership):
    _holder()
    _outsider()
    assert _login("holder")[0].surface == "console"
    assert _login("ada")[0].surface == "family"
    assert _login("outsider")[0].surface == "outsider"


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_console_endpoints_answer_console_sessions_only(account, membership, settings):
    settings.SURFACE_LOCK_ENABLED = False
    _holder()
    _, console_token = _login("holder", surface="console")
    _, phone_token = _login("holder", surface="family")
    _, ada_token = _login("ada", surface="console")

    console = _client(console_token)
    assert console.get("/api/v1/auth/console/devices/").status_code == 200
    assert console.get("/api/v1/ops/status/").status_code in (200, 503)

    for token in (phone_token, ada_token):
        other = _client(token)
        assert other.get("/api/v1/auth/console/devices/").status_code == 403
        assert other.get("/api/v1/auth/console/audit/").status_code == 403
        assert other.get("/api/v1/ops/status/").status_code == 403


@pytest.mark.django_db
def test_lock_off_keeps_family_accounts_working_on_the_web(account, membership, settings):
    settings.SURFACE_LOCK_ENABLED = False
    session, token = _login("ada", surface="console")
    assert session.surface == "family"
    me = _client(token).get("/api/v1/auth/session/").json()
    assert me["surface"] == "family"
    assert me["surface_lock_enabled"] is False


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_lock_on_refuses_every_wrong_surface_with_the_same_message(account, membership, settings):
    settings.SURFACE_LOCK_ENABLED = True
    _holder()
    _outsider()
    wrong = [("ada", "console"), ("ada", "outsider"), ("holder", "family"), ("holder", "outsider"), ("outsider", "family"), ("outsider", "console")]
    messages = set()
    for username, surface in wrong:
        with pytest.raises(PermissionDeniedError) as refused:
            _login(username, surface=surface)
        messages.add(str(refused.value.message if hasattr(refused.value, "message") else refused.value))
    assert messages == {SURFACE_REFUSED}
    assert AuthenticationEvent.objects.filter(event_type="surface_refused").count() == len(wrong)

    assert _login("ada", surface="family")[0].surface == "family"
    assert _login("holder", surface="console")[0].surface == "console"
    assert _login("outsider", surface="outsider")[0].surface == "outsider"


@pytest.mark.django_db
def test_unknown_surface_is_rejected(account, membership):
    with pytest.raises(Exception, match="Unknown surface"):
        _login("ada", surface="admin")
