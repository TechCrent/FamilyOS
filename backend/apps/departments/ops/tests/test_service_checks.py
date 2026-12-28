"""Operations overview stage 1: where the server runs, and the Email, Push, FamilyAI and Console checks."""

import datetime
import json
from decimal import Decimal

import pytest
from django.core.cache import cache
from django.utils import timezone

from apps.departments.ops import checks, service_checks, services
from apps.departments.ops.deployment import deployment_info
from apps.departments.ops.models import HealthSnapshot
from apps.platform.assistant import providers
from apps.platform.assistant.providers.anthropic import AnthropicProvider
from apps.platform.notifications import email_log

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


def _send(monkeypatch, works=True):
    from django.core.mail import EmailMessage

    from apps.platform.notifications import channels

    def go(self, fail_silently=False):
        if not works:
            raise ConnectionRefusedError("no")
        return 1

    monkeypatch.setattr(EmailMessage, "send", go)
    if works:
        return channels.send_security_email("a@example.com", "Reset code", "123456")
    with pytest.raises(channels.ChannelError):
        channels.send_security_email("a@example.com", "Reset code", "123456")


def test_every_email_counts_and_the_newest_says_whether_email_works(settings, monkeypatch):
    settings.EMAIL_PROVIDER = "resend"
    cache.clear()
    assert service_checks.check_email().status == "ok"  # nothing tried yet
    _send(monkeypatch, works=False)
    assert service_checks.check_email().status == "down"
    _send(monkeypatch)
    result = service_checks.check_email()
    assert result.status == "ok"  # a reset code went out, so email works again
    assert result.detail["sender"] == "resend"
    assert result.detail["sent_24h"] == 1 and result.detail["failed_24h"] == 1
    _send(monkeypatch, works=False)
    assert service_checks.check_email().status == "degraded"
    shown = json.dumps(service_checks.check_email().as_dict())
    assert "example.com" not in shown and "123456" not in shown


def test_emails_from_before_the_last_day_are_not_counted(settings, monkeypatch):
    from apps.platform.notifications import email_log

    settings.EMAIL_PROVIDER = "resend"
    cache.clear()
    _send(monkeypatch)
    later = timezone.now() + datetime.timedelta(hours=25)
    monkeypatch.setattr(email_log.timezone, "now", lambda: later)
    assert email_log.last_day()["sent_24h"] == 0 and email_log.sent_today() == 0


def test_a_broken_cache_never_stops_an_email(monkeypatch):
    from apps.platform.notifications import email_log

    def broken(*a, **k):
        raise ConnectionError("no cache")

    monkeypatch.setattr(email_log.cache, "add", broken)
    assert _send(monkeypatch)["provider"] == "email"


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
    _delivery(ada, "push", "failed", hours_ago=0.5)
    assert service_checks.check_push().status == "degraded"
    _delivery(ada, "push", "sent", hours_ago=0.2)
    assert service_checks.check_push().status == "ok"  # the newest one went out, so push works


@pytest.mark.django_db
def test_a_push_still_being_tried_again_counts_and_a_removed_app_does_not(settings, family_group):
    settings.PUSH_PROVIDER = "expo"
    ada = _account("ada", family_group)
    gone = _delivery(ada, "push", "failed")
    type(gone).objects.filter(id=gone.id).update(error="DeviceNotRegistered; DeviceNotRegistered")
    result = service_checks.check_push()
    assert result.status == "ok" and result.detail["failed_24h"] == 0
    _delivery(ada, "push", "retrying", hours_ago=0.2)
    assert service_checks.check_push().status == "down"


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
    settings.ASSISTANT_API_KEY = "test-key"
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


@pytest.mark.parametrize("code", [403, 404, 500])
def test_a_console_that_answers_with_an_error_is_not_working(settings, monkeypatch, code):
    settings.WEB_APP_URL = "https://console.example.com"
    monkeypatch.setattr(service_checks, "_fetch_status", lambda url, timeout: code)
    assert service_checks.check_console().status == "degraded"


# ---- accuracy -------------------------------------------------------------------


def test_an_address_the_email_service_refuses_is_said_until_an_email_goes_out(settings, monkeypatch):
    settings.EMAIL_PROVIDER = "resend"
    email_log.record(sent=False, address_refused=True)
    result = service_checks.check_email()
    assert result.status == "down" and result.detail["address_refused"]
    _send(monkeypatch)
    result = service_checks.check_email()
    assert result.status == "ok" and result.detail["address_refused"] is False


@pytest.mark.django_db
def test_familyai_really_asks_its_provider(settings, monkeypatch):
    settings.ASSISTANT_PROVIDER, settings.ASSISTANT_API_KEY = "anthropic", "test-key"
    assert service_checks.check_familyai().status == "ok"
    monkeypatch.setattr(AnthropicProvider, "reachable", lambda self: (False, "its API key was refused"))
    result = service_checks.check_familyai()
    assert result.status == "down" and result.detail["reason"] == "its API key was refused"


@pytest.mark.django_db
def test_an_unanswered_question_shows_until_one_is_answered(settings, monkeypatch):
    settings.ASSISTANT_PROVIDER, settings.ASSISTANT_API_KEY = "anthropic", "test-key"

    def fail(self, **kw):
        raise providers.ProviderUnavailable("The assistant couldn't answer. Try again.")

    monkeypatch.setattr(AnthropicProvider, "answer", fail)
    with pytest.raises(providers.ProviderUnavailable):
        providers.ask("chat")
    result = service_checks.check_familyai()
    assert result.status == "degraded" and "couldn't answer" in result.detail["last_error"]
    monkeypatch.setattr(AnthropicProvider, "answer", lambda self, **kw: providers.Answer(parts=[]))
    providers.ask("chat")
    assert service_checks.check_familyai().status == "ok"


@pytest.mark.django_db
def test_the_worker_never_reports_the_web_servers_disk_or_settings(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    services.run_from_worker()
    keys = set(HealthSnapshot.objects.values_list("component_key", flat=True))
    assert "file-storage" not in keys and "application" not in keys and "database" in keys


@pytest.mark.django_db
def test_the_web_server_records_itself_when_asked_if_it_is_ready(client, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    for _ in range(3):
        assert client.get(service_checks.READY_PATH).status_code == 200
    assert sorted(HealthSnapshot.objects.values_list("component_key", flat=True)) == ["application", "file-storage"]
    detail = HealthSnapshot.objects.get(component_key="file-storage").detail
    assert detail["total_mb"] >= detail["free_mb"] > 0


@pytest.mark.django_db
def test_a_server_that_does_not_answer_is_recorded_as_down(settings, monkeypatch):
    settings.WEB_APP_URL = "https://console.example.com"
    monkeypatch.setattr(service_checks, "_fetch_status", lambda url, timeout: 502 if url.endswith("/ready/") else 200)
    services.run_from_worker()
    assert HealthSnapshot.objects.get(component_key="application").status == "down"


@pytest.mark.django_db
def test_with_the_console_out_too_nothing_is_said_about_the_server(settings, monkeypatch):
    settings.WEB_APP_URL = "https://console.example.com"
    monkeypatch.setattr(service_checks, "_fetch_status", lambda url, timeout: 502)
    services.run_from_worker()
    assert not HealthSnapshot.objects.filter(component_key="application").exists()


@pytest.mark.django_db
def test_one_service_can_be_checked_by_itself(family_group):
    _account("tech", family_group, staff=True)
    tech = _client("tech", family_group)
    url = "/api/v1/ops/checks/run/"
    assert tech.post(url, {"service": "email"}, format="json").status_code == 200
    assert list(HealthSnapshot.objects.values_list("component_key", flat=True)) == ["email"]
    assert tech.post(url, {"service": "nonsense"}, format="json").status_code == 400
    assert HealthSnapshot.objects.count() == 1
