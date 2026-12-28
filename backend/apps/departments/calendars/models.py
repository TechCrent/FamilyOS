"""D08 Calendar and Events, Phase 1 foundation (spec §3, §4.1-4.4, §5, §13, §24).

A calendar has an owner (who is administratively responsible for it) and,
separately, access grants (who may see or change what is on it), §3.3.
Calendar-level and event-level permissions are independent (§13.2): an event's
organisers can manage it without holding any right over the calendar, and an
event can hide its details from people who may otherwise see the calendar
(§13.1), who then see only that the time is busy.

Recurrence, conflict detection, invitations, venues and integrations belong to
later phases (§24).
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.models import SoftArchiveModel, TimeStampedModel, UUIDPrimaryKeyModel


class Calendar(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    class Category(models.TextChoices):  # §3.1
        PERSONAL = "personal", "Personal"
        HOUSEHOLD = "household", "Household"
        FAMILY = "family", "Family"
        BRANCH = "branch", "Branch"
        DEPARTMENTAL = "departmental", "Departmental"
        BUSINESS = "business", "Business"
        PROPERTY = "property", "Property"
        PROJECT = "project", "Project or initiative"
        CUSTOM = "custom", "Custom"

    class OwnerType(models.TextChoices):  # §3.3
        PERSONAL = "personal", "An individual"
        FAMILY = "family", "The family group"
        BUSINESS = "business", "A business"
        PROPERTY = "property", "A property"
        LEGAL_ENTITY = "legal_entity", "A legal entity"

    class Visibility(models.TextChoices):
        # Private by default (§13.1). "family" is an explicit choice by whoever
        # manages the calendar to let every active family member see it.
        PRIVATE = "private", "Only people it is shared with"
        FAMILY = "family", "Every active family member"

    family_group = models.ForeignKey(
        "families.FamilyGroup", on_delete=models.CASCADE, related_name="calendars"
    )
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=16, choices=Category.choices)
    colour = models.CharField(max_length=16, blank=True)
    timezone = models.CharField(max_length=64, default="UTC")
    visibility = models.CharField(
        max_length=16, choices=Visibility.choices, default=Visibility.PRIVATE
    )
    owner_type = models.CharField(max_length=16, choices=OwnerType.choices)
    owner_person = models.ForeignKey(
        "identity.Person",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="owned_calendars",
    )
    owner_object_id = models.CharField(max_length=64, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="calendars_created"
    )

    class Meta:
        ordering = ["name"]
        indexes = [models.Index(fields=["family_group", "owner_type"])]

    def __str__(self) -> str:
        return self.name


class CalendarAccess(UUIDPrimaryKeyModel, TimeStampedModel):
    """An explicit grant on one calendar to one account."""

    class Level(models.TextChoices):
        BUSY = "busy", "See when time is busy"
        VIEW = "view", "See events"
        EDIT = "edit", "Add and change events"
        MANAGE = "manage", "Manage calendar and sharing"

    calendar = models.ForeignKey(Calendar, on_delete=models.CASCADE, related_name="access_grants")
    account = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="calendar_access"
    )
    level = models.CharField(max_length=8, choices=Level.choices, default=Level.VIEW)
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="calendar_access_granted"
    )
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["calendar", "account"], name="uniq_calendar_access")
        ]


class Event(UUIDPrimaryKeyModel, TimeStampedModel):
    class EventType(models.TextChoices):  # §4.1
        APPOINTMENT = "appointment", "Appointment"
        MEETING = "meeting", "Meeting"
        CEREMONY = "ceremony", "Ceremony"
        CELEBRATION = "celebration", "Celebration"
        CONFERENCE = "conference", "Conference"
        GATHERING = "gathering", "Family gathering"
        BUSINESS = "business", "Business event"
        OFFICIAL = "official_function", "Official function"
        EDUCATIONAL = "educational", "Educational event"
        VIRTUAL = "virtual", "Virtual meeting"
        PROGRAMME = "programme", "Multi-day programme"
        OTHER = "other", "Other"

    class Status(models.TextChoices):  # §4.2
        DRAFT = "draft", "Draft"
        PROPOSED = "proposed", "Proposed"
        PENDING = "pending", "Pending"
        CONFIRMED = "confirmed", "Confirmed"
        RESCHEDULED = "rescheduled", "Rescheduled"
        CANCELLED = "cancelled", "Cancelled"
        COMPLETED = "completed", "Completed"
        ARCHIVED = "archived", "Archived"

    family_group = models.ForeignKey(
        "families.FamilyGroup", on_delete=models.CASCADE, related_name="events"
    )
    calendar = models.ForeignKey(Calendar, on_delete=models.PROTECT, related_name="events")
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    location = models.CharField(max_length=500, blank=True)
    event_type = models.CharField(max_length=24, choices=EventType.choices, default=EventType.OTHER)
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.CONFIRMED, db_index=True
    )
    status_before_archive = models.CharField(max_length=16, blank=True)

    # Scheduling (§5). Times are stored in UTC; `timezone` is the event's own
    # local zone so it keeps its intended local time for everyone.
    starts_at = models.DateTimeField(db_index=True)
    ends_at = models.DateTimeField(db_index=True)
    all_day = models.BooleanField(default=False)
    timezone = models.CharField(max_length=64, default="UTC")
    is_tentative = models.BooleanField(default=False)

    details_private = models.BooleanField(
        default=False,
        help_text="People who can see the calendar but not manage this event see only 'busy'.",
    )
    is_official = models.BooleanField(
        default=False,
        help_text="An official family event: confirming it needs d08.events.publish (§4.3, §13.4).",
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="events_owned"
    )
    # Phase 2: repetition (§4.5), reminders (§14.1), capacity (§6.3).
    repeat_frequency = models.CharField(max_length=8, blank=True, help_text="daily, weekly, monthly or yearly; blank = once")
    repeat_interval = models.PositiveSmallIntegerField(default=1)
    repeat_weekdays = models.JSONField(default=list, blank=True, help_text="Weekly only: 0=Mon .. 6=Sun")
    repeat_until = models.DateField(null=True, blank=True)
    repeat_count = models.PositiveSmallIntegerField(null=True, blank=True)
    split_from = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="continuations",
                                   help_text="'This and future' edits start a new series from here.")
    reminder_minutes = models.JSONField(null=True, blank=True, default=None, help_text="Minutes before the start, e.g. [1440, 60]. "
                                        "Null: the usual times (notifications/lead.py). []: none.")
    capacity = models.PositiveIntegerField(null=True, blank=True)

    @property
    def repeats(self) -> bool:
        return bool(self.repeat_frequency)

    class Meta:
        ordering = ["starts_at"]
        indexes = [models.Index(fields=["calendar", "starts_at"])]

    def __str__(self) -> str:
        return self.title


class EventOrganiser(UUIDPrimaryKeyModel, TimeStampedModel):
    """Additional organisers and contributors (§4.4). Being invited to an event
    (Phase 3) will never by itself grant editing (§22 rule 1)."""

    class Role(models.TextChoices):
        ORGANISER = "organiser", "Organiser (may change the event)"
        CONTRIBUTOR = "contributor", "Contributor (may change description and location)"

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="organisers")
    account = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="events_organising"
    )
    role = models.CharField(max_length=16, choices=Role.choices, default=Role.ORGANISER)
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="event_organisers_added"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["event", "account"], name="uniq_event_organiser")
        ]


class EventChange(UUIDPrimaryKeyModel, TimeStampedModel):
    """Event history (§4.2, §13.5): every change with its before and after
    values, including previous scheduling information."""

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="history")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    action = models.CharField(max_length=32)
    changes = models.JSONField(default=dict, blank=True)
    reason = models.TextField(blank=True)

    class Meta:
        ordering = ["created_at"]



class EventOccurrence(UUIDPrimaryKeyModel, TimeStampedModel):
    """An exception to a repeating event (§4.5): one occurrence skipped or
    changed, or an extra one added. Identified by the time it was originally
    due (`original_start`); extras have none."""

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="exceptions")
    original_start = models.DateTimeField(null=True, blank=True)
    cancelled = models.BooleanField(default=False)
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    title = models.CharField(max_length=255, blank=True)
    location = models.CharField(max_length=500, blank=True)
    note = models.CharField(max_length=255, blank=True)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["event", "original_start"], name="uniq_occurrence_exception")]


class EventInvitation(UUIDPrimaryKeyModel, TimeStampedModel):
    """An invitation (§6). Being invited lets you see the event, never change
    it (rule 1). External guests have no account: they answer through a
    single-use-per-invitation link whose token is stored only as a hash."""

    class Response(models.TextChoices):
        PENDING = "pending", "Awaiting response"
        ACCEPTED = "accepted", "Accepted"
        TENTATIVE = "tentative", "Maybe"
        DECLINED = "declined", "Declined"
        WAITLISTED = "waitlisted", "On the waiting list"

    class Attendance(models.TextChoices):
        UNKNOWN = "", "Not recorded"
        IN_PERSON = "in_person", "Attended in person"
        VIRTUAL = "virtual", "Attended virtually"
        ABSENT = "absent", "Did not attend"

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="invitations")
    account = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name="event_invitations")
    guest_name = models.CharField(max_length=255, blank=True)
    guest_email = models.EmailField(blank=True)
    token_hash = models.CharField(max_length=64, blank=True, db_index=True)
    response = models.CharField(max_length=16, choices=Response.choices, default=Response.PENDING)
    note = models.CharField(max_length=500, blank=True)
    responded_at = models.DateTimeField(null=True, blank=True)
    attendance = models.CharField(max_length=16, choices=Attendance.choices, blank=True, default="")
    reminders_muted = models.BooleanField(default=False)
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(fields=["event", "account"], condition=models.Q(account__isnull=False), name="uniq_member_invitation"),
        ]

    @property
    def display_name(self) -> str:
        return self.account.username if self.account_id else f"{self.guest_name} (guest)"


class EventReminderLog(UUIDPrimaryKeyModel, TimeStampedModel):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="reminder_log")
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    occurrence_start = models.DateTimeField()
    minutes = models.PositiveIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["event", "account", "occurrence_start", "minutes"], name="uniq_event_reminder")]


from .feed_models import CalendarFeed  # noqa: E402,F401  (calendar links for other apps)

from .google_models import GoogleAuthState, GoogleCalendarLink, GoogleEventMap  # noqa: E402,F401  (optional Google Calendar link)
