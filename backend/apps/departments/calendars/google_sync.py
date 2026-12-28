"""The copying between the family calendar and a person's Google "Family" calendar.

Each run: first read what changed in Google, then send what changed here. The family side always wins a clash. What was
last sent is kept per event (GoogleEventMap), so our own writes are never mistaken for the person's edits.

What may come back from Google: a new event, and edits to title, notes, place, start, end or all-day on an event the
person may already edit, applied only through services.update_event as them. Everything else is put back as it was.
"""

from __future__ import annotations

import datetime
import logging
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.core.cache import cache
from django.utils import timezone

from apps.platform.authz.services import has_active_membership
from apps.platform.common import crypto
from apps.platform.common.exceptions import (
    PermissionDeniedError,
    ValidationPlatformError,
)

from . import feed_build, services
from . import google_api as api
from . import google_connect as connect
from . import google_payload as pl
from .google_models import REFRESH_PURPOSE, GoogleCalendarLink, GoogleEventMap
from .models import Calendar, Event

log = logging.getLogger(__name__)

WINDOW_BACK = datetime.timedelta(days=30)
WINDOW_AHEAD = datetime.timedelta(days=365)
INTERVAL = datetime.timedelta(minutes=3)
BACKOFF_FIRST = datetime.timedelta(minutes=5)
BACKOFF_MAX = datetime.timedelta(hours=6)
MAX_WRITES = 60  # sends to Google in one run; the rest wait for the next one
MAX_PAGES = 20
LOCK_SECONDS = 300
MANUAL_GAP_SECONDS = 60
S = services.S


class _Run:
    """What one sync of one link knows."""

    def __init__(self, link: GoogleCalendarLink):
        self.link = link
        self.token = crypto.decrypt(link.refresh_token_encrypted, REFRESH_PURPOSE)
        self.cal = f"/calendars/{link.google_calendar_id}"
        self.maps = {m.google_event_id: m for m in GoogleEventMap.objects.filter(link=link).select_related("event")}
        self.restore: set = set()  # map ids whose Google copy must be put back whatever the hash says
        self.writes = 0
        self.more = False

    def call(self, method, path, **kw):
        return api.call(self.link, self.token, method, self.cal + path, **kw)


# --- who may still be synced ----------------------------------------------------------------------------------------------


def _still_allowed(link) -> bool:
    account, family = link.account, link.family_group
    if not account.is_active or family.is_archived or account.realm != "family":
        return False
    return has_active_membership(person=account.person, family_group=family)


# --- the entry points -------------------------------------------------------------------------------------------------------


def sync_link(link_id) -> str:
    """One run for one link. Returns what happened, for the caller and the tests."""
    if not api.configured():
        return "unavailable"
    lock = f"gcal-lock-{link_id}"
    if not cache.add(lock, 1, timeout=LOCK_SECONDS):
        return "busy"
    try:
        link = GoogleCalendarLink.objects.select_related("account__person", "family_group").filter(pk=link_id).first()
        if link is None or link.status != GoogleCalendarLink.Status.ACTIVE:
            return "idle"
        if not _still_allowed(link):
            connect.stop_for_good(link)
            return "stopped"
        return _guarded(link)
    finally:
        cache.delete(lock)


def _guarded(link) -> str:
    try:
        run = _Run(link)
    except Exception:  # noqa: BLE001 - a token we cannot read is as good as none
        log.warning("Google Calendar token unreadable for a link")
        return _fail(link, "reconnect", needs_reconnect=True)
    try:
        _pull(run)
        _push(run)
    except api.InvalidGrant:
        return _fail(link, "reconnect", needs_reconnect=True)
    except api.NotFound:
        return _fail(link, "calendar_gone", needs_reconnect=True)
    except api.Transient as exc:
        return _backoff(link, f"google_{exc.status or 'down'}")
    except api.GoogleError as exc:
        log.warning("Google Calendar sync error %s %s", exc.status, exc.reason)
        return _backoff(link, "google_error")
    now = timezone.now()
    link.last_synced_at, link.failures, link.last_error = now, 0, ""
    link.next_sync_at = now if run.more else now + INTERVAL
    link.save(update_fields=["last_synced_at", "failures", "last_error", "next_sync_at", "sync_token", "updated_at"])
    return "ok"


def _fail(link, error, *, needs_reconnect=False) -> str:
    link.last_error = error
    if needs_reconnect:
        link.status = GoogleCalendarLink.Status.NEEDS_RECONNECT
        link.refresh_token_encrypted = ""
        link.next_sync_at = None
        api.forget_access_token(link.id)
    link.save(update_fields=["last_error", "status", "refresh_token_encrypted", "next_sync_at", "updated_at"])
    return error


def _backoff(link, error) -> str:
    link.failures = min(link.failures + 1, 12)
    link.last_error = error
    wait = min(BACKOFF_FIRST * (2 ** (link.failures - 1)), BACKOFF_MAX)
    link.next_sync_at = timezone.now() + wait
    link.save(update_fields=["failures", "last_error", "next_sync_at", "updated_at"])
    return "backoff"


def request_now(link) -> bool:
    """Sync now: at most once a minute per person. False when it was asked too soon."""
    if not cache.add(f"gcal-manual-{link.id}", 1, timeout=MANUAL_GAP_SECONDS):
        return False
    GoogleCalendarLink.objects.filter(pk=link.pk).update(next_sync_at=timezone.now())
    return True


def due_links(limit: int = 20):
    now = timezone.now()
    return list(GoogleCalendarLink.objects.filter(status=GoogleCalendarLink.Status.ACTIVE, next_sync_at__lte=now)
                .order_by("next_sync_at").values_list("id", flat=True)[:limit])


# --- Google to us ---------------------------------------------------------------------------------------------------------


def _pull(run: _Run) -> None:
    for attempt in (1, 2):
        try:
            _list_all(run, run.link.sync_token)
            return
        except api.Gone:  # Google dropped our place in the list: read everything again
            if attempt == 2:
                raise
            run.link.sync_token = ""


def _list_all(run: _Run, token: str) -> None:
    full, seen, page = not token, set(), ""
    params = {"showDeleted": "true", "maxResults": 250, **({"syncToken": token} if token else {})}
    for _ in range(MAX_PAGES):
        data = run.call("GET", "/events", params={**params, **({"pageToken": page} if page else {})})
        for item in data.get("items", []):
            seen.add(item.get("id"))
            _take(run, item)
        page = data.get("nextPageToken", "")
        if not page:
            run.link.sync_token = data.get("nextSyncToken", "")
            if full:
                _forget_missing(run, seen)
            return
    # too long for one run: no token is kept, so the next run starts the reading again


def _forget_missing(run: _Run, seen: set) -> None:
    """After a whole listing: copies Google no longer has were removed there. Ours are not put back until they change."""
    for gid, m in list(run.maps.items()):
        if gid in seen:
            continue
        if m.source == GoogleEventMap.Source.GOOGLE:
            m.delete()
            del run.maps[gid]
        elif not m.google_deleted:
            m.google_deleted = True
            m.save(update_fields=["google_deleted", "updated_at"])


def _take(run: _Run, item: dict) -> None:
    if item.get("recurringEventId") or item.get("eventType", "default") != "default":
        return
    m = run.maps.get(item.get("id"))
    cancelled = item.get("status") == "cancelled"
    if m is None:
        if not cancelled and not (item.get("extendedProperties", {}).get("private", {}) or {}).get(pl.PROPERTY):
            _import(run, item)
        return
    if cancelled:
        if not m.google_deleted:
            m.google_deleted = True
            m.save(update_fields=["google_deleted", "updated_at"])
        return
    m.google_deleted = False
    etag = item.get("etag", "")
    if etag == m.google_etag:
        m.save(update_fields=["google_deleted", "updated_at"])
        return
    if pl.fields_digest(item) == m.sent_fields_hash:  # only things we never bring back changed (guests, alarms ...)
        m.google_etag = etag
        m.save(update_fields=["google_etag", "google_deleted", "updated_at"])
        return
    m.google_etag = etag  # we have seen this version: putting ours back is allowed against it
    m.save(update_fields=["google_etag", "google_deleted", "updated_at"])
    if not _apply_edit(run, m, item):
        run.restore.add(m.id)


def _dates(fields: dict) -> tuple:
    return datetime.date.fromisoformat(fields["start"]), datetime.date.fromisoformat(fields["end"]) - datetime.timedelta(days=1)


def _moments(fields: dict, event) -> tuple:
    """Start and end as the event stores them, so equal times compare equal."""
    if fields["all_day"]:
        first, last = _dates(fields)
        zone = pl._zone(event)
        return (datetime.datetime.combine(first, datetime.time.min, tzinfo=zone),
                datetime.datetime.combine(last + datetime.timedelta(days=1), datetime.time.min, tzinfo=zone))
    return datetime.datetime.fromisoformat(fields["start"]), datetime.datetime.fromisoformat(fields["end"])


def _changes(event, fields: dict) -> dict:
    """Only what really differs, as update_event's changes. Raises ValidationPlatformError for an unusable edit."""
    if not fields["title"]:
        raise ValidationPlatformError("An event needs a title.")
    # Against what Google was given, not the event itself: long notes go there shortened and must not come back cut.
    sent = pl.fields_of(pl.main_payload(event, full=True))
    changes = {name: fields[name] for name in ("title", "description", "location") if fields[name] != sent[name]}
    if "description" in changes and len(event.description) > pl.TEXT_MAX:
        raise ValidationPlatformError("These notes are too long to change from Google.")
    if (*_moments(fields, event), fields["all_day"]) != (event.starts_at, event.ends_at, event.all_day):
        first, last = _dates(fields) if fields["all_day"] else (None, None)
        start, end = _moments(fields, event)
        changes.update(starts_at=first or start, ends_at=last or end, all_day=fields["all_day"])
    return changes


def _apply_edit(run: _Run, m: GoogleEventMap, item: dict) -> bool:
    """True when the person's edit became the family event's. False means the Google copy is to be put back."""
    event = Event.objects.filter(pk=m.event_id).first()
    if event is None or m.key != "main" or not m.full or event.repeats or "recurrence" in item:
        return False
    if pl.digest(pl.main_payload(event, full=True)) != m.sent_hash:
        return False  # both sides changed since the last copy: the family wins
    try:
        changes = _changes(event, pl.fields_of(item))
        if changes:
            services.update_event(account=run.link.account, event=event, changes=changes, reason="Changed in Google Calendar")
    except (PermissionDeniedError, ValidationPlatformError, ValueError):
        return False
    _remember(m, Event.objects.get(pk=event.pk), item.get("etag", ""))
    return True


def _remember(m: GoogleEventMap, event, etag: str) -> None:
    """The Google copy now matches this event exactly: note it, so the next run sees nothing to do."""
    payload = pl.main_payload(event, full=True)
    m.sent_hash, m.sent_fields_hash = pl.digest(payload), pl.fields_digest(payload)
    m.google_etag, m.full, m.google_deleted = etag, True, False
    m.save()


def _target_calendar(link) -> Calendar | None:
    """Where a new Google event goes: the chosen calendar if they may still add to it, else their own personal one."""
    account, family = link.account, link.family_group
    chosen = link.default_calendar
    if chosen is not None and any(c.id == chosen.id for c in connect.addable_calendars(account, family)):
        return chosen
    return (Calendar.objects.filter(family_group=family, owner_type=Calendar.OwnerType.PERSONAL, owner_person=account.person,
                                    is_archived=False).order_by("created_at").first())


def _zone_name(item: dict, calendar) -> str:
    name = (item.get("start") or {}).get("timeZone") or ""
    try:
        ZoneInfo(name)
        return name
    except (KeyError, ValueError, ZoneInfoNotFoundError):
        return calendar.timezone


def _import(run: _Run, item: dict) -> None:
    """A new event the person added in their Google calendar. Repeating ones are not brought in."""
    link, fields = run.link, pl.fields_of(item)
    calendar = _target_calendar(link)
    if calendar is None or not fields["start"] or not fields["end"] or item.get("recurrence"):
        return
    name = _zone_name(item, calendar)
    try:
        if fields["all_day"]:
            start, end = _dates(fields)
        else:
            start, end = datetime.datetime.fromisoformat(fields["start"]), datetime.datetime.fromisoformat(fields["end"])
        event = services.create_event(
            account=link.account, calendar=calendar, title=(fields["title"] or "(No title)")[: pl.TITLE_MAX], starts_at=start,
            ends_at=end, all_day=fields["all_day"], timezone_name=name, description=fields["description"][: pl.TEXT_MAX],
            location=fields["location"][: pl.PLACE_MAX])
    except (PermissionDeniedError, ValidationPlatformError, ValueError):
        return
    m = GoogleEventMap(link=link, event=event, key="main", google_event_id=item["id"], source=GoogleEventMap.Source.GOOGLE)
    _remember(m, event, item.get("etag", ""))
    run.maps[m.google_event_id] = m


# --- us to Google ---------------------------------------------------------------------------------------------------------


def _desired(items: list) -> dict:
    """{(event id, key): (event, payload, full)} for everything that should be in the person's Google calendar."""
    now = timezone.now()
    out: dict = {}
    for event, full, _reminded in items:
        if event.status in (S.CANCELLED, S.ARCHIVED, S.DRAFT) or event.starts_at > now + WINDOW_AHEAD:
            continue
        out[(event.id, "main")] = (event, pl.main_payload(event, full=full), full)
        if event.repeats:
            for key, payload in pl.occurrence_payloads(event, full=full).items():
                out[(event.id, key)] = (event, payload, full)
    return out


def _push(run: _Run) -> None:
    link = run.link
    now = timezone.now()
    items = feed_build._my_events(link.account, link.family_group, now, look_back=WINDOW_BACK)
    desired = _desired(items)
    by_key = {(m.event_id, m.key): m for m in run.maps.values()}
    for key, (event, payload, full) in desired.items():
        if run.writes >= MAX_WRITES:
            run.more = True
            break
        m = by_key.get(key)
        digest = pl.digest(payload)
        if m is not None and digest == m.sent_hash and m.full == full and m.id not in run.restore:
            continue
        if m is not None and m.google_deleted and digest == m.sent_hash and m.id not in run.restore:
            continue  # deleted in Google and unchanged here: not put back
        _write(run, m, event, key[1], payload, full)
    _remove_gone(run, by_key, desired, {e.id: e for e, _f, _r in items})


def _write(run: _Run, m, event, key: str, payload: dict, full: bool) -> None:
    run.writes += 1
    gid = m.google_event_id if m else pl.google_id(event, key)
    body = {**payload, "id": gid}
    if m is not None and not m.google_deleted:
        try:
            done = run.call("PUT", f"/events/{gid}", body=body, etag=m.google_etag)
        except api.PreconditionFailed:
            return  # changed in Google since we looked: the next run reads that first
        except (api.NotFound, api.Gone):
            done = run.call("POST", "/events", body=body)
    else:
        try:
            done = run.call("POST", "/events", body=body)
        except api.Conflict:  # the id is still known to Google as a deleted event
            done = run.call("PUT", f"/events/{gid}", body=body)
    if m is None:
        m = GoogleEventMap(link=run.link, event=event, key=key, google_event_id=gid)
        run.maps[gid] = m
    m.sent_hash, m.sent_fields_hash = pl.digest(payload), pl.fields_digest(payload)
    m.google_etag, m.full, m.google_deleted = done.get("etag", ""), full, False
    m.save()


def _remove_gone(run: _Run, by_key: dict, desired: dict, shown: dict) -> None:
    for key, m in by_key.items():
        if key in desired or run.writes >= MAX_WRITES or not _should_remove(run.link.account, m, shown, desired):
            continue
        run.writes += 1
        try:
            run.call("DELETE", f"/events/{m.google_event_id}")
        except (api.NotFound, api.Gone):
            pass
        run.maps.pop(m.google_event_id, None)
        m.delete()


def _should_remove(account, m: GoogleEventMap, shown: dict, desired: dict) -> bool:
    """Gone for the person: cancelled, archived, no longer visible to them, or one repeat that no longer exists. An
    event that merely fell outside the date window stays in Google."""
    event = shown.get(m.event_id)
    if event is not None:
        if event.status in (S.CANCELLED, S.ARCHIVED, S.DRAFT):
            return True
        return m.key != "main" and (m.event_id, "main") in desired
    event = Event.objects.filter(pk=m.event_id).select_related("calendar").first()
    if event is None or event.status in (S.CANCELLED, S.ARCHIVED, S.DRAFT) or event.calendar.is_archived:
        return True
    return services.event_access(account=account, event=event)[0] is None
