"""Operations overview stage 1: the services the apps rely on beyond the server itself (email, push, FamilyAI)
and the console. Each reports settings that are on or off, and counts: never a key, an address or a message."""

from __future__ import annotations

import datetime
import urllib.error
import urllib.request
from decimal import Decimal

from django.conf import settings
from django.db.models import Q, Sum
from django.utils import timezone

from .check_base import (
    TIMEOUT_SECONDS,
    CheckResult,
    environment_name,
    safe_location,
    timed,
)
from .models import InfrastructureComponent, Status

Kind = InfrastructureComponent.Kind
DAY = datetime.timedelta(hours=24)
DELIVERED = ("sent", "delivered")
FAILED = ("failed", "retrying")
# Every phone it was for had removed the app: news about that phone, not about whether push works.
APP_REMOVED = Q(error__regex=r"^DeviceNotRegistered(; DeviceNotRegistered)*$")
READY_PATH = "/api/v1/health/ready/"
SERVER_TIMEOUT_SECONDS = 8.0  # it goes through the console's address, as the phones and browsers do
CENTS_OF_A_CENT = Decimal("0.0001")
# Where a missing sender is expected; anywhere else it needs attention.
SETUP_OPTIONAL = {"development", "testing"}


def _not_set_up() -> str:
    return Status.SKIPPED if environment_name() in SETUP_OPTIONAL else Status.DEGRADED


def _delivery_counts(channel: str) -> dict:
    from apps.platform.notifications.models import NotificationDelivery

    recent = NotificationDelivery.objects.filter(channel=channel, attempted_at__gte=timezone.now() - DAY)
    failed = recent.filter(status__in=FAILED).exclude(APP_REMOVED)
    tried = recent.filter(status__in=DELIVERED) | failed
    last = tried.order_by("-attempted_at").values_list("status", "attempted_at").first()
    return {
        "sent_24h": recent.filter(status__in=DELIVERED).count(),
        "failed_24h": failed.count(),
        "last_failed": bool(last and last[0] in FAILED),
        "last_sent_at": last[1].isoformat() if last else None,
    }


def _email_sender() -> str:
    return settings.EMAIL_PROVIDER or ("smtp" if settings.EMAIL_HOST else "none")


def _from_last(counts: dict) -> str:
    """How the newest one ended says whether it works now: once one goes out, earlier failures are over."""
    if not counts["last_failed"]:
        return Status.OK
    return Status.DEGRADED if counts["sent_24h"] else Status.DOWN


def check_email() -> CheckResult:
    result = CheckResult(key="email", name="Email", kind=Kind.EXTERNAL, status=Status.DOWN)
    sender = _email_sender()
    try:
        from apps.platform.notifications import email_log

        counts = email_log.last_day()  # every email, sign-in and reset codes included
    except Exception as exc:  # report, don't raise: this is a health check
        result.detail = {"sender": sender, "error": type(exc).__name__}
        return result
    result.status = _not_set_up() if sender == "none" else _from_last(counts)
    result.detail = {"sender": sender, **counts}
    return result


def check_push() -> CheckResult:
    result = CheckResult(key="push", name="Push notifications", kind=Kind.EXTERNAL, status=Status.DOWN)
    provider = (getattr(settings, "PUSH_PROVIDER", "") or "").lower()
    try:
        counts = _delivery_counts("push")
    except Exception as exc:
        result.detail = {"provider": provider or None, "error": type(exc).__name__}
        return result
    result.detail = {"provider": provider or None, **counts}
    result.status = _from_last(counts) if provider == "expo" else _not_set_up()
    return result


def _assistant_activity() -> dict:
    from apps.platform.assistant.models import AssistantMessage, AssistantProviderUsage

    today = timezone.localdate()
    month = AssistantProviderUsage.objects.filter(month=today.replace(day=1)).aggregate(
        questions=Sum("questions"), cost=Sum("cost_usd"),
    )
    return {
        "answers_today": AssistantMessage.objects.filter(role="answer", created_at__date=today).count(),
        "questions_this_month": month["questions"] or 0,
        "cost_usd_this_month": str(Decimal(month["cost"] or 0).quantize(CENTS_OF_A_CENT)),
    }


def check_familyai() -> CheckResult:
    from apps.platform.assistant import providers

    result = CheckResult(key="familyai", name="FamilyAI", kind=Kind.EXTERNAL, status=Status.DOWN)
    name = (getattr(settings, "ASSISTANT_PROVIDER", "") or "").strip().lower()
    if not name:
        result.status = Status.SKIPPED
        result.detail = {"provider": None, "reason": "Not set up"}
        return result
    try:
        provider = providers.get_provider("chat")
        ready, why = provider.ready()
        last_error = providers.last_error()
        if ready:
            (answers, why), result.latency_ms = timed(provider.reachable)
            result.status = Status.DOWN if not answers else Status.DEGRADED if last_error else Status.OK
        else:
            result.status = Status.DEGRADED
        result.detail = {
            "provider": getattr(provider, "name", "") or name,
            "model": getattr(provider, "model", "") or getattr(settings, "ASSISTANT_MODEL", ""),
            "ready": ready,
            "reason": why,
            "last_error": last_error,
            **_assistant_activity(),
        }
    except Exception as exc:
        result.status = Status.DOWN
        result.detail = {"provider": name, "error": type(exc).__name__}
    return result


def _fetch_status(url: str, timeout: float) -> int:
    """The HTTP status the address answers with. An error status is an answer, not a failure."""
    request = urllib.request.Request(url, method="GET", headers={"User-Agent": "FamilyOS-health-check"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status
    except urllib.error.HTTPError as exc:
        return exc.code


def check_console() -> CheckResult:
    url = getattr(settings, "WEB_APP_URL", "") or ""
    result = CheckResult(key="console", name="Console (website)", kind=Kind.CLIENT, status=Status.DOWN,
                         location=safe_location(url))
    if not url.lower().startswith(("http://", "https://")):
        result.detail = {"error": "not a web address"}
        return result
    try:
        code, result.latency_ms = timed(lambda: _fetch_status(url, TIMEOUT_SECONDS))
    except Exception as exc:
        result.detail = {"error": type(exc).__name__}
        return result
    result.detail = {"http_status": code}
    result.status = Status.DEGRADED if code >= 400 else Status.OK
    return result


def _answers(url: str, timeout: float) -> bool:
    try:
        return _fetch_status(url, timeout) < 500
    except Exception:  # noqa: BLE001 - no answer is the finding
        return False


def server_answers() -> bool | None:
    """Whether the web server answers from outside, through the console's address. None when the console itself doesn't
    answer: then nothing can be said about the server."""
    base = (getattr(settings, "WEB_APP_URL", "") or "").rstrip("/")
    if not base.lower().startswith(("http://", "https://")):
        return None
    for _ in range(2):  # one lost request isn't an outage
        try:
            if _fetch_status(base + READY_PATH, SERVER_TIMEOUT_SECONDS) in (200, 503):  # 503: it answered "not ready"
                return True
        except Exception:  # noqa: BLE001 - tried again, then reported below
            pass
    return False if _answers(base, SERVER_TIMEOUT_SECONDS) else None


SERVICE_CHECKS = {"email": check_email, "push": check_push, "familyai": check_familyai, "console": check_console}
