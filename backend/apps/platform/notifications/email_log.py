"""What happened to the emails this server sent, for the Operations page: how many went out, and how the last one ended.
Every email counts, sign-in and reset codes included. Never who it was for or what it said. Kept in the shared cache,
because a failed email often undoes the database work around it."""

from __future__ import annotations

import datetime
import logging

from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger(__name__)

HOURS = 24
KEEP_SECONDS = 26 * 60 * 60
_LAST = "emails:last"
_PREFIX = "emails"


def _hour(kind: str, at: datetime.datetime) -> str:
    return f"{_PREFIX}:{kind}:{at.astimezone(datetime.timezone.utc):%Y%m%d%H}"


def _day(at: datetime.datetime) -> str:
    return f"{_PREFIX}:sent-on:{timezone.localdate(at):%Y%m%d}"


def _count(key: str) -> None:
    cache.add(key, 0, KEEP_SECONDS)
    cache.incr(key)


def record(*, sent: bool, address_refused: bool = False) -> None:
    """Never breaks the email itself."""
    now = timezone.now()
    try:
        _count(_hour("sent" if sent else "failed", now))
        if sent:
            _count(_day(now))
        cache.set(_LAST, {"sent": sent, "at": now.isoformat(), "address_refused": address_refused}, KEEP_SECONDS)
    except Exception:  # noqa: BLE001 - counting is a nicety; the email has already gone, or its own error is what matters
        logger.warning("An email's result couldn't be counted")


def last_day() -> dict:
    now = timezone.now()
    hours = [now - datetime.timedelta(hours=i) for i in range(HOURS)]
    sent, failed = (sum(cache.get_many([_hour(kind, h) for h in hours]).values()) for kind in ("sent", "failed"))
    last = cache.get(_LAST) or {}
    return {
        "sent_24h": sent,
        "failed_24h": failed,
        "last_failed": last.get("sent") is False,
        "address_refused": bool(last.get("address_refused")),
        "last_email_at": last.get("at"),
    }


def sent_today() -> int:
    return cache.get(_day(timezone.now())) or 0
