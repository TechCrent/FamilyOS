"""Operations overview stage 1: where the server runs, and the Email, Push, FamilyAI and Console checks."""

import datetime
import json
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.departments.ops import checks, service_checks, services
from apps.departments.ops.deployment import deployment_info
from apps.departments.ops.models import HealthSnapshot

from .test_ops import _account, _client


# ---- where it runs --------------------------------------------------------------------


def test_with_nothing_set_it_says_this_computer_or_your_server(settings):
    settings.HOSTING_NAME = settings.HOSTING_REGION = settings.RELEASE = ""
    settings.APP_ENVIRONMENT = "development"
    info = deployment_info()
    assert info["label"] == "On this computer" and info["region"] is None and info["version"] is None and info["started_at"]
    settings.APP_ENVIRONMENT = "production"
    assert deployment_info()["label"] == "On your server"


@pytest.mark.django_db
def test_status_endpoint_uses_the_family_s_own_words(family_group, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.HOSTING_NAME, settings.HOSTING_REGION = "the cupboard server", "Home"
    settings.RELEASE = "64ab0d7f1e2d3c4b5a69"
    _account("tech", family_group, staff=True)
    where = _client("tech", family_group).get("/api/v1/ops/status/").json()["deployment"]
    assert (where["label"], where["region"], where["version"]) == ("Running on the cupboard server", "Home", "64ab0d7")


# ---- email ------------------------------------------------------------------------------


def _delivery(account, channel, status, hours_ago=1):
    from apps.platform.notifications.models import Notification, NotificationDelivery

    note = Notification.objects.create(recipient=account, department="D20", title="t")
    return NotificationDelivery.objects.create(
        notification=note, channel=channel, status=status,
        attempted_at=timezone.now() - datetime.timedelta(hours=hours_ago),
    )


@pytest.mark.django_db
def test_email_not_set_up_is_skipped_on_this_computer(settings):
    settings.EMAIL_PROVIDER = ""
    settings.EMAIL_HOST = ""
    settings.APP_ENVIRONMENT = "development"
    result = service_checks.check_email()
    assert result.key == "email" and result.status == "skipped"
    assert result.detail["sender"] == "none"


@pytest.mark.django_db
def test_email_not_set_up_needs_attention_when_deployed(settings):
    settings.EMAIL_PROVIDER = ""
    settings.EMAIL_HOST = ""
    settings.APP_ENVIRONMENT = "production"
    assert service_checks.check_email().status == "degraded"


@pytest.mark.django_db
def test_email_counts_the_last_day_only(settings, family_group):
    settings.EMAIL_PROVIDER = "resend"
    settings.ANYMAIL = {"RESEND_API_KEY": "secret-key-value"}
    ada = _account("ada", family_group)
    _delivery(ada, "email", "sent")
    _delivery(ada, "email", "delivered")
    _delivery(ada, "email", "sent", hours_ago=30)  # older than a day
    _delivery(ada, "email", "failed", hours_ago=30)
    _delivery(ada, "push", "failed")  # another channel
    result = service_checks.check_email()
    assert result.status == "ok"
    assert result.detail["sender"] == "resend"
    assert result.detail["sent_24h"] == 2 and result.detail["failed_24h"] == 0
    assert "secret-key-value" not in json.dumps(result.as_dict())


@pytest.mark.django_db
def test_some_failed_emails_need_attention_and_all_failed_is_down(settings, family_group):
    settings.EMAIL_PROVIDER = "resend"
    settings.ANYMAIL = {"RESEND_API_KEY": "secret-key-value"}
    ada = _account("ada", family_group)
    _delivery(ada, "email", "failed")
    assert service_checks.check_email().status == "down"
    _delivery(ada, "email", "sent")
    result = service_checks.check_email()
    assert result.status == "degraded" and result.detail["failed_24h"] == 1
    assert result.detail["last_failure_at"]


# ---- push -------------------------------------------------------------------------------


@pytest.mark.django_db
def test_push_not_set_up(settings):
    settings.PUSH_PROVIDER = ""
    settings.APP_ENVIRONMENT = "development"
    assert service_checks.check_push().status == "skipped"
    settings.APP_ENVIRONMENT = "production"
    assert service_checks.check_push().status == "degraded"


@pytest.mark.django_db
def test_push_counts_sent_and_failed(settings, family_group):
    settings.PUSH_PROVIDER = "expo"
    ada = _account("ada", family_group)
    _delivery(ada, "push", "sent")
    _delivery(ada, "push", "sent")
    _delivery(ada, "email", "failed")
    result = service_checks.check_push()
    assert result.key == "push" and result.status == "ok"
    assert result.detail == {**result.detail, "provider": "expo", "sent_24h": 2, "failed_24h": 0}
    _delivery(ada, "push", "failed")
    assert service_checks.check_push().status == "degraded"


# ---- FamilyAI ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_familyai_not_set_up_is_skipped(settings):
    settings.ASSISTANT_PROVIDER = ""
    result = service_checks.check_familyai()
    assert result.key == "familyai" and result.status == "skipped"


@pytest.mark.django_db
def test_familyai_without_its_key_needs_attention(settings):
    settings.ASSISTANT_PROVIDER = "anthropic"
    settings.ASSISTANT_API_KEY = ""
    result = service_checks.check_familyai()
    assert result.status == "degraded" and result.detail["ready"] is False
    assert result.detail["reason"] == "needs an API key"


@pytest.mark.django_db
def test_familyai_reports_answers_today_and_the_month(settings, family_group):
    from apps.platform.assistant.models import (
        AssistantConversation,
        AssistantMessage,
        AssistantProviderUsage,
    )

    settings.ASSISTANT_PROVIDER = "anthropic"
    settings.ASSISTANT_API_KEY = "sk-ant-secret-value"
    settings.ASSISTANT_MODEL = "claude-haiku-5-5"
    ada = _account("ada", family_group)
    convo = AssistantConversation.objects.create(account=ada, family_group=family_group, title="x",
                                                 updated_at=timezone.now())
    AssistantMessage.objects.create(conversation=convo, role="question", text="private question")
    AssistantMessage.objects.create(conversation=convo, role="answer", text="private answer")
    old = AssistantMessage.objects.create(conversation=convo, role="answer", text="older")
    AssistantMessage.objects.filter(id=old.id).update(created_at=timezone.now() - datetime.timedelta(days=2))
    month = timezone.localdate().replace(day=1)
    AssistantProviderUsage.objects.create(family_group=family_group, month=month, provider="anthropic",
                                          questions=12, cost_usd=Decimal("1.2345"))
    result = service_checks.check_familyai()
    assert result.status == "ok"
    assert result.detail["provider"] == "anthropic" and result.detail["model"] == "claude-haiku-5-5"
    assert result.detail["answers_today"] == 1
    assert result.detail["questions_this_month"] == 12 and result.detail["cost_usd_this_month"] == "1.2345"
    text = json.dumps(result.as_dict())
    assert "sk-ant" not in text and "private" not in text


# ---- console ------------------------------------------------------------------------------


def test_console_that_answers_is_working(settings, _console_answers):
    settings.WEB_APP_URL = "https://user:pw@console.example.com/"
    result = service_checks.check_console()
    assert result.key == "console" and result.status == "ok"
    assert result.latency_ms is not None
    assert result.location == "https://console.example.com"
    assert _console_answers == ["https://user:pw@console.example.com/"]


def test_console_with_a_server_error_needs_attention(settings, monkeypatch):
    settings.WEB_APP_URL = "https://console.example.com"
    monkeypatch.setattr(service_checks, "_fetch_status", lambda url, timeout: 503)
    result = service_checks.check_console()
    assert result.status == "degraded" and result.detail["http_status"] == 503


def test_console_that_cannot_be_reached_is_down(settings, monkeypatch):
    settings.WEB_APP_URL = "https://console.example.com"

    def refuse(url, timeout):
        raise ConnectionRefusedError("no")

    monkeypatch.setattr(service_checks, "_fetch_status", refuse)
    result = service_checks.check_console()
    assert result.status == "down" and result.detail["error"] == "ConnectionRefusedError"


def test_console_address_must_be_web(settings, _console_answers):
    settings.WEB_APP_URL = "file:///etc/passwd"
    result = service_checks.check_console()
    assert result.status == "down" and _console_answers == []


def test_console_probe_uses_a_short_timeout(settings, monkeypatch):
    seen = {}

    def fake(url, timeout):
        seen["timeout"] = timeout
        return 200

    settings.WEB_APP_URL = "https://console.example.com"
    monkeypatch.setattr(service_checks, "_fetch_status", fake)
    service_checks.check_console()
    assert seen["timeout"] <= checks.TIMEOUT_SECONDS


# ---- recorded with the rest ------------------------------------------------------------------


@pytest.mark.django_db
def test_new_checks_are_recorded_every_run(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    keys = {r.key for r in services.run_and_record()}
    assert {"email", "push", "familyai", "console"} <= keys
    assert set(HealthSnapshot.objects.values_list("component_key", flat=True)) >= {"email", "push", "familyai", "console"}
