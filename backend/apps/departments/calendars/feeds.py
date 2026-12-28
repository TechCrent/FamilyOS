"""Private calendar links (Google Calendar "From URL", Apple Calendar, Samsung, Outlook ...).

A link is a long random secret in a web address. Only its hash is kept, so a copy of the database can't make a link
work; the secret is shown once, when the link is made. Whoever holds the address sees what its owner may see (feed_build.py),
so a link is stopped the moment it is no longer wanted, or its owner no longer belongs.
"""

from __future__ import annotations

import hashlib
import secrets

from django.core.cache import cache
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.authz.services import has_active_membership
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.net import client_ip

from .feed_models import CalendarFeed

MAX_LINKS = 10
NAME_MAX = 60
SECRET_BYTES = 32
MISSES_PER_QUARTER_HOUR = 30  # wrong or stopped addresses, per caller address
FETCHES_PER_HOUR = 60  # per link; calendar apps ask about once an hour
TOUCH_EVERY = 60  # seconds between "last used" writes


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def feed_dict(feed: CalendarFeed) -> dict:
    return {"id": str(feed.id), "name": feed.name, "details": feed.details, "include_tasks": feed.include_tasks,
            "include_reminders": feed.include_reminders, "include_birthdays": feed.include_birthdays,
            "last_used_at": feed.last_used_at, "created_at": feed.created_at}


def _name(value) -> str:
    name = " ".join(str(value or "").split())[:NAME_MAX]
    if not name:
        raise ValidationPlatformError("Give the link a name, like My Google Calendar.")
    return name


def _flag(data: dict, key: str, default: bool) -> bool:
    value = data.get(key, default)
    if not isinstance(value, bool):
        raise ValidationPlatformError("Choose yes or no.")
    return value


def my_feeds(*, account, family_group):
    return CalendarFeed.objects.filter(account=account, family_group=family_group, stopped_at__isnull=True)


def get_mine(*, account, family_group, feed_id) -> CalendarFeed:
    feed = my_feeds(account=account, family_group=family_group).filter(id=feed_id).first() if _is_uuid(feed_id) else None
    if feed is None:
        raise PermissionDeniedError("Link not found.")
    return feed


def _is_uuid(value) -> bool:
    import uuid

    try:
        uuid.UUID(str(value))
        return True
    except ValueError:
        return False


def _audit(actor, family_group, action, summary, feed):
    record_audit(department="D08", action=action, summary=summary, actor=actor, family_group=family_group,
                 object_type="CalendarFeed", object_id=str(feed.id), metadata={"details": feed.details})


def create_feed(*, account, family_group, data: dict) -> tuple[CalendarFeed, str]:
    if account.realm != "family" or not has_active_membership(person=account.person, family_group=family_group):
        raise PermissionDeniedError("Only family members can do this.")
    if my_feeds(account=account, family_group=family_group).count() >= MAX_LINKS:
        raise ValidationPlatformError(f"You can have up to {MAX_LINKS} links. Stop one you no longer use first.")
    details = data.get("details", CalendarFeed.Details.FULL)
    if details not in CalendarFeed.Details.values:
        raise ValidationPlatformError("Choose full details or busy only.")
    secret = secrets.token_urlsafe(SECRET_BYTES)
    feed = CalendarFeed.objects.create(
        account=account, family_group=family_group, name=_name(data.get("name")), secret_hash=_hash(secret), details=details,
        include_tasks=_flag(data, "include_tasks", False), include_reminders=_flag(data, "include_reminders", False),
        include_birthdays=_flag(data, "include_birthdays", True))
    _audit(account, family_group, "calendar.link_made", "Made a calendar link for another app", feed)
    return feed, secret


def rename_feed(*, account, feed: CalendarFeed, name) -> CalendarFeed:
    feed.name = _name(name)
    feed.save(update_fields=["name", "updated_at"])
    return feed


def stop_feed(*, account, feed: CalendarFeed) -> None:
    feed.stopped_at = timezone.now()
    feed.save(update_fields=["stopped_at", "updated_at"])
    _audit(account, feed.family_group, "calendar.link_stopped", "Stopped a calendar link", feed)


def renew_feed(*, account, feed: CalendarFeed) -> str:
    """A new address for the same link; the old one stops working at once."""
    secret = secrets.token_urlsafe(SECRET_BYTES)
    feed.secret_hash = _hash(secret)
    feed.last_used_at = None
    feed.save(update_fields=["secret_hash", "last_used_at", "updated_at"])
    _audit(account, feed.family_group, "calendar.link_renewed", "Made a new address for a calendar link", feed)
    return secret


# --- the public address ---------------------------------------------------------------------------------------------------


def _miss_key(request) -> str:
    return f"calfeed-miss-{client_ip(request) or 'unknown'}"


def too_many_misses(request) -> bool:
    return (cache.get(_miss_key(request)) or 0) >= MISSES_PER_QUARTER_HOUR


def note_miss(request) -> None:
    key = _miss_key(request)
    cache.add(key, 0, timeout=900)
    try:
        cache.incr(key)
    except ValueError:
        cache.set(key, 1, timeout=900)


def over_limit(feed: CalendarFeed) -> bool:
    key = f"calfeed-use-{feed.id}"
    cache.add(key, 0, timeout=3600)
    try:
        return cache.incr(key) > FETCHES_PER_HOUR
    except ValueError:
        cache.set(key, 1, timeout=3600)
        return False


def open_feed(secret: str) -> CalendarFeed | None:
    """The link for this secret, or None for anything wrong: never made, stopped, or its owner no longer belongs. The
    caller answers all of those the same way."""
    feed = CalendarFeed.objects.filter(secret_hash=_hash(secret), stopped_at__isnull=True).select_related("account__person", "family_group").first()
    if feed is None:
        return None
    account, family = feed.account, feed.family_group
    if not account.is_active or family.is_archived or account.realm != "family":
        return None
    if not has_active_membership(person=account.person, family_group=family):
        return None
    return feed


def touch(feed: CalendarFeed) -> None:
    now = timezone.now()
    if feed.last_used_at is None or (now - feed.last_used_at).total_seconds() >= TOUCH_EVERY:
        CalendarFeed.objects.filter(pk=feed.pk).update(last_used_at=now)
