import datetime

from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.authz.services import has_active_membership
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import Person, UserAccount
from apps.platform.notifications import lead, rings

from . import birthdays, overlay, services
from .models import Calendar, CalendarAccess, Event, EventOrganiser


def _calendar(cal: Calendar, level: str, account=None) -> dict:
    return {
        "id": str(cal.id),
        "name": cal.name,
        "description": cal.description,
        "category": cal.category,
        "colour": cal.colour,
        "timezone": cal.timezone,
        "visibility": cal.visibility,
        "owner_type": cal.owner_type,
        "owner_person_id": str(cal.owner_person_id) if cal.owner_person_id else None,
        "owner_object_id": cal.owner_object_id or None,
        "is_archived": cal.is_archived,
        "my_access": level,
        "who_sees": overlay.who_sees(cal, account),
    }


def _people_of(event) -> list[dict]:
    """The people an event involves: its owner, organisers and family invitees."""
    out: dict[str, dict] = {}

    def add(account, role, reply=None):
        person = getattr(account, "person", None)
        if person is None:
            return
        key = str(person.id)
        if key not in out:
            out[key] = {"person_id": key, "name": person.display_name, "role": role, "reply": reply}

    if event.owner_id:
        add(event.owner, "owner")
    for o in event.organisers.select_related("account__person"):
        add(o.account, "organiser")
    for i in event.invitations.filter(account__isnull=False).select_related("account__person"):
        add(i.account, "invited", i.response)
    return list(out.values())


def _event(event, visibility: str, edit) -> dict:
    occurrence = getattr(event, "occurrence_start", None)
    base = {
        "id": str(event.id),
        "calendar_id": str(event.calendar_id),
        "starts_at": event.starts_at,
        "ends_at": event.ends_at,
        "all_day": event.all_day,
        # Phase 2: which occurrence of a repeating event this is.
        "repeats": event.repeats,
        "occurrence_start": occurrence,
    }
    if visibility != "full":
        # Free/busy only: nothing about what the event is (§13.1, §22 rule 12).
        return {**base, "busy_only": True, "can_free": bool(getattr(event, "can_free", False))}
    return {
        **base,
        "busy_only": False,
        # Whose event it is, so a view of several people can say so.
        "people": _people_of(event),
        "title": event.title,
        "description": event.description,
        "location": event.location,
        "event_type": event.event_type,
        "status": event.status,
        "timezone": event.timezone,
        "is_tentative": event.is_tentative,
        "details_private": event.details_private,
        "is_official": event.is_official,
        "owner": event.owner.username,
        # The name to show; the username stays for comparisons.
        "owner_name": event.owner.person.display_name if event.owner.person_id else event.owner.username,
        "organisers": [
            {"id": str(o.id), "username": o.account.username, "role": o.role}
            for o in event.organisers.select_related("account")
        ],
        "my_edit": edit if edit != "answer" else None,
        "created_at": event.created_at,
        "updated_at": event.updated_at,
        "repeat": ({"frequency": event.repeat_frequency, "interval": event.repeat_interval, "weekdays": event.repeat_weekdays,
                    "until": event.repeat_until, "count": event.repeat_count} if event.repeats else None),
        "reminder_minutes": lead.times(event.reminder_minutes, dated=event.all_day),
        "reminders_usual": event.reminder_minutes is None,
        "capacity": event.capacity,
        "occurrence_changed": getattr(event, "occurrence_changed", False),
    }


def _event_powers(account, event, visibility, edit) -> dict:
    """What this person may do to the event now: the apps show these; the server decides."""
    S = services.S
    manage, answer = edit == "manage", edit == "answer"
    status_ = event.status
    return {
        "edit": manage and status_ not in services.CLOSED,
        "contribute": edit == "contribute" and status_ not in services.CLOSED,
        "invite": manage and status_ not in (S.CANCELLED, S.ARCHIVED, S.DRAFT),
        "confirm": (manage or answer) and S.CONFIRMED in services.TRANSITIONS.get(status_, set()),
        "cancel": (manage or answer) and S.CANCELLED in services.TRANSITIONS.get(status_, set()),
        "archive": manage and status_ in (S.CANCELLED, S.COMPLETED),
        "restore": manage and status_ == S.ARCHIVED,
        "repeat": manage and status_ not in services.CLOSED,
        "organisers": manage,
        "history": visibility == "full",
    }


def _conflicts(request, event) -> list:
    from .planning import conflicts

    return conflicts(account=request.user, family_group=event.family_group, starts_at=event.starts_at,
                     ends_at=event.ends_at, exclude_event_id=event.id)


def _when(value, label):
    """Accept an ISO date-time or a plain date (for all-day events)."""
    if value in (None, ""):
        return None
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value
    parsed = parse_datetime(str(value))
    if parsed is None:
        parsed = parse_date(str(value))
    if parsed is None:
        raise ValidationPlatformError(f"{label} is not a valid date or date-time.")
    return parsed


def _utc(value, *, through=False) -> datetime.datetime:
    """Range bounds: a plain date or a time without a zone is taken as UTC. With `through`, a plain date as the end
    of a range includes that whole day, as tasks-due does."""
    if not isinstance(value, datetime.datetime):
        if through:
            value = value + datetime.timedelta(days=1)
        value = datetime.datetime.combine(value, datetime.time.min)
    if timezone.is_naive(value):
        value = value.replace(tzinfo=datetime.timezone.utc)
    return value


def _bool(value) -> bool:
    return str(value).lower() in {"1", "true", "yes", "on"}


def _birthdays_in(request, family, start, end, params) -> list[dict]:
    """Birthdays in the range for a member; left out when the list is narrowed by reply, type or status."""
    from apps.platform.common.api.filters import person_ids

    if not has_active_membership(person=request.user.person, family_group=family):
        return []
    if (params.get("reply") or "").strip() or params.get("type") or params.get("status"):
        return []
    rows = birthdays.events_between(family, start, end)
    people = person_ids(params)
    if people is not None:
        rows = [r for r in rows if r["people"][0]["person_id"] in {str(p) for p in people}]
    return rows


def _data(request) -> dict:
    return request.data.dict() if hasattr(request.data, "dict") else dict(request.data)


class CalendarListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        rows = services.visible_calendars(
            account=request.user,
            family_group=family,
            include_archived=_bool(request.query_params.get("archived")),
        )
        out = [_calendar(c, lvl, request.user) for c, lvl in rows]
        # The Birthdays calendar is worked out, not stored: it exists for every family member to see.
        if not _bool(request.query_params.get("archived")) and has_active_membership(person=request.user.person, family_group=family):
            out.append(birthdays.calendar_dict(family))
        return Response(out)

    def post(self, request):
        family = resolve_family_group(request)
        data = request.data
        owner_person = None
        if data.get("owner_person_id"):
            owner_person = Person.objects.filter(id=data["owner_person_id"]).first()
            if owner_person is None:
                raise ValidationPlatformError("Owner not found.")
        cal = services.create_calendar(
            account=request.user,
            family_group=family,
            name=data.get("name") or "",
            category=data.get("category") or Calendar.Category.PERSONAL,
            owner_type=data.get("owner_type") or Calendar.OwnerType.PERSONAL,
            owner_person=owner_person,
            owner_object_id=data.get("owner_object_id") or "",
            visibility=data.get("visibility") or Calendar.Visibility.PRIVATE,
            timezone_name=data.get("timezone") or "UTC",
            colour=data.get("colour") or "",
            description=data.get("description") or "",
        )
        return Response(_calendar(cal, "manage"), status=status.HTTP_201_CREATED)


class CalendarDetailView(APIView):
    def get(self, request, calendar_id):
        family = resolve_family_group(request)
        cal, level = services.get_calendar(account=request.user, calendar_id=calendar_id, family_group=family)
        return Response(_calendar(cal, level, request.user))

    def patch(self, request, calendar_id):
        family = resolve_family_group(request)
        cal, _ = services.get_calendar(account=request.user, calendar_id=calendar_id, family_group=family)
        cal = services.update_calendar(account=request.user, calendar=cal, changes=_data(request))
        return Response(_calendar(cal, "manage"))


class CalendarArchiveView(APIView):
    def post(self, request, calendar_id):
        family = resolve_family_group(request)
        cal, _ = services.get_calendar(account=request.user, calendar_id=calendar_id, family_group=family)
        cal = services.set_calendar_archived(
            account=request.user, calendar=cal, archived=True, reason=request.data.get("reason") or ""
        )
        return Response(_calendar(cal, "manage"))


class CalendarRestoreView(APIView):
    def post(self, request, calendar_id):
        family = resolve_family_group(request)
        cal, _ = services.get_calendar(account=request.user, calendar_id=calendar_id, family_group=family)
        cal = services.set_calendar_archived(account=request.user, calendar=cal, archived=False)
        return Response(_calendar(cal, "manage"))


class CalendarAccessView(APIView):
    def get(self, request, calendar_id):
        family = resolve_family_group(request)
        cal, _ = services.get_calendar(
            account=request.user, calendar_id=calendar_id, family_group=family, minimum="manage"
        )
        grants = CalendarAccess.objects.filter(calendar=cal).select_related("account")
        return Response(
            [
                {"id": str(g.id), "username": g.account.username, "level": g.level, "expires_at": g.expires_at}
                for g in grants
            ]
        )

    def post(self, request, calendar_id):
        family = resolve_family_group(request)
        cal, _ = services.get_calendar(account=request.user, calendar_id=calendar_id, family_group=family)
        recipient = UserAccount.objects.filter(username=(request.data.get("username") or "").strip()).first()
        if recipient is None:
            raise ValidationPlatformError("No such user.")
        expires = request.data.get("expires_at")
        grant = services.grant_calendar_access(
            account=request.user,
            calendar=cal,
            recipient=recipient,
            level=request.data.get("level") or "view",
            expires_at=parse_datetime(expires) if expires else None,
        )
        return Response(
            {"id": str(grant.id), "username": recipient.username, "level": grant.level},
            status=status.HTTP_201_CREATED,
        )


class CalendarAccessDeleteView(APIView):
    def delete(self, request, calendar_id, grant_id):
        family = resolve_family_group(request)
        cal, _ = services.get_calendar(account=request.user, calendar_id=calendar_id, family_group=family)
        services.revoke_calendar_access(account=request.user, calendar=cal, grant_id=grant_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


def _admin_filters(rows, params):
    """The administrator view's filters. They only narrow."""
    from apps.platform.common.api.filters import person_ids

    from .models import EventInvitation, EventOrganiser

    def base_id(event):
        return getattr(event, "series_event_id", None) or getattr(event, "id", None)

    people = person_ids(params)
    if people is not None or params.get("type") or params.get("status"):
        # A busy time that matched a filter would say what it is, or whose.
        rows = [r for r in rows if r[1] != "busy"]
    reply = (params.get("reply") or "").strip()
    if people is not None:
        ids = {str(base_id(e)) for e, _, _ in rows}
        involved = set()
        for event_id, person_id in EventInvitation.objects.filter(event_id__in=ids, account__person_id__in=people).values_list(
            "event_id", "account__person_id"
        ):
            involved.add(str(event_id))
        if not reply:
            involved |= {str(x) for x in EventOrganiser.objects.filter(event_id__in=ids, account__person_id__in=people).values_list("event_id", flat=True)}
            involved |= {str(base_id(e)) for e, _, _ in rows if getattr(e, "owner", None) and str(e.owner.person_id) in people}
        else:
            involved = {
                str(x) for x in EventInvitation.objects.filter(event_id__in=ids, account__person_id__in=people, response=reply).values_list("event_id", flat=True)
            }
        rows = [r for r in rows if str(base_id(r[0])) in involved]
    if params.get("type"):
        wanted = set(params["type"].split(","))
        rows = [r for r in rows if getattr(r[0], "event_type", "") in wanted]
    if params.get("status"):
        wanted = set(params["status"].split(","))
        rows = [r for r in rows if getattr(r[0], "status", "") in wanted]
    return rows


class EventListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        params = request.query_params
        now = timezone.now()
        start = _when(params.get("from"), "from") or now - datetime.timedelta(days=7)
        end = _when(params.get("to"), "to") or now + datetime.timedelta(days=60)
        bare_end = len(str(params.get("to") or "").strip()) == 10
        start, end = _utc(start), _utc(end.date() if bare_end and isinstance(end, datetime.datetime) else end, through=bare_end)
        calendar_ids = [c for c in (params.get("calendars") or "").split(",") if c.strip()] or None
        birthday_cal = birthdays.calendar_id(family)
        real_ids = [c for c in calendar_ids if c.strip() != birthday_cal] if calendar_ids else None
        rows = [] if calendar_ids and not real_ids else services.list_events(
            account=request.user,
            family_group=family,
            start=start,
            end=end,
            calendar_ids=real_ids,
            include_archived=_bool(params.get("archived")),
        )
        rows = _admin_filters(rows, params)
        data = [_event(e, v, ed) for e, v, ed in rows[:1000]]
        if (not calendar_ids or birthday_cal in calendar_ids) and not _bool(params.get("archived")):
            data = sorted(data + _birthdays_in(request, family, start, end, params), key=lambda e: e["starts_at"])
        return Response(data)

    def post(self, request):
        family = resolve_family_group(request)
        data = request.data
        cal, _ = services.get_calendar(
            account=request.user, calendar_id=data.get("calendar_id"), family_group=family
        )
        event = services.create_event(
            account=request.user,
            calendar=cal,
            title=data.get("title") or "",
            starts_at=_when(data.get("starts_at"), "starts_at"),
            ends_at=_when(data.get("ends_at"), "ends_at"),
            all_day=_bool(data.get("all_day")),
            timezone_name=data.get("timezone") or None,
            description=data.get("description") or "",
            location=data.get("location") or "",
            event_type=data.get("event_type") or "other",
            status=data.get("status") or None,
            is_tentative=_bool(data.get("is_tentative")),
            details_private=_bool(data.get("details_private")),
            is_official=_bool(data.get("is_official")),
        )
        visibility, edit = services.event_access(account=request.user, event=event)
        from apps.platform.common.undo import token_for

        return Response({**_event(event, visibility, edit), "conflicts": _conflicts(request, event),
                         "undo": token_for(request.user, "event", event)}, status=status.HTTP_201_CREATED)


class EventDetailView(APIView):
    def get(self, request, event_id):
        family = resolve_family_group(request)
        try:
            event, visibility, edit = services.get_event(
                account=request.user, event_id=event_id, family_group=family, need_full=False
            )
        except PermissionDeniedError:
            birthday = _birthday(request, family, event_id)
            if birthday is None:
                raise
            return Response({
                **birthday, "first_occurrence": True, "rings": False, "can_ring": False, "my_invitation": None,
                "can": {k: False for k in ("edit", "contribute", "invite", "confirm", "cancel", "archive", "restore", "repeat", "organisers", "history")},
            })
        series = event
        first = True
        wanted = parse_datetime(request.query_params.get("occurrence") or "")
        if wanted is not None and event.repeats:
            # One occurrence of a repeating event shows its own date and times.
            if timezone.is_naive(wanted):
                wanted = timezone.make_aware(wanted, datetime.timezone.utc)
            window = datetime.timedelta(minutes=1)
            moved = event.exceptions.filter(original_start=wanted, cancelled=False).exclude(starts_at=None).first()
            lo, hi = (moved.starts_at, moved.ends_at or moved.starts_at) if moved else (wanted, wanted)
            match = [o for o in planning.occurrences(event, min(lo, wanted) - window, max(hi, wanted) + datetime.timedelta(days=1))
                     if o["original_start"] == wanted]
            if match:
                event = planning.as_occurrence(event, match[0])
                first = wanted == series.starts_at
        if visibility == "busy":
            event.can_free = services.can_free(services._Context(request.user, family), series)
        data = _event(event, visibility, edit)
        if visibility != "busy":
            data["first_occurrence"] = first
            data["can"] = _event_powers(request.user, series, visibility, edit)
            mine = EventInvitation.objects.filter(event=series, account=request.user).first()
            data["rings"] = rings.is_on(account=request.user, kind="Event", object_id=series.id)
            data["can_ring"] = not series.all_day and request.user.id in {p.id for p in planning.reminded_people(series)}
            data["my_invitation"] = ({"id": str(mine.id), "response": mine.response, "muted": mine.reminders_muted} if mine else None)
        return Response(data)

    def patch(self, request, event_id):
        family = resolve_family_group(request)
        event, _, _ = services.get_event(account=request.user, event_id=event_id, family_group=family)
        changes = _data(request)
        reason = changes.pop("reason", "") or ""
        for key in ("starts_at", "ends_at"):
            if key in changes:
                changes[key] = _when(changes[key], key)
        for key in ("all_day", "is_tentative", "details_private", "is_official"):
            if key in changes:
                changes[key] = _bool(changes[key])
        event = services.update_event(account=request.user, event=event, changes=changes, reason=reason)
        visibility, edit = services.event_access(account=request.user, event=event)
        return Response({**_event(event, visibility, edit), "conflicts": _conflicts(request, event)})


class EventStatusView(APIView):
    def post(self, request, event_id):
        family = resolve_family_group(request)
        event, _, _ = services.get_event(account=request.user, event_id=event_id, family_group=family)
        event = services.change_status(
            account=request.user,
            event=event,
            status=request.data.get("status") or "",
            reason=request.data.get("reason") or "",
        )
        visibility, edit = services.event_access(account=request.user, event=event)
        return Response(_event(event, visibility, edit))


class EventFreeView(APIView):
    """Free the time of a private event whose people have all left the family, without saying what it was."""

    def post(self, request, event_id):
        event, _, _ = services.get_event(account=request.user, event_id=event_id, family_group=resolve_family_group(request), need_full=False)
        services.free_time(account=request.user, event=event)
        return Response({"freed": True})


class EventArchiveView(APIView):
    archived = True

    def post(self, request, event_id):
        family = resolve_family_group(request)
        event, _, _ = services.get_event(account=request.user, event_id=event_id, family_group=family)
        event = services.set_event_archived(account=request.user, event=event, archived=self.archived)
        visibility, edit = services.event_access(account=request.user, event=event)
        return Response(_event(event, visibility, edit))


class EventRestoreView(EventArchiveView):
    archived = False


class EventHistoryView(APIView):
    def get(self, request, event_id):
        family = resolve_family_group(request)
        event, _, _ = services.get_event(account=request.user, event_id=event_id, family_group=family)
        return Response(
            [
                {
                    "action": h.action,
                    "actor": h.actor.username if h.actor_id else None,
                    "changes": h.changes,
                    "reason": h.reason,
                    "at": h.created_at,
                }
                for h in event.history.select_related("actor")
            ]
        )


class EventOrganiserView(APIView):
    def post(self, request, event_id):
        family = resolve_family_group(request)
        event, _, _ = services.get_event(account=request.user, event_id=event_id, family_group=family)
        recipient = UserAccount.objects.filter(username=(request.data.get("username") or "").strip()).first()
        if recipient is None:
            raise ValidationPlatformError("No such user.")
        org = services.add_organiser(
            account=request.user,
            event=event,
            recipient=recipient,
            role=request.data.get("role") or EventOrganiser.Role.ORGANISER,
        )
        return Response(
            {"id": str(org.id), "username": recipient.username, "role": org.role},
            status=status.HTTP_201_CREATED,
        )


class EventOrganiserDeleteView(APIView):
    def delete(self, request, event_id, organiser_id):
        family = resolve_family_group(request)
        event, _, _ = services.get_event(account=request.user, event_id=event_id, family_group=family)
        services.remove_organiser(account=request.user, event=event, organiser_id=organiser_id)
        return Response(status=status.HTTP_204_NO_CONTENT)



# ---- Phase 2 ---------------------------------------------------------------

from rest_framework.permissions import AllowAny  # noqa: E402

from apps.platform.common.exceptions import PermissionDeniedError  # noqa: E402

from . import planning  # noqa: E402
from .models import EventInvitation  # noqa: E402


def _birthday(request, family, event_id):
    if not has_active_membership(person=request.user.person, family_group=family):
        return None
    return birthdays.event_by_id(family, event_id)


def _ev(request, event_id, need_full=True):
    family = resolve_family_group(request)
    return services.get_event(account=request.user, event_id=event_id, family_group=family, need_full=need_full)


def _invitation(inv, me) -> dict:
    return {"id": str(inv.id), "who": inv.display_name, "username": inv.account.username if inv.account_id else None,
            "guest": inv.account_id is None, "guest_email": inv.guest_email if inv.account_id is None else None,
            "response": inv.response, "note": inv.note, "attendance": inv.attendance, "is_me": inv.account_id == me.id,
            # Set only right after inviting a guest: their email couldn't be sent.
            "email_failed": bool(getattr(inv, "email_failed", False))}


def _range(params, default_days=31):
    start = _utc(_when(params.get("start"), "start") or timezone.now())
    end = _utc(_when(params.get("end"), "end") or start + datetime.timedelta(days=default_days))
    if end <= start:
        raise ValidationPlatformError("The end must be after the start.")
    return start, end


class EventRepeatView(APIView):
    def post(self, request, event_id):
        event, v, e = _ev(request, event_id)
        d = request.data
        planning.set_repeat(account=request.user, event=event, frequency=d.get("frequency") or "", interval=d.get("interval") or 1,
                            weekdays=d.get("weekdays") or [], until=parse_date(str(d.get("until") or "")) or None,
                            count=d.get("count") or None)
        return Response(_event(event, v, e))


class EventOccurrenceView(APIView):
    """{action: skip | change | add | split, original_start, ...}"""

    def post(self, request, event_id):
        event, v, e = _ev(request, event_id)
        d = request.data
        action = d.get("action")
        original = _utc(_when(d.get("original_start"), "original_start")) if d.get("original_start") else None
        starts = _utc(_when(d.get("starts_at"), "starts_at")) if d.get("starts_at") else None
        ends = _utc(_when(d.get("ends_at"), "ends_at")) if d.get("ends_at") else None
        if action == "skip":
            planning.skip_occurrence(account=request.user, event=event, original_start=original, reason=d.get("reason") or "")
        elif action == "change":
            planning.change_occurrence(account=request.user, event=event, original_start=original, starts_at=starts, ends_at=ends,
                                       title=d.get("title") or "", location=d.get("location") or "")
        elif action == "add":
            if starts is None:
                raise ValidationPlatformError("Give the extra occurrence a start.")
            planning.add_occurrence(account=request.user, event=event, starts_at=starts, ends_at=ends)
        elif action == "split":
            changes = {k: d[k] for k in ("title", "description", "location") if k in d}
            if starts:
                changes["starts_at"] = starts
            if ends:
                changes["ends_at"] = ends
            new = planning.split_future(account=request.user, event=event, original_start=original, changes=changes)
            return Response(_event(new, "full", "manage"), status=status.HTTP_201_CREATED)
        else:
            raise ValidationPlatformError("Unknown action.")
        return Response({"ok": True})


class EventInvitationView(APIView):
    def get(self, request, event_id):
        if not Event.objects.filter(id=event_id).exists() and _birthday(request, resolve_family_group(request), event_id):
            return Response([])
        event, _, edit = _ev(request, event_id)
        invs = event.invitations.select_related("account")
        if edit != "manage":
            # Guests and other invitees see who's coming, not guests' emails or notes.
            return Response([{**_invitation(i, request.user), "guest_email": None, "note": "" if not i.account_id == request.user.id else i.note}
                             for i in invs])
        return Response([_invitation(i, request.user) for i in invs])

    def post(self, request, event_id):
        event, _, _ = _ev(request, event_id)
        made = planning.invite(account=request.user, event=event, usernames=request.data.get("usernames") or [],
                               guests=request.data.get("guests") or [])
        return Response([_invitation(i, request.user) for i in made], status=status.HTTP_201_CREATED)


class InvitationDetailView(APIView):
    def _get(self, request, invitation_id):
        family = resolve_family_group(request)
        inv = EventInvitation.objects.select_related("event", "account").filter(id=invitation_id, event__family_group=family).first()
        if inv is None:
            raise PermissionDeniedError("Not found.")
        return inv

    def post(self, request, invitation_id):
        inv = planning.record_attendance(account=request.user, invitation=self._get(request, invitation_id),
                                         attendance=request.data.get("attendance") or "")
        return Response(_invitation(inv, request.user))

    def delete(self, request, invitation_id):
        planning.uninvite(account=request.user, invitation=self._get(request, invitation_id))
        return Response(status=status.HTTP_204_NO_CONTENT)


class RsvpView(APIView):
    def post(self, request, event_id):
        event, _, _ = _ev(request, event_id)
        inv = planning.respond(account=request.user, event=event, response=request.data.get("response") or "",
                               note=request.data.get("note") or "")
        warnings = planning.conflicts(account=request.user, family_group=event.family_group, starts_at=event.starts_at,
                                      ends_at=event.ends_at, exclude_event_id=event.id) if inv.response == "accepted" else []
        return Response({**_invitation(inv, request.user), "conflicts": warnings})


class EventRemindersView(APIView):
    def post(self, request, event_id):
        event, v, e = _ev(request, event_id)
        if "muted" in request.data:
            planning.mute_reminders(account=request.user, event=event, muted=_bool(request.data["muted"]))
            return Response({"muted": _bool(request.data["muted"])})
        planning.set_reminders(account=request.user, event=event, minutes=request.data.get("minutes"))
        return Response(_event(event, v, e))


class EventCapacityView(APIView):
    def post(self, request, event_id):
        event, v, e = _ev(request, event_id)
        planning._require_manage(request.user, event)
        cap = request.data.get("capacity")
        if cap in (None, ""):
            event.capacity = None
        else:
            try:
                event.capacity = int(cap)
            except (TypeError, ValueError) as exc:
                raise ValidationPlatformError("Capacity is a whole number.") from exc
            if event.capacity < 1:
                raise ValidationPlatformError("Capacity is at least 1.")
        event.save(update_fields=["capacity", "updated_at"])
        return Response(_event(event, v, e))


class ConflictView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        start, end = _range(request.query_params, 1)
        return Response(planning.conflicts(account=request.user, family_group=family, starts_at=start, ends_at=end,
                                           exclude_event_id=request.query_params.get("exclude")))


class AvailabilityView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        start, end = _range(request.query_params, 7)
        users = [u for u in (request.query_params.get("users") or "").split(",") if u.strip()]
        return Response(planning.free_busy(account=request.user, family_group=family, usernames=users, start=start, end=end))


class SuggestView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        p = request.query_params
        users = [u for u in (p.get("users") or "").split(",") if u.strip()]
        try:
            duration = int(p.get("duration") or 60)
        except ValueError as exc:
            raise ValidationPlatformError("duration is in minutes.") from exc
        day = parse_date(p.get("date") or "") or timezone.localdate()
        return Response(planning.suggest_times(account=request.user, family_group=family, usernames=users, duration_minutes=duration,
                                               start_date=day, tz=p.get("tz") or "UTC"))


class TasksDueView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        start, end = _range(request.query_params)
        return Response(planning.tasks_due(account=request.user, family_group=family, start=start, end=end))


class ExportView(APIView):
    def get(self, request):
        from django.http import HttpResponse

        from apps.platform.audit.services import record_audit

        family = resolve_family_group(request)
        start, end = _range(request.query_params, 90)
        text = planning.export_ics(account=request.user, family_group=family, start=start, end=end)
        record_audit(department="D08", action="calendar.exported", summary="Exported calendar to .ics", actor=request.user,
                     family_group=family, object_type="Calendar", object_id="")
        response = HttpResponse(text, content_type="text/calendar; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="familyos.ics"'
        return response


class MyInvitationsView(APIView):
    """Your invitations: `?status=pending` for ones waiting for your
    answer, `answered` for the rest; upcoming events only, soonest first, 10 at a time."""

    def get(self, request):
        from apps.platform.common.paging import paged

        from .models import EventInvitation

        family = resolve_family_group(request)
        from django.db.models import Q

        now = timezone.now()
        # Upcoming: not over yet, or a repeating event whose repeats haven't ended.
        upcoming = Q(event__ends_at__gte=now) | (~Q(event__repeat_frequency="") & (
            Q(event__repeat_until__isnull=True) | Q(event__repeat_until__gte=timezone.localdate())))
        qs = EventInvitation.objects.filter(upcoming, account=request.user, event__family_group=family, event__calendar__is_archived=False) \
            .exclude(event__status__in=["cancelled", "archived"]).select_related("event", "event__calendar").order_by("event__starts_at", "id")
        wanted = request.query_params.get("status") or ""
        if wanted == "pending":
            qs = qs.filter(response=EventInvitation.Response.PENDING)
        elif wanted == "answered":
            qs = qs.exclude(response=EventInvitation.Response.PENDING)
        def row(inv):
            e = inv.event
            return {"id": str(inv.id), "response": inv.response, "note": inv.note,
                    "event": {"id": str(e.id), "title": e.title, "starts_at": e.starts_at, "ends_at": e.ends_at, "all_day": e.all_day,
                              "location": e.location, "calendar": e.calendar.name}}
        return paged(request, qs, row)

class GuestRsvpView(APIView):
    """Signed-out guests answer with the token from their emailed link (in the body, never a URL)."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        token = request.data.get("token") or ""
        if request.data.get("response"):
            return Response(planning.guest_respond(token, request.data["response"], request.data.get("note") or ""))
        return Response(planning.guest_view(token))


class AlsoOnView(APIView):
    """Tasks that are due, the person's own reminders and the meetings they are invited to, for every calendar view."""

    def get(self, request):
        family = resolve_family_group(request)
        start, end = _range(request.query_params)
        return Response(overlay.also_on(account=request.user, family_group=family, start=start, end=end))
