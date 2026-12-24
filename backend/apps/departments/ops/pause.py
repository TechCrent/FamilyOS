"""The emergency shutdown: the state, how it starts and ends, and what it still lets through.

The state is a row in the database (ServicePause), so every web and worker process agrees and a restart
doesn't lose it. It is read through a short shared cache (CACHE_SECONDS), dropped whenever the state changes.

If the state can't be read (cache or database trouble) the service behaves as NOT paused and logs it: a
blip in the cache must not lock the family out of their own service. The shutdown only ever starts from a
deliberate, checked request; it never starts by itself.

While paused:
- the middleware answers 503 to everything except `allowed()` (below);
- the Celery gate (celery_gate.py) lets no task do work;
- nothing leaves by email or push (notifications.channels asks `refuse_outgoing()`), and no AI is asked
  (assistant providers ask `refuse_assistant()`, and a question under way stops at its next step);
- nothing is deleted. Deliveries that were waiting go out once the service is back, unless they have
  become stale (`release_held_deliveries`).
"""

from __future__ import annotations

import datetime
import logging
import re

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import ServicePause

logger = logging.getLogger("apps.departments.ops.pause")

CACHE_KEY = "ops:service_paused"
CACHE_SECONDS = 3
RETRY_AFTER_SECONDS = 60
PAUSED_BODY = {"error": {"code": "service_paused", "message": "Paused.", "details": None}}
SHUT_DOWN_WORD = "SHUT DOWN"
TURN_ON_WORD = "TURN ON"
MAX_REASON = 500
COMMAND_LABEL = "Server operator (command line)"
# A waiting email or push older than this when the service comes back is dropped rather than sent late.
DEFAULT_STALE_DELIVERY_HOURS = 6


def word_matches(given, expected: str) -> bool:
    """The confirming words, typed by a person: spaces and capitals don't matter, the words do."""
    return isinstance(given, str) and " ".join(given.split()).upper() == expected


# ---- reading the state ------------------------------------------------------------------------


def _cached():
    try:
        return cache.get(CACHE_KEY)
    except Exception:  # noqa: BLE001 - a cache blip must not lock the family out
        logger.exception("Pause state: cache unreadable, asking the database")
        return None


async def is_paused_async() -> bool:
    """For code running inside an event loop (an AI question under way), where the database can't be used
    directly: the cache answers, and a miss is read in a short-lived thread that closes its own connection."""
    import asyncio

    cached = _cached()
    if cached is not None:
        return bool(cached)

    def read() -> bool:
        from django.db import connections

        try:
            return is_paused()
        finally:
            connections.close_all()

    return await asyncio.to_thread(read)


def is_paused() -> bool:
    """Cheap: one shared-cache read, and a database read at most every CACHE_SECONDS. Never raises."""
    cached = _cached()
    if cached is not None:
        return bool(cached)
    try:
        value = ServicePause.objects.filter(active=True).exists()
    except Exception:  # noqa: BLE001 - treated as not paused, on purpose (see the module note)
        logger.exception("Pause state: database unreadable, behaving as not paused")
        return False
    try:
        cache.set(CACHE_KEY, int(value), CACHE_SECONDS)
    except Exception:  # noqa: BLE001
        logger.exception("Pause state: cache not writable")
    return value


def _forget() -> None:
    """The state changed: other processes must read it afresh (now, and again once the change is committed)."""
    def drop() -> None:
        try:
            cache.delete(CACHE_KEY)
        except Exception:  # noqa: BLE001
            logger.exception("Pause state: cache not clearable")

    drop()
    transaction.on_commit(drop)


def last_episode() -> ServicePause | None:
    return ServicePause.objects.order_by("-started_at").first()


def describe_last() -> dict | None:
    row = last_episode()
    if row is None:
        return None
    return {
        "started_at": row.started_at,
        "started_by": row.started_by_label or None,
        "ended_at": row.ended_at,
        "ended_by": row.ended_by_label or None,
        "reason": row.reason,
    }


# ---- which requests still get through ------------------------------------------------------------

# Exact paths only (a trailing slash is optional, because the router would add it). Anything else, in any
# spelling, is refused: no prefixes, no decoding, no case folding. The router sees the same decoded path.
_HEALTH = re.compile(r"^/api/v1/health(/[a-z0-9_-]+)?/?$")
_PAUSED = re.compile(r"^/api/v1/ops/paused/?$")
_LIFT = re.compile(r"^/api/v1/ops/shutdown/lift/?$")
_READ = frozenset({"GET", "HEAD"})
_SAFE_PATH = re.compile(r"^/[A-Za-z0-9/_-]*$")


def allowed(method: str, path: str, *, preflight: bool = False) -> bool:
    """May this request go through while paused? `path` is the one the router will use (request.path_info)."""
    method = (method or "").upper()
    if preflight and method == "OPTIONS":
        return True
    if not isinstance(path, str) or "//" in path or not _SAFE_PATH.fullmatch(path):
        return False  # dots, percent signs, backslashes, doubled slashes, non-ASCII: never matched
    if _HEALTH.fullmatch(path):
        return method in _READ
    if _PAUSED.fullmatch(path):
        return method in _READ
    if _LIFT.fullmatch(path):
        return method == "POST"
    return False


# ---- starting and ending ------------------------------------------------------------------------


def _audit(action: str, summary: str, *, actor, row: ServicePause, extra: dict | None = None) -> None:
    """One record in each family's log (the service is paused for all of them); one with no family if there is none."""
    from apps.departments.families.models import FamilyGroup
    from apps.platform.audit.services import record_audit

    metadata = {"reason": row.reason, "sign_out_everyone": row.sign_out_everyone, **(extra or {})}
    families = list(FamilyGroup.objects.filter(is_archived=False)) or [None]
    for family in families:
        record_audit(department="D20", action=action, summary=summary, actor=actor, family_group=family,
                     object_type="ServicePause", object_id=str(row.id), metadata=metadata)


def _label(account, fallback: str) -> str:
    if account is None:
        return fallback
    from apps.surfaces.console import actor_label

    return actor_label(account) or account.username


def start(*, account=None, reason: str, sign_out_everyone: bool = False, label: str = "") -> tuple[ServicePause, bool]:
    """Pause the service. Returns (episode, started_now). Already paused: the open episode, False.
    Signing everyone out uses the ordinary session revocation, for every app and the console."""
    reason = (reason or "").strip()[:MAX_REASON]
    who = label or _label(account, COMMAND_LABEL)
    with transaction.atomic():
        open_row = ServicePause.objects.select_for_update().filter(active=True).first()
        if open_row is not None:
            return open_row, False
        try:
            with transaction.atomic():
                row = ServicePause.objects.create(started_by=account, started_by_label=who, reason=reason,
                                                  sign_out_everyone=bool(sign_out_everyone))
        except IntegrityError:  # two requests at once: the other one won
            return ServicePause.objects.get(active=True), False
        if sign_out_everyone:
            row.sessions_ended = _sign_everyone_out()
            row.save(update_fields=["sessions_ended", "updated_at"])
        _audit("ops.service_paused", f"{who} paused the service: {reason}" if reason else f"{who} paused the service.",
               actor=account, row=row, extra={"sessions_ended": row.sessions_ended})
        _forget()
    logger.warning("SERVICE PAUSED by %s (sign out everyone: %s)", who, bool(sign_out_everyone))
    return row, True


def _sign_everyone_out() -> int:
    from apps.platform.authn.models import AuthSession

    ended = 0
    for session in AuthSession.objects.filter(is_active=True).iterator():
        session.revoke()  # also ends the FamilyAI sessions linked to it
        ended += 1
    return ended


def end(*, account=None, how: str, label: str = "") -> ServicePause | None:
    """Switch the service back on. Returns the closed episode, or None if it wasn't paused."""
    who = label or _label(account, COMMAND_LABEL)
    with transaction.atomic():
        row = ServicePause.objects.select_for_update().filter(active=True).first()
        if row is None:
            return None
        row.active = False
        row.ended_at = timezone.now()
        row.ended_by = account
        row.ended_by_label = who
        row.ended_how = how
        row.save()
        held = release_held_deliveries(row)
        _audit("ops.service_resumed", f"{who} switched the service back on.", actor=account, row=row,
               extra={"stale_deliveries_dropped": held})
        _forget()
    logger.warning("SERVICE RESUMED by %s", who)
    return row


def release_held_deliveries(row: ServicePause) -> int:
    """Emails and pushes that waited during the pause go out afterwards by the ordinary sweep, a few at a time
    (so there's no burst) and each once. Ones held longer than the stale limit are marked, not sent: a
    'dinner is ready' push from yesterday helps nobody. Returns how many were marked."""
    from apps.platform.notifications.models import NotificationDelivery

    hours = int(getattr(settings, "PAUSE_STALE_DELIVERY_HOURS", DEFAULT_STALE_DELIVERY_HOURS))
    cutoff = timezone.now() - datetime.timedelta(hours=hours)
    return NotificationDelivery.objects.filter(
        status__in=["queued", "retrying"], created_at__gte=row.started_at, created_at__lt=cutoff,
    ).update(status="skipped_paused", error="Held while the service was paused, and too old to send.")


# ---- what the rest of the system asks ------------------------------------------------------------


def refuse_outgoing() -> None:
    """Called before any email or push leaves. Raises a retryable ChannelError while paused."""
    if is_paused():
        from apps.platform.notifications.channels import ChannelError

        raise ChannelError("paused")


def refuse_assistant() -> None:
    """Called before the AI is asked, and at each step of a question under way."""
    if is_paused():
        from apps.platform.assistant.providers.base import ProviderUnavailable

        raise ProviderUnavailable("Paused.")
