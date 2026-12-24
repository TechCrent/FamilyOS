"""Two-step sign-in: a reminder a day, then nothing opens until it's on."""

import datetime
import uuid

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.platform.authn import two_step
from apps.platform.notifications.models import Notification

pytestmark = pytest.mark.django_db


@pytest.fixture
def client_for(family_group):
    def make(account):
        from apps.platform.authn.models import AuthSession, RegisteredDevice, hash_token

        raw = uuid.uuid4().hex
        device = RegisteredDevice.objects.create(account=account, device_label="Phone", device_fingerprint_hash=raw, status="authorised")
        AuthSession.objects.create(account=account, device=device, family_group=family_group, token_hash=hash_token(raw), surface="family",
                                   expires_at=timezone.now() + datetime.timedelta(hours=1))
        client = APIClient()
        account.details_confirmed_at = timezone.now()
        account.save(update_fields=["details_confirmed_at"])
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {raw}", HTTP_X_FAMILY_GROUP_ID=str(family_group.id))
        return client
    return make


@pytest.fixture
def member(account, membership):
    return account


@pytest.fixture
def other_member(other_account, family_group):
    from apps.departments.families.models import FamilyMembership

    FamilyMembership.objects.create(family_group=family_group, person=other_account.person, status="active")
    return other_account


@pytest.fixture(autouse=True)
def required(settings):
    settings.TWO_STEP_REQUIRED_FOR_ADULTS = True


def _due(account, **delta):
    account.two_step_due_at = timezone.now() + datetime.timedelta(**delta)
    account.save(update_fields=["two_step_due_at"])


def _titles(account):
    return list(Notification.objects.filter(recipient=account, metadata__two_step=True).order_by("created_at").values_list("title", flat=True))


def _yesterday(account):
    Notification.objects.filter(recipient=account).update(created_at=timezone.now() - datetime.timedelta(days=1))


def test_one_reminder_a_day_and_the_old_one_goes(member):
    _due(member, days=5)
    two_step.remind_daily()
    two_step.remind_daily()  # the same day again
    assert _titles(member) == ["Add two-step sign-in in the next 5 days"]
    _yesterday(member)
    two_step.remind_daily()
    assert len(_titles(member)) == 2
    assert Notification.objects.filter(recipient=member, metadata__two_step=True).exclude(status="dismissed").count() == 1


def test_the_last_one_comes_once_when_the_deadline_passes(member):
    _due(member, minutes=-5)
    two_step.remind_daily()
    _yesterday(member)
    _due(member, days=-2)
    two_step.remind_daily()
    assert _titles(member) == ["Add two-step sign-in to carry on"]


def test_after_the_deadline_only_setting_it_up_works(client_for, member):
    client = client_for(member)
    _due(member, days=1)
    assert client.get("/api/v1/notifications/").status_code == 200
    _due(member, minutes=-1)
    for path in ("notifications/", "tasks/", "finance/me/", "assistant/status/"):
        r = client.get(f"/api/v1/{path}")
        assert r.status_code == 403 and r.json()["error"]["code"] == "two_step_required", path
    assert client.get("/api/v1/auth/session/").json()["two_step_blocked"] is True
    assert client.get("/api/v1/auth/mfa/").json()["blocking"] is True


def test_nobody_is_reminded_once_it_is_on(member, monkeypatch):
    _due(member, days=3)
    monkeypatch.setattr(two_step, "is_on", lambda account: True)
    assert two_step.remind_daily() == 0 and _titles(member) == []


def test_the_reminder_goes_once_it_is_on(member):
    _due(member, days=3)
    two_step.remind(member)
    two_step.turned_on(member)
    assert not Notification.objects.filter(recipient=member, metadata__two_step=True).exclude(status=Notification.Status.DISMISSED).exists()
