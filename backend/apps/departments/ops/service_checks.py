"""Operations overview stage 1: the services the apps rely on beyond the server itself (email, push, FamilyAI)
and the console. Each reports settings that are on or off, and counts: never a key, an address or a message."""

from __future__ import annotations

import datetime
import urllib.error
import urllib.request
from decimal import Decimal

from django.conf import settings
from django.db.models import Sum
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
FAILED = ("failed",)
CENTS_OF_A_CENT = Decimal("0.0001")
# Where a missing sender is expected; anywhere else it needs attention.
SETUP_OPTIONAL = {"development", "testing"}


def _not_set_up() -> str:
    return Status.SKIPPED if environment_name() in SETUP_OPTIONAL else Status.DEGRADED


def _delivery_counts(channel: str) -> dict:
    from apps.platform.notifications.models import NotificationDelivery

    recent = NotificationDelivery.objects.filter(channel=channel, attempted_at__gte=timezone.now() - DAY)
    failed = recent.filter(status__in=FAILED)
    last = failed.order_by("-attempted_at").values_list("attempted_at", flat=True).first()
    return {
        "sent_24h": recent.filter(status__in=DELIVERED).count(),
        "failed_24h": failed.count(),
        "last_failure_at": last.isoformat() if last else None,
    }


def _from_counts(counts: dict) -> str:
    if counts["failed_24h"] and not counts["sent_24h"]:
        return Status.DOWN
    return Status.DEGRADED if counts["failed_24h"] else Status.OK


def _email_sender() -> str:
    return settings.EMAIL_PROVIDER or ("smtp" if settings.EMAIL_HOST else "none")


def check_email() -> CheckResult:
    result = CheckResult(key="email", name="Email", kind=Kind.EXTERNAL, status=Status.DOWN)
    sender = _email_sender()
    try:
        counts = _delivery_counts("email")
    except Exception as exc:  # report, don't raise: this is a health check
        result.detail = {"sender": sender, "error": type(exc).__name__}
        return result
    result.detail = {"sender": sender, **counts}
    result.status = _not_set_up() if sender == "none" else _from_counts(counts)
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
    result.status = _from_counts(counts) if provider == "expo" else _not_set_up()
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
        result.detail = {
            "provider": name,
            "model": getattr(provider, "model", "") or getattr(settings, "ASSISTANT_MODEL", ""),
            "ready": ready,
            "reason": why,
            **_assistant_activity(),
        }
        result.status = Status.OK if ready else Status.DEGRADED
    except Exception as exc:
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
    result.status = Status.DEGRADED if code >= 500 else Status.OK
    return result


SERVICE_CHECKS = [check_email, check_push, check_familyai, check_console]
