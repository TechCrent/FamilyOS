"""D08 Phase 2: repeating events, invitations and RSVP, attendance,
reminders, conflict warnings, shared availability and suggested times.

Rules kept here:
  - a repeating event is one record plus exceptions; every occurrence is
    identified by when it was originally due, and can be skipped, changed,
    or split off with all later ones (§4.5, rule 5);
  - occurrences keep their local wall-clock time across daylight-saving
    changes (§5);
  - an invitation lets you see the event, never change it (rule 1);
  - conflicts are warnings, never a block (§5.1);
  - availability shows busy/tentative blocks only, and only where the person
    already lets the viewer see at least their busy time (§5.2, rule 12).
"""

from __future__ import annotations

import copy
import datetime
import hashlib
import secrets
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.authz.services import has_active_membership
from apps.surfaces.console import is_console_person
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import Calendar, Event, EventInvitation, EventOccurrence, EventOrganiser, EventReminderLog
from .services import S, _Context, _event_access, _level, _record, list_events

FREQUENCIES = ("daily", "weekly", "monthly", "yearly")
MAX_OCCURRENCES = 1000
I = EventInvitation.Response
EXTERNAL = ["in_app", "email", "push"]


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _require_manage(account, event):
    _, edit = _event_access(_Context(account, event.family_group), event)
    if edit != "manage":
        raise PermissionDeniedError("Only the event's owner, an organiser or a calendar editor can do this.")


def _notify(recipients, event, title, body="", actor=None):
    from apps.platform.notifications.services import create_notification

    seen = set()
    for r in recipients:
        if r is None or r.id in seen or (actor is not None and r.id == actor.id):
            continue
        seen.add(r.id)
        create_notification(recipient=r, department="D08", title=title[:255], body=body, family_group=event.family_group,
                            locked_preview="Calendar update", source_object_type="Event", source_object_id=str(event.id),
                            channels=EXTERNAL)


def organisers_of(event) -> list:
    return [event.owner] + [o.account for o in event.organisers.select_related("account").filter(role=EventOrganiser.Role.ORGANISER)]


# --- repetition ----------------------------------------------------------------------------


def _add_months(d: datetime.date, months: int) -> datetime.date | None:
    import calendar as _cal

    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    if d.day > _cal.monthrange(year, month)[1]:
        return None  # e.g. the 31st: months without one are skipped, as calendars usually do
    return d.replace(year=year, month=month)


def _local_dates(event):
    """Yield the local dates of each occurrence, in order (no exceptions applied)."""
    tz = ZoneInfo(event.timezone or "UTC")
    first = event.starts_at.astimezone(tz).date()
    freq, step = event.repeat_frequency, max(event.repeat_interval or 1, 1)
    produced = 0
    # No overall cap: a daily event repeats for as long as it's meant to (review
    # finding - a 1,000-occurrence cap made long series vanish). The step
    # bound below only stops runaway loops.
    for n in range(200_000):
        if freq == "daily":
            dates = [first + datetime.timedelta(days=n * step)]
        elif freq == "weekly":
            week_start = first - datetime.timedelta(days=first.weekday()) + datetime.timedelta(weeks=n * step)
            days = sorted(set(event.repeat_weekdays or [first.weekday()]))
            dates = [week_start + datetime.timedelta(days=d) for d in days]
        elif freq == "monthly":
            dates = [x for x in [_add_months(first, n * step)] if x]
        else:
            dates = [x for x in [_add_months(first, 12 * n * step)] if x]
        for d in dates:
            if d < first:
                continue
            if event.repeat_until and d > event.repeat_until:
                return
            if event.repeat_count and produced >= event.repeat_count:
                return
            produced += 1
            yield d


def _at(event, d: datetime.date) -> tuple[datetime.datetime, datetime.datetime]:
    """The occurrence on local date d, keeping the original local start time."""
    tz = ZoneInfo(event.timezone or "UTC")
    local = event.starts_at.astimezone(tz)
    start = datetime.datetime.combine(d, local.time().replace(tzinfo=None)).replace(tzinfo=tz)
    return start.astimezone(datetime.timezone.utc), (start + (event.ends_at - event.starts_at)).astimezone(datetime.timezone.utc)


def occurrences(event, start, end) -> list[dict]:
    """Occurrences overlapping [start, end), with exceptions applied."""
    if not event.repeats:
        if event.starts_at < end and event.ends_at > start:
            return [{"start": event.starts_at, "end": event.ends_at, "original_start": None, "title": event.title,
                     "location": event.location, "changed": False}]
        return []
    exceptions = {x.original_start: x for x in event.exceptions.all() if x.original_start is not None}
    duration = event.ends_at - event.starts_at
    out = []
    for d in _local_dates(event):
        s, e = _at(event, d)
        if s - duration > end:
            break
        x = exceptions.get(s)
        if x is not None:
            if x.cancelled:
                continue
            occ = {"start": x.starts_at or s, "end": x.ends_at or e, "original_start": s, "title": x.title or event.title,
                   "location": x.location or event.location, "changed": True}
        else:
            occ = {"start": s, "end": e, "original_start": s, "title": event.title, "location": event.location, "changed": False}
        if occ["start"] < end and occ["end"] > start:
            out.append(occ)
    for x in event.exceptions.all():
        if x.original_start is None and not x.cancelled and x.starts_at < end and x.ends_at > start:
            out.append({"start": x.starts_at, "end": x.ends_at, "original_start": None, "title": x.title or event.title,
                        "location": x.location or event.location, "changed": True, "extra": str(x.id)})
    return sorted(out, key=lambda o: o["start"])


def as_occurrence(event, occ: dict):
    """A copy of the event carrying one occurrence's details (never saved)."""
    copy_ = copy.copy(event)
    copy_.starts_at, copy_.ends_at, copy_.title, copy_.location = occ["start"], occ["end"], occ["title"], occ["location"]
    copy_.occurrence_start = occ["original_start"]
    copy_.occurrence_changed = occ["changed"]
    return copy_


def _is_occurrence(event, original_start) -> bool:
    if original_start is None:
        return False
    window = datetime.timedelta(minutes=1)
    return any(o["original_start"] == original_start for o in occurrences(event, original_start - window, original_start + window)) or \
        EventOccurrence.objects.filter(event=event, original_start=original_start).exists()


def set_repeat(*, account, event, frequency: str, interval: int = 1, weekdays=None, until=None, count=None) -> Event:
    _require_manage(account, event)
    if frequency and frequency not in FREQUENCIES:
        raise ValidationPlatformError("Repeat daily, weekly, monthly or yearly.")
    interval = int(interval or 1)
    if not 1 <= interval <= 99:
        raise ValidationPlatformError("Repeat every 1 to 99 periods.")
    weekdays = sorted({int(d) for d in (weekdays or [])})
    if any(not 0 <= d <= 6 for d in weekdays) or (weekdays and frequency != "weekly"):
        raise ValidationPlatformError("Weekdays (0 = Monday … 6 = Sunday) apply to weekly repeats only.")
    if count is not None and not 1 <= int(count) <= MAX_OCCURRENCES:
        raise ValidationPlatformError(f"Repeat between 1 and {MAX_OCCURRENCES} times.")
    if (event.ends_at - event.starts_at).days > 31:
        raise ValidationPlatformError("Events longer than a month can't repeat.")
    if frequency and until:
        first_day = event.starts_at.astimezone(ZoneInfo(event.timezone or "UTC")).date()
        if (until if isinstance(until, datetime.date) else datetime.date.fromisoformat(str(until))) < first_day:
            raise ValidationPlatformError("The repeat has to end on or after the event's first day.")
    old = {"frequency": event.repeat_frequency, "interval": event.repeat_interval}
    event.repeat_frequency, event.repeat_interval, event.repeat_weekdays = frequency or "", interval, weekdays
    event.repeat_until, event.repeat_count = until or None, int(count) if count else None
    event.save()
    _record(event, account, "repeat_set", {"repeat": [old, {"frequency": frequency, "interval": interval, "weekdays": weekdays,
                                                            "until": str(until) if until else None, "count": count}]})
    return event


def skip_occurrence(*, account, event, original_start, reason="") -> EventOccurrence:
    _require_manage(account, event)
    if not _is_occurrence(event, original_start):
        raise ValidationPlatformError("That isn't one of this event's occurrences.")
    x, _ = EventOccurrence.objects.update_or_create(event=event, original_start=original_start,
                                                    defaults={"cancelled": True, "note": reason[:255], "changed_by": account})
    _record(event, account, "occurrence_skipped", {"occurrence": original_start.isoformat()}, reason)
    _notify_invitees(event, f"One occurrence of '{event.title}' is cancelled ({original_start:%d %b})", account)
    return x


def change_occurrence(*, account, event, original_start, starts_at=None, ends_at=None, title="", location="") -> EventOccurrence:
    _require_manage(account, event)
    if not _is_occurrence(event, original_start):
        raise ValidationPlatformError("That isn't one of this event's occurrences.")
    duration = event.ends_at - event.starts_at
    starts_at = starts_at or original_start
    ends_at = ends_at or (starts_at + duration)
    if ends_at <= starts_at:
        raise ValidationPlatformError("The end must be after the start.")
    x, _ = EventOccurrence.objects.update_or_create(
        event=event, original_start=original_start,
        defaults={"cancelled": False, "starts_at": starts_at, "ends_at": ends_at, "title": (title or "")[:255],
                  "location": (location or "")[:500], "changed_by": account})
    _record(event, account, "occurrence_changed", {"occurrence": original_start.isoformat(), "to": starts_at.isoformat()})
    _notify_invitees(event, f"An occurrence of '{event.title}' changed: now {starts_at:%d %b %H:%M}", account)
    return x


def add_occurrence(*, account, event, starts_at, ends_at=None) -> EventOccurrence:
    _require_manage(account, event)
    if not event.repeats:
        raise ValidationPlatformError("Only repeating events take extra occurrences.")
    ends_at = ends_at or starts_at + (event.ends_at - event.starts_at)
    if ends_at <= starts_at:
        raise ValidationPlatformError("The end must be after the start.")
    x = EventOccurrence.objects.create(event=event, original_start=None, starts_at=starts_at, ends_at=ends_at, changed_by=account)
    _record(event, account, "occurrence_added", {"at": starts_at.isoformat()})
    return x


def split_future(*, account, event, original_start, changes: dict) -> Event:
    """'This and all future occurrences': the series ends before this one and
    a new series (with the changes) carries on from it. Past occurrences and
    their records stay as they were (rule 14)."""
    _require_manage(account, event)
    if not event.repeats or not _is_occurrence(event, original_start):
        raise ValidationPlatformError("That isn't one of this event's occurrences.")
    if original_start == event.starts_at:
        raise ValidationPlatformError("That's the first occurrence: change the whole series instead.")
    allowed = {"title", "description", "location", "starts_at", "ends_at"}
    if set(changes) - allowed:
        raise ValidationPlatformError("Only the title, description, location and times can change from here on.")
    tz = ZoneInfo(event.timezone or "UTC")
    duration = event.ends_at - event.starts_at
    with transaction.atomic():
        new = copy.copy(event)
        new.pk = None
        new.id = None
        new._state.adding = True
        import uuid

        new.id = uuid.uuid4()
        new.split_from = event
        new.starts_at = changes.get("starts_at") or original_start
        new.ends_at = changes.get("ends_at") or new.starts_at + duration
        for f in ("title", "description", "location"):
            if f in changes:
                setattr(new, f, changes[f])
        if event.repeat_count:
            done = sum(1 for d in _local_dates(event) if _at(event, d)[0] < original_start)
            new.repeat_count = max(event.repeat_count - done, 1)
        new.save()
        event.repeat_until = original_start.astimezone(tz).date() - datetime.timedelta(days=1)
        event.repeat_count = None
        event.save()
        for inv in event.invitations.all():
            EventInvitation.objects.create(event=new, account=inv.account, guest_name=inv.guest_name, guest_email=inv.guest_email,
                                           response=inv.response, note=inv.note, invited_by=inv.invited_by,
                                           reminders_muted=inv.reminders_muted)
        for org in event.organisers.all():
            EventOrganiser.objects.create(event=new, account=org.account, role=org.role, added_by=org.added_by)
        _record(event, account, "series_split", {"from": original_start.isoformat(), "new_series": str(new.id)})
        _record(new, account, "created_from_split", {"from_series": str(event.id)})
    _notify_invitees(new, f"'{event.title}' changes from {original_start:%d %b} on", account)
    return new


# --- invitations, RSVP, attendance ------------------------------------------------------------


def invitation_for(account, event):
    return EventInvitation.objects.filter(event=event, account=account).first()


def _notify_invitees(event, title, actor=None):
    _notify([i.account for i in event.invitations.select_related("account")
             if i.account_id and i.response != I.DECLINED], event, title, actor=actor)
    from .guest_mail import send_changed

    send_changed(event, cancelled=event.status == S.CANCELLED)  # guests without an account get the new calendar file


def invite(*, account, event, usernames=(), guests=()) -> list[EventInvitation]:
    from apps.platform.identity.models import UserAccount

    _require_manage(account, event)
    if event.status in (S.CANCELLED, S.ARCHIVED, S.DRAFT):
        raise ValidationPlatformError("Invite people once the event is published and not cancelled.")
    made = []
    for name in usernames:
        user = UserAccount.objects.filter(username=(name or "").strip()).first()
        # The console is never an invitee.
        if user is not None and is_console_person(user.person):
            raise ValidationPlatformError("The console can't be invited. Choose family members.")
        if user is None or not has_active_membership(person=user.person, family_group=event.family_group):
            raise ValidationPlatformError(f"'{name}' isn't a member of this family.")
        inv, created = EventInvitation.objects.get_or_create(event=event, account=user, defaults={"invited_by": account})
        if created:
            made.append(inv)
            _notify([user], event, f"You're invited: {event.title} ({event.starts_at:%d %b})", actor=account)
    for g in guests:
        name, email = (g.get("name") or "").strip(), (g.get("email") or "").strip().lower()
        if not name or not email:
            raise ValidationPlatformError("A guest needs a name and an email address.")
        # A real address, and each guest once.
        from django.core.exceptions import ValidationError
        from django.core.validators import validate_email

        try:
            validate_email(email)
        except ValidationError as exc:
            raise ValidationPlatformError(f"'{email}' isn't an email address.") from exc
        if EventInvitation.objects.filter(event=event, guest_email=email).exists():
            raise ValidationPlatformError(f"{email} is already invited.")
        token = secrets.token_urlsafe(24)
        inv = EventInvitation.objects.create(event=event, guest_name=name[:255], guest_email=email, token_hash=_hash(token),
                                             invited_by=account)
        made.append(inv)
        inv.email_failed = not _email_guest(inv, token)
    if made:
        _record(event, account, "invited", {"invited": [i.display_name for i in made]})
    return made


def _email_guest(inv, token):
    from apps.platform.notifications.channels import ChannelError, app_url, send_email

    e = inv.event
    when = e.starts_at.astimezone(ZoneInfo(e.timezone or "UTC")).strftime("%A %d %B %Y, %H:%M")
    from apps.platform.notifications.email_design import Mail

    mail = Mail(heading=f"You're invited to {e.title}", paragraphs=[f"Hello {inv.guest_name},", "Please let the organisers know if you can come."],
                facts=[("When", f"{when} ({e.timezone})"), *([("Where", e.location)] if e.location else [])],
                button_label="Reply to the invitation", button_url=app_url("/rsvp#token=" + token),
                after=["This link is only for you. Please don't forward it."], preheader="You have an invitation.")
    try:
        from .guest_mail import attachment

        send_email(inv.guest_email, f"Invitation: {e.title}", mail=mail, attachments=[attachment(e)])
    except ChannelError:
        return False  # the organiser is told, and the guest stays awaiting a response
    return True


def _accepted_count(event) -> int:
    return event.invitations.filter(response=I.ACCEPTED).count()


def _apply_response(inv: EventInvitation, response: str, note: str):
    if response not in (I.ACCEPTED, I.TENTATIVE, I.DECLINED):
        raise ValidationPlatformError("Answer yes, maybe or no.")
    event = inv.event
    if event.status in (S.CANCELLED, S.ARCHIVED):
        raise ValidationPlatformError("This event was cancelled.")
    was = inv.response
    if response == I.ACCEPTED and was != I.ACCEPTED and event.capacity and _accepted_count(event) >= event.capacity:
        response = I.WAITLISTED  # full: join the waiting list (§6.2-6.3)
    if response == was == I.WAITLISTED:
        # Still waiting: keep their place in the queue, and don't tell the organisers again.
        if (note or "")[:500] != inv.note:
            inv.note = (note or "")[:500]
            inv.save(update_fields=["note", "updated_at"])
        return inv
    inv.response, inv.note, inv.responded_at = response, (note or "")[:500], timezone.now()
    inv.save()
    if was == I.ACCEPTED and response != I.ACCEPTED:
        _promote_waitlist(event)
    who = inv.display_name
    _notify(organisers_of(event), event, f"{who}: {inv.get_response_display().lower()}, {event.title}", note,
            actor=inv.account)
    return inv


def _promote_waitlist(event):
    if event.capacity and _accepted_count(event) >= event.capacity:
        return
    nxt = event.invitations.filter(response=I.WAITLISTED).order_by("responded_at").first()
    if nxt is not None:
        nxt.response = I.ACCEPTED
        nxt.save(update_fields=["response", "updated_at"])
        if nxt.account_id:
            _notify([nxt.account], event, f"A place opened up, you're going to {event.title}")


def respond(*, account, event, response: str, note="") -> EventInvitation:
    inv = invitation_for(account, event)
    if inv is None:
        raise PermissionDeniedError("You weren't invited to this event.")
    with transaction.atomic():
        Event.objects.select_for_update().filter(pk=event.pk).first()  # serialise capacity checks
        return _apply_response(inv, response, note)


def guest_invitation(token: str) -> EventInvitation:
    inv = EventInvitation.objects.select_related("event").filter(token_hash=_hash(token or ""), account__isnull=True).first()
    if inv is None or not token:
        raise PermissionDeniedError("This invitation link isn't valid.")
    return inv


def guest_view(token: str) -> dict:
    """Only what the guest was invited to see: the event basics and their own answer (rule 13)."""
    inv = guest_invitation(token)
    e = inv.event
    return {"guest": inv.guest_name, "title": e.title, "starts_at": e.starts_at, "ends_at": e.ends_at, "timezone": e.timezone,
            "location": e.location, "status": e.status, "response": inv.response, "note": inv.note}


def guest_respond(token: str, response: str, note="") -> dict:
    inv = guest_invitation(token)
    with transaction.atomic():
        Event.objects.select_for_update().filter(pk=inv.event_id).first()
        _apply_response(inv, response, note)
    return guest_view(token)


def uninvite(*, account, invitation: EventInvitation) -> None:
    _require_manage(account, invitation.event)
    event = invitation.event
    was_accepted = invitation.response == I.ACCEPTED
    _record(event, account, "uninvited", {"who": invitation.display_name})
    invitation.delete()
    if was_accepted:
        _promote_waitlist(event)


def record_attendance(*, account, invitation: EventInvitation, attendance: str) -> EventInvitation:
    """What actually happened, kept apart from who said they'd come (§6.4)."""
    _require_manage(account, invitation.event)
    if attendance not in EventInvitation.Attendance.values:
        raise ValidationPlatformError("Attendance is in person, virtual, absent or not recorded.")
    if invitation.event.starts_at > timezone.now():
        raise ValidationPlatformError("Attendance can be recorded once the event has started.")
    invitation.attendance = attendance
    invitation.save(update_fields=["attendance", "updated_at"])
    _record(invitation.event, account, "attendance", {"who": invitation.display_name, "attendance": attendance})
    return invitation


def set_reminders(*, account, event, minutes) -> Event:
    _require_manage(account, event)
    from apps.platform.notifications import lead

    event.reminder_minutes = lead.clean(minutes)
    event.save(update_fields=["reminder_minutes", "updated_at"])
    return event


def mute_reminders(*, account, event, muted: bool) -> EventInvitation:
    inv = invitation_for(account, event)
    if inv is None:
        raise PermissionDeniedError("You weren't invited to this event.")
    inv.reminders_muted = bool(muted)
    inv.save(update_fields=["reminders_muted", "updated_at"])
    return inv


def reminded_people(event) -> list:
    """Whoever is going: the owner and organisers, and people who said yes or maybe and didn't mute it."""
    people = organisers_of(event) + [i.account for i in event.invitations.select_related("account")
                                     if i.account_id and i.response in (I.ACCEPTED, I.TENTATIVE) and not i.reminders_muted]
    return list({p.id: p for p in people if p is not None}.values())


def send_event_reminders(now=None) -> int:
    """Every minute: each reminder once per person per occurrence, and not if it would come so late (after the server
    was down) that it would be wrong."""
    from apps.platform.notifications import lead

    now = now or timezone.now()
    sent, day = 0, datetime.timedelta(days=1)
    # An all-day event's own reminder comes the morning it starts, and the start itself is a reminder too.
    events = Event.objects.exclude(reminder_minutes=[]).exclude(status__in=[S.CANCELLED, S.ARCHIVED, S.DRAFT]).filter(
        Q(repeat_frequency="", starts_at__gt=now - day, starts_at__lt=now + datetime.timedelta(minutes=lead.FURTHEST) + day)
        | (~Q(repeat_frequency="") & (Q(repeat_until__isnull=True) | Q(repeat_until__gte=now.date() - day))))
    for event in events.select_related("owner").prefetch_related("exceptions"):
        usual = event.reminder_minutes is None
        minutes = lead.times(event.reminder_minutes, dated=event.all_day)
        zone, people = ZoneInfo(event.timezone or "UTC"), None
        for occ in occurrences(event, now - day, now + datetime.timedelta(minutes=max(minutes)) + day):
            for m in minutes:
                due = lead.due_at(occ["start"].astimezone(zone), m, dated=event.all_day)
                # Added after one of the usual times had passed: that one is left out.
                if not lead.comes_now(due, m, now, dated=event.all_day) or (usual and due < event.created_at):
                    continue
                people = reminded_people(event) if people is None else people
                for person in people:
                    _, created = EventReminderLog.objects.get_or_create(event=event, account=person,
                                                                        occurrence_start=occ["original_start"] or occ["start"], minutes=m)
                    if created:
                        _remind(person, event, occ, m)
                        sent += 1
    return sent


def _remind(person, event, occ, m: int) -> None:
    from apps.platform.notifications import lead
    from apps.platform.notifications.services import create_notification

    when = lead.ahead(m, dated=event.all_day)
    create_notification(
        recipient=person, department="D08", family_group=event.family_group,
        title=(f"{when.capitalize()}: {occ['title']}" if event.all_day else f"Starting {when}: {occ['title']}")[:255],
        body=f"At {occ['location']}" if occ["location"] else "", locked_preview="Calendar update",
        source_object_type="Event", source_object_id=str(event.id),
        # An email only for the ones with time to read it.
        channels=EXTERNAL if m >= lead.DAY else ["in_app", "push"],
        metadata={**({"place": occ["location"]} if occ["location"] else {}),
                  **({} if event.all_day else {"starts_at": occ["start"].isoformat()}),
                  **({"through_quiet": True} if m <= lead.THROUGH_QUIET and not event.all_day and person.id == event.owner_id else {})})


# --- conflicts, availability, suggestions -------------------------------------------------------


def _my_commitments(account, family_group, start, end):
    """Events this person is committed to: owner, organiser, or a yes/maybe."""
    ids = set(Event.objects.filter(family_group=family_group, owner=account).values_list("id", flat=True))
    ids |= set(EventOrganiser.objects.filter(account=account, event__family_group=family_group).values_list("event_id", flat=True))
    ids |= set(EventInvitation.objects.filter(account=account, event__family_group=family_group,
                                              response__in=[I.ACCEPTED, I.TENTATIVE]).values_list("event_id", flat=True))
    personal = Calendar.objects.filter(family_group=family_group, owner_type="personal", owner_person=account.person,
                                       is_archived=False)
    ids |= set(Event.objects.filter(calendar__in=personal).values_list("id", flat=True))
    return _expanded(Event.objects.filter(id__in=ids), start, end)


def _expanded(qs, start, end):
    qs = qs.exclude(status__in=[S.CANCELLED, S.ARCHIVED, S.DRAFT]).filter(
        Q(repeat_frequency="", starts_at__lt=end, ends_at__gt=start)
        | (~Q(repeat_frequency="") & Q(starts_at__lt=end) & (Q(repeat_until__isnull=True) | Q(repeat_until__gte=start.date()))))
    out = []
    for event in qs.prefetch_related("exceptions"):
        for occ in occurrences(event, start, end):
            out.append((event, occ))
    return out


def conflicts(*, account, family_group, starts_at, ends_at, exclude_event_id=None) -> list[dict]:
    """Your own overlapping commitments - a warning, never a block (§5.1)."""
    rows = []
    for event, occ in _my_commitments(account, family_group, starts_at, ends_at):
        if exclude_event_id and str(event.id) == str(exclude_event_id):
            continue
        rows.append({"event_id": str(event.id), "title": occ["title"], "starts_at": occ["start"], "ends_at": occ["end"]})
    return rows


def free_busy(*, account, family_group, usernames, start, end) -> list[dict]:
    """Busy blocks only. For someone else, only from their calendars you can
    already see at least busy time on, plus events you organise that they
    said yes or maybe to. Nothing else, and never what the events are."""
    from apps.platform.identity.models import UserAccount

    if (end - start).days > 31:
        raise ValidationPlatformError("Ask for at most 31 days of availability at a time.")
    ctx = _Context(account, family_group)
    if not ctx.member:
        raise PermissionDeniedError("You are not a member of this family group.")
    result = []
    for name in usernames:
        person = UserAccount.objects.filter(username=(name or "").strip()).first()
        if person is None or not has_active_membership(person=person.person, family_group=family_group):
            raise ValidationPlatformError(f"'{name}' isn't a member of this family.")
        if person.id == account.id:
            blocks = [(e, o) for e, o in _my_commitments(account, family_group, start, end)]
            shared = True
        else:
            theirs = Calendar.objects.filter(family_group=family_group, owner_type="personal", owner_person=person.person,
                                             is_archived=False)
            seen = [c for c in theirs if _level(ctx, c) is not None]
            mine = set(Event.objects.filter(family_group=family_group, owner=account).values_list("id", flat=True)) | set(
                EventOrganiser.objects.filter(account=account, role=EventOrganiser.Role.ORGANISER).values_list("event_id", flat=True))
            joint = EventInvitation.objects.filter(account=person, event_id__in=mine, response__in=[I.ACCEPTED, I.TENTATIVE]).values_list("event_id", flat=True)
            qs = Event.objects.filter(Q(calendar__in=seen) | Q(id__in=list(joint)))
            blocks = _expanded(qs, start, end)
            shared = bool(seen)
        result.append({
            "username": person.username, "shared": shared,
            "busy": sorted(({"starts_at": o["start"], "ends_at": o["end"],
                             "kind": "tentative" if (e.is_tentative or e.status in (S.PROPOSED, S.PENDING)) else "busy"}
                            for e, o in blocks), key=lambda b: b["starts_at"]),
        })
    return result


def suggest_times(*, account, family_group, usernames, duration_minutes: int, start_date: datetime.date, days=7,
                  day_start=8, day_end=20, tz="UTC", limit=5) -> dict:
    """First free slots for everyone whose availability you can see (§5.1)."""
    duration = datetime.timedelta(minutes=int(duration_minutes or 60))
    if not datetime.timedelta(minutes=15) <= duration <= datetime.timedelta(hours=12):
        raise ValidationPlatformError("Look for slots of 15 minutes to 12 hours.")
    zone = ZoneInfo(tz or "UTC")
    start = datetime.datetime.combine(start_date, datetime.time(0, 0), tzinfo=zone)
    end = start + datetime.timedelta(days=min(int(days), 14))
    people = free_busy(account=account, family_group=family_group, usernames=list({*usernames, account.username}),
                       start=start, end=end)
    busy = [(b["starts_at"], b["ends_at"]) for p in people if p["shared"] for b in p["busy"]]
    slots, step = [], datetime.timedelta(minutes=30)
    now = timezone.now()
    day = start
    while day < end and len(slots) < limit:
        cursor = day.replace(hour=day_start)
        stop = day.replace(hour=day_end)
        while cursor + duration <= stop and len(slots) < limit:
            if cursor > now and not any(s < cursor + duration and e > cursor for s, e in busy):
                slots.append({"starts_at": cursor, "ends_at": cursor + duration})
                cursor += duration
            else:
                cursor += step
        day += datetime.timedelta(days=1)
    return {"slots": slots, "not_shared": [p["username"] for p in people if not p["shared"]]}


# --- tasks on the calendar, and export ------------------------------------------------------------


def tasks_due(*, account, family_group, start, end) -> list[dict]:
    """Task deadlines shown on the calendar; D09 still owns them (rule 7, D09 §7.4)."""
    from apps.departments.tasks.services import is_doer, visible_tasks
    from apps.departments.tasks.work import CLOSED

    first, last = start.date(), end.date()
    return [{"id": str(t.id), "title": t.title, "due_date": t.due_date,
             "due_time": t.due_time.strftime("%H:%M") if t.due_time else None, "status": t.status, "priority": t.priority,
             "mine": is_doer(t, account)}
            for t in visible_tasks(account=account, family_group=family_group)
            if t.due_date and first <= t.due_date <= last and t.status not in CLOSED]


def _ics_text(value: str) -> str:
    return (value or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def export_ics(*, account, family_group, start, end) -> str:
    """An .ics of what you can see in the range. Busy-only events export as 'Busy'."""
    stamp = timezone.now().strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//FamilyOS//D08//EN", "CALSCALE:GREGORIAN"]
    for event, visibility, edit in list_events(account=account, family_group=family_group, start=start, end=end):
        full = visibility == "full" and edit != "answer"  # a file outlasts the answer, so one only waiting for it stays busy
        uid = f"{event.id}-{getattr(event, 'occurrence_start', None) and event.occurrence_start.strftime('%Y%m%dT%H%M%SZ') or 'single'}"
        lines += ["BEGIN:VEVENT", f"UID:{uid}@familyos", f"DTSTAMP:{stamp}",
                  f"DTSTART:{event.starts_at.astimezone(datetime.timezone.utc):%Y%m%dT%H%M%SZ}",
                  f"DTEND:{event.ends_at.astimezone(datetime.timezone.utc):%Y%m%dT%H%M%SZ}",
                  f"SUMMARY:{_ics_text(event.title if full else 'Busy')}"]
        if full and event.location:
            lines.append(f"LOCATION:{_ics_text(event.location)}")
        if event.status == S.CANCELLED:
            lines.append("STATUS:CANCELLED")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
