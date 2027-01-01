"""D08 calendar and event access and operations (Phase 1).

Calendar access levels, lowest to highest: busy < view < edit < manage.
An account's level on a calendar is the highest of:
  - manage, if it is a personal calendar the account's person owns;
  - what the owner has delegated to it (D08 "Calendar" view/edit/manage) for
    a personal calendar, the shared DelegatedAuthority primitive (§13.3);
  - manage, for a collective calendar, with d08.calendars.manage_collective
    (and, for business/property/legal-entity calendars, sight of that record);
  - an unexpired explicit grant;
  - view, if whoever manages the calendar opened it to every family member.
Family membership alone grants nothing (§13.1).

Event access is separate (§13.2):
  - the event's owner, its organisers and calendar editors may change it;
  - contributors may change its description and location;
  - calendar viewers see it, unless its details are private, in which case
    they (and busy-level viewers) see only that the time is taken;
  - drafts are seen only by those who may change them.
"""

from __future__ import annotations

import copy
import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.authz.authority import has_delegated_authority
from apps.platform.authz.models import DelegatedAuthority
from apps.platform.authz.record_visibility import can_view_record
from apps.platform.authz.services import has_active_membership, has_permission
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import Calendar, CalendarAccess, Event, EventChange, EventOrganiser

PERM_MANAGE_COLLECTIVE = "d08.calendars.manage_collective"
PERM_PUBLISH = "d08.events.publish"

LEVELS = ["busy", "view", "edit", "manage"]
ENTITY_OWNER_TYPES = {
    Calendar.OwnerType.BUSINESS: "Business",
    Calendar.OwnerType.PROPERTY: "Property",
    Calendar.OwnerType.LEGAL_ENTITY: "LegalEntity",
}
MAX_EVENT_DAYS = 400

S = Event.Status
# Allowed manual status changes (§4.2). "rescheduled" is set automatically
# when a confirmed event's time changes; "archived" via archive/restore.
TRANSITIONS = {
    S.DRAFT: {S.PROPOSED, S.PENDING, S.CONFIRMED, S.CANCELLED},
    S.PROPOSED: {S.PENDING, S.CONFIRMED, S.CANCELLED},
    S.PENDING: {S.CONFIRMED, S.CANCELLED},
    S.CONFIRMED: {S.CANCELLED, S.COMPLETED},
    S.RESCHEDULED: {S.CONFIRMED, S.CANCELLED, S.COMPLETED},
    S.CANCELLED: set(),
    S.COMPLETED: set(),
    S.ARCHIVED: set(),
}
CLOSED = {S.CANCELLED, S.COMPLETED, S.ARCHIVED}
WAITING = {S.PROPOSED, S.PENDING}  # someone who may change the calendar still has to say yes
FREED = {S.CANCELLED, S.ARCHIVED}
PRIVATE_EVENT = "Private event"


def _higher(a, b):
    if a is None:
        return b
    if b is None:
        return a
    return a if LEVELS.index(a) >= LEVELS.index(b) else b


def _at_least(level, wanted) -> bool:
    return level is not None and LEVELS.index(level) >= LEVELS.index(wanted)


# ---- calendar access ---------------------------------------------------------------


def _delegated_level(account, person, family_group):
    best = None
    for action in ("view", "edit", "manage"):
        if has_delegated_authority(
            representative_account=account,
            represented_person=person,
            family_group=family_group,
            department="D08",
            resource_type="Calendar",
            action=action,
        ):
            best = _higher(best, action)
    return best


def _delegators(account, family_group) -> set:
    """Ids of people with an approved D08 Calendar delegation to this account
    (checked properly per calendar by _delegated_level)."""
    return set(
        DelegatedAuthority.objects.filter(
            family_group=family_group,
            representative=account.person,
            status=DelegatedAuthority.Status.APPROVED,
            scopes__department="D08",
            scopes__resource_type="Calendar",
        ).values_list("represented_id", flat=True)
    )


class _Context:
    """Per-request facts reused across many calendars."""

    def __init__(self, account, family_group):
        self.account = account
        self.family_group = family_group
        self.member = has_active_membership(person=account.person, family_group=family_group)
        self.delegators = _delegators(account, family_group) if self.member else set()
        self.manage_collective = self.member and has_permission(
            account=account, family_group=family_group, permission_code=PERM_MANAGE_COLLECTIVE
        )
        self.publish = self.member and has_permission(
            account=account, family_group=family_group, permission_code=PERM_PUBLISH
        )
        now = timezone.now()
        self.grants = (
            {
                g.calendar_id: g.level
                for g in CalendarAccess.objects.filter(
                    account=account, calendar__family_group=family_group
                ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
            }
            if self.member
            else {}
        )


def _level(ctx: _Context, calendar: Calendar):
    if not ctx.member or calendar.family_group_id != ctx.family_group.id:
        return None
    level = None
    if calendar.owner_type == Calendar.OwnerType.PERSONAL:
        if calendar.owner_person_id == ctx.account.person_id:
            return "manage"
        if calendar.owner_person_id in ctx.delegators:
            level = _delegated_level(ctx.account, calendar.owner_person, ctx.family_group)
    elif ctx.manage_collective and (
        calendar.owner_type not in ENTITY_OWNER_TYPES
        or can_view_record(
            account=ctx.account,
            family_group=ctx.family_group,
            object_type=ENTITY_OWNER_TYPES[calendar.owner_type],
            object_id=calendar.owner_object_id,
        )
    ):
        return "manage"
    level = _higher(level, ctx.grants.get(calendar.id))
    if calendar.visibility == Calendar.Visibility.FAMILY:
        level = _higher(level, "view")
    return level


def calendar_level(*, account, calendar):
    return _level(_Context(account, calendar.family_group), calendar)


def visible_calendars(*, account, family_group, include_archived=False):
    """[(calendar, level)] for every calendar this account has any access to."""
    ctx = _Context(account, family_group)
    if not ctx.member:
        return []
    qs = Calendar.objects.filter(family_group=family_group).select_related("owner_person")
    if not include_archived:
        qs = qs.filter(is_archived=False)
    out = []
    for cal in qs:
        level = _level(ctx, cal)
        if level:
            out.append((cal, level))
    return out


def get_calendar(*, account, calendar_id, family_group, minimum="busy"):
    try:
        cal = Calendar.objects.get(id=calendar_id, family_group=family_group)
    except (Calendar.DoesNotExist, ValueError) as exc:
        raise PermissionDeniedError("Calendar not found.") from exc
    level = calendar_level(account=account, calendar=cal)
    if level is None:
        raise PermissionDeniedError("Calendar not found.")
    if not _at_least(level, minimum):
        raise PermissionDeniedError("You are not allowed to do that on this calendar.")
    return cal, level


# ---- event access ------------------------------------------------------------------


def _event_access(ctx: _Context, event: Event, cal_level=None, organiser_role=None):
    """Returns (visibility, edit) where visibility is None, "busy" or "full"
    and edit is None, "contribute", "answer" or "manage".

    A private event is open only to its own people: who made it, its organisers and helpers, who is invited, and the
    owner of the personal calendar it is in. Whoever runs the calendar, the console included, sees "busy", but reads
    one that waits for their yes until they answer it ("answer": confirm or cancel, and nothing else)."""
    if not ctx.member or event.family_group_id != ctx.family_group.id:
        return None, None
    if cal_level is None:
        cal_level = _level(ctx, event.calendar)
    if organiser_role is None:
        organiser_role = next(
            (o.role for o in event.organisers.all() if o.account_id == ctx.account.id), None
        )
    if (
        event.owner_id == ctx.account.id
        or organiser_role == EventOrganiser.Role.ORGANISER
        or (_at_least(cal_level, "edit") and (not event.details_private or _own_calendar(ctx, event.calendar)))
    ):
        return "full", "manage"
    if organiser_role == EventOrganiser.Role.CONTRIBUTOR:
        return "full", "contribute"
    # Phase 2: being invited lets you see the event - never change it (rule 1).
    invited = getattr(event, "_invited", None)
    if invited is None:
        invited = event.invitations.filter(account=ctx.account).exists()
    if invited and event.status != S.DRAFT:
        return "full", None
    if event.status == S.DRAFT or cal_level is None:
        return None, None
    if event.details_private:
        if event.status in WAITING and _at_least(cal_level, "edit"):
            return "full", "answer"
        if event.status in FREED:
            return None, None  # a private event that is off takes nobody's time
    if cal_level == "busy" or event.details_private:
        return "busy", None
    return "full", None


def _own_calendar(ctx: _Context, calendar: Calendar) -> bool:
    return calendar.owner_type == Calendar.OwnerType.PERSONAL and calendar.owner_person_id == ctx.account.person_id


def _still_here(person, family_group) -> bool:
    """In the family, or only away from it for now (suspended, or waiting to be let in)."""
    from apps.departments.families.models import FamilyMembership

    M = FamilyMembership.MembershipStatus
    return has_active_membership(person=person, family_group=family_group) or FamilyMembership.objects.filter(
        family_group=family_group, person=person, status__in=[M.PENDING, M.SUSPENDED]).exists()


def can_free(ctx: _Context, event: Event, cal_level=None) -> bool:
    """A private event whose own people have all left the family: whoever runs the calendar may free the time, unseen."""
    if not event.details_private or event.status in CLOSED | {S.DRAFT}:
        return False
    if not _at_least(cal_level or _level(ctx, event.calendar), "edit"):
        return False
    own = [event.owner.person, *(o.account.person for o in event.organisers.select_related("account__person"))]
    if event.calendar.owner_type == Calendar.OwnerType.PERSONAL and event.calendar.owner_person_id:
        own.append(event.calendar.owner_person)
    own += [i.account.person for i in event.invitations.filter(account__isnull=False).exclude(response="declined").select_related("account__person")]
    return not any(_still_here(person, event.family_group) for person in own)


def free_time(*, account, event) -> Event:
    with transaction.atomic():
        event = Event.objects.select_for_update(of=("self",)).select_related("calendar", "owner").get(pk=event.pk)
        if not can_free(_Context(account, event.family_group), event):
            raise PermissionDeniedError("You are not allowed to change this event.")
        old, event.status = event.status, S.CANCELLED
        event.save()
        _record(event, account, "status_changed", {"status": [old, S.CANCELLED]}, "Its people have left the family")
    from .planning import _notify_invitees

    _notify_invitees(event, f"Cancelled: {event.title}", account)
    return event


def event_access(*, account, event):
    return _event_access(_Context(account, event.family_group), event)


def get_event(*, account, event_id, family_group, need_full=True):
    try:
        event = Event.objects.select_related("calendar", "owner").get(
            id=event_id, family_group=family_group
        )
    except (Event.DoesNotExist, ValueError) as exc:
        raise PermissionDeniedError("Event not found.") from exc
    visibility, edit = event_access(account=account, event=event)
    if visibility is None or (need_full and visibility != "full"):
        raise PermissionDeniedError("Event not found.")
    return event, visibility, edit


def list_events(*, account, family_group, start, end, calendar_ids=None, include_archived=False):
    """Events overlapping [start, end) on the requested calendars (or every
    calendar the account can see), each with its visibility and edit right.
    Combining calendars never widens what each one allows (§3.2)."""
    if end <= start:
        raise ValidationPlatformError("The end of the range must be after its start.")
    if (end - start).days > 400:
        raise ValidationPlatformError("Ask for at most 400 days at a time.")
    ctx = _Context(account, family_group)
    if not ctx.member:
        return []
    calendars = {c.id: lvl for c, lvl in visible_calendars(account=account, family_group=family_group)}
    organising = dict(
        EventOrganiser.objects.filter(
            account=account, event__family_group=family_group
        ).values_list("event_id", "role")
    )
    from .models import EventInvitation
    from .planning import as_occurrence, occurrences

    invited = set(EventInvitation.objects.filter(account=account, event__family_group=family_group).values_list("event_id", flat=True))
    wanted = None
    if calendar_ids:
        wanted = {str(c) for c in calendar_ids}
    in_range = Q(repeat_frequency="", starts_at__lt=end, ends_at__gt=start) | (
        ~Q(repeat_frequency="") & Q(starts_at__lt=end) & (Q(repeat_until__isnull=True) | Q(repeat_until__gte=start.date())))
    qs = (
        Event.objects.filter(family_group=family_group, calendar__is_archived=False)
        .filter(Q(calendar_id__in=list(calendars)) | Q(id__in=list(organising)) | Q(owner=account) | Q(id__in=list(invited)))
        .filter(in_range)
        .select_related("calendar", "owner")
        .prefetch_related("exceptions")
        .distinct()
    )
    if not include_archived:
        qs = qs.exclude(status=S.ARCHIVED)
    out = []
    for event in qs:
        if wanted is not None and str(event.calendar_id) not in wanted:
            continue
        event._invited = event.id in invited
        visibility, edit = _event_access(
            ctx,
            event,
            cal_level=calendars.get(event.calendar_id),
            organiser_role=organising.get(event.id, ""),
        )
        if not visibility:
            continue
        event.can_free = visibility == "busy" and can_free(ctx, event, calendars.get(event.calendar_id))
        if event.repeats:
            for occ in occurrences(event, start, end):
                out.append((as_occurrence(event, occ), visibility, edit))
        else:
            out.append((event, visibility, edit))
    out.sort(key=lambda row: row[0].starts_at)
    return out


# ---- validation helpers ----------------------------------------------------------


def _zone(name: str) -> str:
    name = (name or "UTC").strip()
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValidationPlatformError(f"Unknown time zone '{name}'.") from exc
    return name


def _as_aware(value, tz: str, label: str) -> datetime.datetime:
    if isinstance(value, datetime.datetime):
        if timezone.is_naive(value):
            value = value.replace(tzinfo=ZoneInfo(tz))
        return value
    if isinstance(value, datetime.date):
        return datetime.datetime.combine(value, datetime.time.min, tzinfo=ZoneInfo(tz))
    raise ValidationPlatformError(f"{label} is required.")


def normalise_times(*, starts_at, ends_at, all_day: bool, tz: str):
    """Aware start/end. All-day events run from local midnight on the first day
    to local midnight after the last day; the end date given is inclusive."""
    tz = _zone(tz)
    start = _as_aware(starts_at, tz, "A start time")
    if ends_at in (None, ""):
        if not all_day:
            raise ValidationPlatformError("An end time is required.")
        ends_at = starts_at
    end = _as_aware(ends_at, tz, "An end time")
    if all_day:
        zone = ZoneInfo(tz)
        first = start.astimezone(zone).date()
        last = end.astimezone(zone).date()
        start = datetime.datetime.combine(first, datetime.time.min, tzinfo=zone)
        end = datetime.datetime.combine(last + datetime.timedelta(days=1), datetime.time.min, tzinfo=zone)
    if end <= start:
        raise ValidationPlatformError("An event must end after it starts.")
    if (end - start).days > MAX_EVENT_DAYS:
        raise ValidationPlatformError(f"An event can last at most {MAX_EVENT_DAYS} days.")
    return start, end, tz


# ---- calendars ----------------------------------------------------------------------


def _audit(family_group, actor, action, summary, object_type, object_id, after=None):
    record_audit(
        department="D08",
        action=action,
        summary=summary,
        actor=actor,
        family_group=family_group,
        object_type=object_type,
        object_id=str(object_id),
        after=after,
    )


def create_calendar(
    *,
    account,
    family_group,
    name: str,
    category: str,
    owner_type: str = Calendar.OwnerType.PERSONAL,
    owner_person=None,
    owner_object_id: str = "",
    visibility: str = Calendar.Visibility.PRIVATE,
    timezone_name: str = "UTC",
    colour: str = "",
    description: str = "",
) -> Calendar:
    ctx = _Context(account, family_group)
    if not ctx.member:
        raise PermissionDeniedError("You are not a member of this family group.")
    name = (name or "").strip()
    if not name:
        raise ValidationPlatformError("A calendar needs a name.")
    try:
        category = Calendar.Category(category).value
        owner_type = Calendar.OwnerType(owner_type or Calendar.OwnerType.PERSONAL).value
        visibility = Calendar.Visibility(visibility or Calendar.Visibility.PRIVATE).value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown category, owner type or visibility.") from exc
    if category == Calendar.Category.PERSONAL and owner_type != Calendar.OwnerType.PERSONAL:
        raise ValidationPlatformError("A personal calendar must belong to a person.")

    if owner_type == Calendar.OwnerType.PERSONAL:
        owner_person = owner_person or account.person
        if not has_active_membership(person=owner_person, family_group=family_group):
            raise ValidationPlatformError("The owner must be a member of this family group.")
        if owner_person.id != account.person_id and _delegated_level(
            account, owner_person, family_group
        ) != "manage":
            raise PermissionDeniedError(
                "You can create calendars only for yourself, or for someone who has "
                "delegated calendar management to you."
            )
        owner_object_id = ""
    else:
        if not ctx.manage_collective:
            raise PermissionDeniedError("You are not allowed to create collective calendars.")
        owner_person = None
        if owner_type in ENTITY_OWNER_TYPES:
            if not owner_object_id or not can_view_record(
                account=account,
                family_group=family_group,
                object_type=ENTITY_OWNER_TYPES[owner_type],
                object_id=owner_object_id,
            ):
                raise ValidationPlatformError("The owning record was not found.")
            owner_object_id = str(owner_object_id)
        else:
            owner_object_id = ""

    cal = Calendar.objects.create(
        family_group=family_group,
        name=name[:255],
        description=description or "",
        category=category,
        colour=(colour or "")[:16],
        timezone=_zone(timezone_name),
        visibility=visibility,
        owner_type=owner_type,
        owner_person=owner_person,
        owner_object_id=owner_object_id,
        created_by=account,
    )
    _audit(family_group, account, "calendar.created", f"Calendar created: {cal.name}", "Calendar", cal.id)
    return cal


CALENDAR_FIELDS = {"name", "description", "colour", "timezone", "visibility"}


def update_calendar(*, account, calendar, changes: dict) -> Calendar:
    if calendar_level(account=account, calendar=calendar) != "manage":
        raise PermissionDeniedError("You are not allowed to change this calendar.")
    changed = {}
    for field in CALENDAR_FIELDS & set(changes):
        value = changes[field]
        if field == "name":
            value = (value or "").strip()[:255]
            if not value:
                raise ValidationPlatformError("A calendar needs a name.")
        elif field == "timezone":
            value = _zone(value)
        elif field == "visibility":
            try:
                value = Calendar.Visibility(value).value
            except ValueError as exc:
                raise ValidationPlatformError("Unknown visibility.") from exc
        else:
            value = value or ""
        old = getattr(calendar, field)
        if old != value:
            changed[field] = [old, value]
            setattr(calendar, field, value)
    if changed:
        calendar.save()
        # Opening or closing a calendar to the family is a permission change (§13.5).
        _audit(
            calendar.family_group, account, "calendar.updated",
            f"Calendar updated: {calendar.name}", "Calendar", calendar.id, {"changes": changed},
        )
    return calendar


def set_calendar_archived(*, account, calendar, archived: bool, reason: str = "") -> Calendar:
    if calendar_level(account=account, calendar=calendar) != "manage":
        raise PermissionDeniedError("You are not allowed to change this calendar.")
    calendar.is_archived = archived
    calendar.archived_at = timezone.now() if archived else None
    calendar.archive_reason = (reason or "").strip() if archived else ""
    calendar.save()
    verb = "archived" if archived else "restored"
    _audit(calendar.family_group, account, f"calendar.{verb}", f"Calendar {verb}: {calendar.name}", "Calendar", calendar.id)
    return calendar


def grant_calendar_access(*, account, calendar, recipient, level: str = "view", expires_at=None):
    if calendar_level(account=account, calendar=calendar) != "manage":
        raise PermissionDeniedError("You are not allowed to share this calendar.")
    if not has_active_membership(person=recipient.person, family_group=calendar.family_group):
        raise ValidationPlatformError("You can only share with members of this family group.")
    try:
        level = CalendarAccess.Level(level).value
    except ValueError as exc:
        raise ValidationPlatformError("level must be busy, view, edit or manage.") from exc
    if expires_at is not None and expires_at <= timezone.now():
        raise ValidationPlatformError("The expiry must be in the future.")
    grant, _ = CalendarAccess.objects.update_or_create(
        calendar=calendar,
        account=recipient,
        defaults={"level": level, "granted_by": account, "expires_at": expires_at},
    )
    _audit(
        calendar.family_group, account, "calendar.shared", f"Calendar shared: {calendar.name}",
        "Calendar", calendar.id, {"with": recipient.username, "level": level},
    )
    return grant


def revoke_calendar_access(*, account, calendar, grant_id):
    if calendar_level(account=account, calendar=calendar) != "manage":
        raise PermissionDeniedError("You are not allowed to change sharing on this calendar.")
    deleted, _ = CalendarAccess.objects.filter(calendar=calendar, id=grant_id).delete()
    if not deleted:
        raise ValidationPlatformError("Access grant not found.")
    _audit(
        calendar.family_group, account, "calendar.unshared", f"Calendar sharing removed: {calendar.name}",
        "Calendar", calendar.id, {"grant_id": str(grant_id)},
    )


# ---- events -------------------------------------------------------------------------


# What the log may say about a private event: when it is and where it stands, never what it is or who comes.
OPEN_IN_LOG = {"status", "starts_at", "ends_at", "timezone", "details_private"}


def _record(event, actor, action, changes=None, reason=""):
    EventChange.objects.create(
        event=event, actor=actor, action=action, changes=changes or {}, reason=reason or ""
    )
    # The event's own history keeps what changed; the family's log never holds what a private event says.
    private = event.details_private or "details_private" in (changes or {})
    if private:
        changes = {k: (v if k in OPEN_IN_LOG else ["", ""]) for k, v in (changes or {}).items()}
        reason = ""
    _audit(
        event.family_group, actor, f"event.{action}", f"Event {action.replace('_', ' ')}: {PRIVATE_EVENT if private else event.title}",
        "Event", event.id, {"changes": changes or {}, "reason": reason or ""},
    )
    _index(event)


def _index(event):
    """Search shows an event only to people with full access to it (the
    'Event' visibility rule), so its title is safe to index."""
    from apps.platform.search.models import SearchIndexEntry
    from apps.platform.search.services import upsert_index_entry

    if event.status == S.ARCHIVED:
        SearchIndexEntry.objects.filter(
            family_group=event.family_group, object_type="Event", object_id=str(event.id)
        ).delete()
        return
    upsert_index_entry(
        family_group=event.family_group,
        department="D08",
        object_type="Event",
        object_id=str(event.id),
        title=event.title,
        body=f"{timezone.localtime(event.starts_at, ZoneInfo(event.timezone)):%d %b %Y %H:%M} · {event.location}"[:1000],
        indexed_text=f"{event.title}\n{event.description}\n{event.location}",
    )


# Batch 15, G5: a reschedule corrects the last announcement of the time; a cancellation withdraws it.
_ANNOUNCED = ("event.added", "event.proposed", "event.confirmed", "event.rescheduled")
_CORRECTS = {"rescheduled": "corrected", "cancelled": "withdrawn"}


def _activity(event, actor, verb):
    from apps.platform.activity.services import latest_event_for, publish_activity_event

    correction = _CORRECTS.get(verb, "")
    original = (
        latest_event_for(family_group=event.family_group, source_object_type="Event",
                         source_object_id=event.id, event_types=_ANNOUNCED)
        if correction else None
    )
    publish_activity_event(
        family_group=event.family_group,
        department="D08",
        event_type=f"event.{verb}",
        title=f"Event {verb}: {PRIVATE_EVENT if event.details_private else event.title}",
        actor=actor,
        source_object_type="Event",
        source_object_id=str(event.id),
        corrects=original,
        correction=correction if original else "",
    )


def _check_publish(ctx, event_is_official, status):
    if event_is_official and status == S.CONFIRMED and not ctx.publish:
        raise PermissionDeniedError(
            "Confirming an official family event needs the publish permission (d08.events.publish)."
        )


def create_event(
    *,
    account,
    calendar,
    title: str,
    starts_at,
    ends_at=None,
    all_day: bool = False,
    timezone_name: str | None = None,
    description: str = "",
    location: str = "",
    event_type: str = Event.EventType.OTHER,
    status: str | None = None,
    is_tentative: bool = False,
    details_private: bool = False,
    is_official: bool = False,
) -> Event:
    ctx = _Context(account, calendar.family_group)
    level = _level(ctx, calendar)
    if calendar.is_archived:
        raise ValidationPlatformError("This calendar is archived.")
    title = (title or "").strip()
    if not title:
        raise ValidationPlatformError("An event needs a title.")
    try:
        event_type = Event.EventType(event_type or Event.EventType.OTHER).value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown event type.") from exc

    if _at_least(level, "edit"):
        status = status or S.CONFIRMED
        if status not in {S.DRAFT, S.PROPOSED, S.PENDING, S.CONFIRMED}:
            raise ValidationPlatformError("A new event starts as draft, proposed, pending or confirmed.")
        _check_publish(ctx, is_official, status)
    elif level == "view" and calendar.category != Calendar.Category.PERSONAL:
        # Any member who can see a shared calendar may propose an event on it;
        # a proposal is not an approved event (§4.3, §22 rule 4).
        if status not in (None, S.PROPOSED):
            raise PermissionDeniedError("You can only propose events on this calendar.")
        status = S.PROPOSED
    else:
        raise PermissionDeniedError("You are not allowed to add events to this calendar.")

    start, end, tz = normalise_times(
        starts_at=starts_at, ends_at=ends_at, all_day=all_day, tz=timezone_name or calendar.timezone
    )
    with transaction.atomic():
        event = Event.objects.create(
            family_group=calendar.family_group,
            calendar=calendar,
            title=title[:255],
            description=description or "",
            location=(location or "")[:500],
            event_type=event_type,
            status=status,
            starts_at=start,
            ends_at=end,
            all_day=bool(all_day),
            timezone=tz,
            is_tentative=bool(is_tentative),
            details_private=bool(details_private),
            is_official=bool(is_official),
            owner=account,
        )
        _record(event, account, "created", {"status": [None, status]})
    if status != S.DRAFT:
        _activity(event, account, "proposed" if status == S.PROPOSED else "added")
    if status == S.CONFIRMED:
        _tell_everyone(event, account)
    return event


def _tell_everyone(event, account) -> None:
    """A coming event on a calendar the whole family sees is news for all of them."""
    if event.calendar.visibility != Calendar.Visibility.FAMILY or event.details_private or event.starts_at < timezone.now():
        return
    from zoneinfo import ZoneInfo

    from apps.departments.families.news import by, tell_family

    try:
        day = event.starts_at.astimezone(ZoneInfo(event.timezone or "UTC"))
    except (KeyError, ValueError):
        day = event.starts_at
    tell_family(event.family_group, account, f"New family event: {event.title}", f"{day.day} {day:%b %Y}. Added by {by(account)}.",
                department="D08", source_type="Event", source_id=event.id, preview="Calendar update")


MANAGER_FIELDS = {
    "title", "description", "location", "event_type", "is_tentative", "details_private", "is_official",
}
CONTRIBUTOR_FIELDS = {"description", "location"}
TIME_FIELDS = {"starts_at", "ends_at", "all_day", "timezone"}


def _stays_open(ctx, event) -> bool:
    """Would this person still see the event once it is private?"""
    shut = copy.copy(event)
    shut.details_private = True
    return _event_access(ctx, shut)[1] == "manage"


def update_event(*, account, event, changes: dict, reason: str = "") -> Event:
    ctx = _Context(account, event.family_group)
    _, edit = _event_access(ctx, event)
    if edit not in ("manage", "contribute"):
        raise PermissionDeniedError("You are not allowed to change this event.")
    if event.status in CLOSED:
        raise ValidationPlatformError(f"A {event.status} event can no longer be changed.")
    allowed = (MANAGER_FIELDS | TIME_FIELDS) if edit == "manage" else CONTRIBUTOR_FIELDS
    refused = (set(changes) & (MANAGER_FIELDS | TIME_FIELDS)) - allowed
    if refused:
        raise PermissionDeniedError(f"You may not change: {', '.join(sorted(refused))}.")

    if bool(changes.get("details_private")) and not event.details_private and not _stays_open(ctx, event):
        raise PermissionDeniedError("Only the person who made this event, or an organiser, can make it private.")

    diff = {}
    for field in MANAGER_FIELDS & set(changes):
        value = changes[field]
        if field == "title":
            value = (value or "").strip()[:255]
            if not value:
                raise ValidationPlatformError("An event needs a title.")
        elif field == "event_type":
            try:
                value = Event.EventType(value).value
            except ValueError as exc:
                raise ValidationPlatformError("Unknown event type.") from exc
        elif field in {"is_tentative", "details_private", "is_official"}:
            value = bool(value)
        else:
            value = (value or "")[: 500 if field == "location" else None]
        old = getattr(event, field)
        if old != value:
            diff[field] = [old, value]
            setattr(event, field, value)
    if "is_official" in diff and event.status in {S.CONFIRMED, S.RESCHEDULED} and not ctx.publish:
        raise PermissionDeniedError("Only people who may publish official events can change that.")

    if TIME_FIELDS & set(changes):
        current_end = event.ends_at
        if event.all_day:
            # Stored all-day ends are exclusive; normalise_times takes inclusive.
            current_end = event.ends_at - datetime.timedelta(days=1)
        start, end, tz = normalise_times(
            starts_at=changes.get("starts_at", event.starts_at),
            ends_at=changes.get("ends_at", current_end),
            all_day=changes.get("all_day", event.all_day),
            tz=changes.get("timezone", event.timezone),
        )
        if (start, end, tz, bool(changes.get("all_day", event.all_day))) != (
            event.starts_at, event.ends_at, event.timezone, event.all_day
        ):
            # Keep the previous scheduling information (§4.2).
            diff["starts_at"] = [event.starts_at.isoformat(), start.isoformat()]
            diff["ends_at"] = [event.ends_at.isoformat(), end.isoformat()]
            if tz != event.timezone:
                diff["timezone"] = [event.timezone, tz]
            event.starts_at, event.ends_at, event.timezone = start, end, tz
            event.all_day = bool(changes.get("all_day", event.all_day))
            if event.status in {S.CONFIRMED, S.RESCHEDULED}:
                # An official event moved by someone without publish rights
                # needs approving again (§13.4).
                new_status = S.PENDING if event.is_official and not ctx.publish else S.RESCHEDULED
                diff["status"] = [event.status, new_status]
                event.status = new_status

    if not diff:
        return event
    with transaction.atomic():
        event.save()
        action = "rescheduled" if "starts_at" in diff else "updated"
        _record(event, account, action, {k: [str(a), str(b)] for k, (a, b) in diff.items()}, reason)
    if "starts_at" in diff and event.status != S.DRAFT:
        _activity(event, account, "rescheduled")
    if "starts_at" in diff or "location" in diff:
        from .guest_mail import send_changed

        send_changed(event)  # guests without an account get the new calendar file
    return event


def change_status(*, account, event, status: str, reason: str = "") -> Event:
    ctx = _Context(account, event.family_group)
    cal_level = _level(ctx, event.calendar)
    _, edit = _event_access(ctx, event, cal_level=cal_level)
    if edit not in ("manage", "answer"):
        raise PermissionDeniedError("You are not allowed to change this event's status.")
    try:
        status = S(status).value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown status.") from exc
    if edit == "answer" and status not in {S.CONFIRMED, S.CANCELLED}:
        raise PermissionDeniedError("You can only approve this event or turn it down.")
    if status not in TRANSITIONS.get(event.status, set()):
        raise ValidationPlatformError(f"An event cannot go from {event.status} to {status}.")
    if status == S.CONFIRMED:
        # Proposers and organisers cannot approve their own proposals; that
        # needs the right to change the calendar itself (§4.3).
        if not _at_least(cal_level, "edit"):
            raise PermissionDeniedError("Confirming needs edit access to the calendar.")
        _check_publish(ctx, event.is_official, status)
    if status == S.CANCELLED and not (reason or "").strip() and event.status in {S.CONFIRMED, S.RESCHEDULED}:
        raise ValidationPlatformError("Give a reason for cancelling a confirmed event.")
    old = event.status
    with transaction.atomic():
        event.status = status
        event.save()
        _record(event, account, "status_changed", {"status": [old, status]}, reason)
    if status in {S.CONFIRMED, S.CANCELLED}:
        _activity(event, account, status)
    if status == S.CONFIRMED and old == S.PROPOSED:
        _tell_everyone(event, account)
    if status == S.CONFIRMED and old == S.PENDING:
        from .guest_mail import send_changed

        send_changed(event)  # a change that waited for approval
    if status == S.CANCELLED:
        # Phase 2: tell the people who were invited (review finding).
        from .planning import _notify_invitees

        _notify_invitees(event, f"Cancelled: {event.title}", account)
    return event


def set_event_archived(*, account, event, archived: bool) -> Event:
    _, edit = event_access(account=account, event=event)
    if edit != "manage":
        raise PermissionDeniedError("You are not allowed to archive this event.")
    if archived:
        if event.status not in {S.CANCELLED, S.COMPLETED}:
            raise ValidationPlatformError("Only cancelled or completed events can be archived.")
        old, event.status_before_archive, event.status = event.status, event.status, S.ARCHIVED
    else:
        if event.status != S.ARCHIVED:
            raise ValidationPlatformError("This event is not archived.")
        old, event.status = event.status, event.status_before_archive or S.COMPLETED
        event.status_before_archive = ""
    event.save()
    _record(event, account, "archived" if archived else "restored", {"status": [old, event.status]})
    return event


def add_organiser(*, account, event, recipient, role: str = EventOrganiser.Role.ORGANISER):
    _, edit = event_access(account=account, event=event)
    if edit != "manage":
        raise PermissionDeniedError("You are not allowed to change this event's organisers.")
    from apps.surfaces.console import is_console_person

    # Like invitees, the console is never an organiser.
    if is_console_person(recipient.person):
        raise ValidationPlatformError("The console can't be an organiser. Choose a family member.")
    if not has_active_membership(person=recipient.person, family_group=event.family_group):
        raise ValidationPlatformError("Organisers must be members of this family group.")
    try:
        role = EventOrganiser.Role(role).value
    except ValueError as exc:
        raise ValidationPlatformError("role must be organiser or contributor.") from exc
    org, _ = EventOrganiser.objects.update_or_create(
        event=event, account=recipient, defaults={"role": role, "added_by": account}
    )
    _record(event, account, "organiser_added", {"account": [None, recipient.username], "role": [None, role]})
    return org


def remove_organiser(*, account, event, organiser_id):
    _, edit = event_access(account=account, event=event)
    if edit != "manage":
        raise PermissionDeniedError("You are not allowed to change this event's organisers.")
    org = EventOrganiser.objects.filter(event=event, id=organiser_id).select_related("account").first()
    if org is None:
        raise ValidationPlatformError("Organiser not found.")
    username = org.account.username
    org.delete()
    _record(event, account, "organiser_removed", {"account": [username, None]})
