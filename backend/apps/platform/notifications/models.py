"""Shared notification architecture.

Recipient policy details for unresolved cases are deferred.
Escalation intelligence (Batch 9) is deferred; only foundations exist.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.platform.common.departments import DEPARTMENT_CHOICES
from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel


class NotificationPreference(UUIDPrimaryKeyModel, TimeStampedModel):
    account = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notification_preferences",
    )
    quiet_hours_enabled = models.BooleanField(default=False)
    quiet_hours_start = models.TimeField(null=True, blank=True)
    quiet_hours_end = models.TimeField(null=True, blank=True)
    timezone = models.CharField(max_length=64, default="UTC")
    channels_enabled = models.JSONField(
        default=dict,
        blank=True,
        help_text='e.g. {"in_app": true, "email": true, "push": false, "sms": false}',
    )
    digest_enabled = models.BooleanField(default=False)
    digest_hour_utc = models.PositiveSmallIntegerField(default=8)
    # Phone notices show their details on the lock screen. Off: only the notice's safe line.
    lock_screen_details = models.BooleanField(default=False)
    # A phone notice about a message names who sent it, never what it says.
    show_sender = models.BooleanField(default=True)
    # Emergency quiet-hour bypass policy deferred.
    metadata = models.JSONField(default=dict, blank=True)


class Notification(UUIDPrimaryKeyModel, TimeStampedModel):
    class Priority(models.TextChoices):
        LOW = "low", "Low"
        NORMAL = "normal", "Normal"
        HIGH = "high", "High"
        URGENT = "urgent", "Urgent"

    class Tag(models.TextChoices):
        """What a notification is about, for filtering."""

        FAMILY = "family", "Family"
        PRIVATE = "private", "Private"
        APPROVALS = "approvals", "Approvals"
        EMERGENCIES = "emergencies", "Emergencies"
        VOTES = "votes", "Votes"
        SECURITY = "security", "Security"
        MENTIONS = "mentions", "Mentions"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        DELIVERED = "delivered", "Delivered"
        READ = "read", "Read"
        ACKNOWLEDGED = "acknowledged", "Acknowledged"
        DISMISSED = "dismissed", "Dismissed"
        FAILED = "failed", "Failed"
        # Every requested channel was switched off by the recipient's preferences.
        NOT_DELIVERED = "not_delivered", "Not delivered"
        # Older than 90 days: kept for the record, out of the inbox (Batch 9.7).
        ARCHIVED = "archived", "Archived"

    family_group = models.ForeignKey(
        "families.FamilyGroup",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    department = models.CharField(max_length=8, choices=DEPARTMENT_CHOICES, db_index=True)
    title = models.CharField(max_length=255)
    body = models.TextField(blank=True)
    # Masked preview for locked-device surfaces.
    locked_preview = models.CharField(max_length=255, blank=True)
    priority = models.CharField(
        max_length=16, choices=Priority.choices, default=Priority.NORMAL, db_index=True
    )
    status = models.CharField(
        max_length=32, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    requires_acknowledgement = models.BooleanField(default=False)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)
    scheduled_for = models.DateTimeField(null=True, blank=True, db_index=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    source_object_type = models.CharField(max_length=128, blank=True)
    source_object_id = models.CharField(max_length=64, blank=True)
    activity_event = models.ForeignKey(
        "activity.ActivityEvent",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="notifications",
    )
    channels = models.JSONField(default=list, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    tag = models.CharField(max_length=16, choices=Tag.choices, default=Tag.PRIVATE, db_index=True)

    class App(models.TextChoices):
        """Which app a notification belongs to (console Family and Circle modes): the family's own,
        or Family Circle (sent to a Circle account, or about one)."""

        FAMILY = "family", "Family"
        CIRCLE = "circle", "Family Circle"

    app = models.CharField(max_length=8, choices=App.choices, default=App.FAMILY, db_index=True)
    # Snoozed: out of the inbox and the unread count until then, when it comes back unread (Batch 15, G1).
    snoozed_until = models.DateTimeField(null=True, blank=True, db_index=True)

    # Waiting to be read: delivered or still pending.
    UNREAD = ("pending", "delivered")

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["recipient", "status"]),
            models.Index(fields=["recipient", "priority"]),
        ]


class NotificationMute(UUIDPrimaryKeyModel, TimeStampedModel):
    """A person's choice to stop being alerted about one record or one area (Batch 15, G1).

    Muted notices still arrive in the inbox, already read, and are never pushed or emailed. Welfare
    emergencies and security alerts ignore mutes and can't be muted.
    """

    class Scope(models.TextChoices):
        RECORD = "record", "This record"
        AREA = "area", "This area"

    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notification_mutes")
    scope = models.CharField(max_length=8, choices=Scope.choices)
    department = models.CharField(max_length=8, choices=DEPARTMENT_CHOICES)
    source_object_type = models.CharField(max_length=128, blank=True)
    source_object_id = models.CharField(max_length=64, blank=True)
    # What the person saw when they muted it, to list it back to them.
    label = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["account", "scope", "department", "source_object_type", "source_object_id"],
                name="uniq_notification_mute",
            ),
        ]


class NotificationDelivery(UUIDPrimaryKeyModel, TimeStampedModel):
    notification = models.ForeignKey(
        Notification, on_delete=models.CASCADE, related_name="deliveries"
    )
    channel = models.CharField(max_length=32)
    status = models.CharField(max_length=32, default="pending")
    attempted_at = models.DateTimeField(default=timezone.now)
    error = models.TextField(blank=True)
    provider_response = models.JSONField(default=dict, blank=True)


class EscalationRule(UUIDPrimaryKeyModel, TimeStampedModel):
    """Foundation only, intelligent escalation policy deferred (Batch 9)."""

    family_group = models.ForeignKey(
        "families.FamilyGroup",
        on_delete=models.CASCADE,
        related_name="escalation_rules",
    )
    name = models.CharField(max_length=255)
    department = models.CharField(max_length=8, choices=DEPARTMENT_CHOICES, blank=True)
    is_active = models.BooleanField(default=False)
    # Exact recipient/escalation semantics deferred.
    definition = models.JSONField(default=dict, blank=True)
    notes = models.TextField(
        blank=True,
        default="Deferred: Batch 9 intelligent alerts and escalation policy.",
    )


class ContactMethod(UUIDPrimaryKeyModel, TimeStampedModel):
    """Where a person can be reached outside the platform (round 1).

    An email address is used only once verified with a code sent to it; a push
    token is registered from a signed-in device. Nothing sensitive is sent to
    either: external messages carry only a notification's locked preview.
    """

    class Kind(models.TextChoices):
        EMAIL = "email", "Email"
        PUSH = "push", "Push (mobile app)"

    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="contact_methods")
    kind = models.CharField(max_length=8, choices=Kind.choices)
    address = models.CharField(max_length=320, help_text="Email address, or the device's push token.")
    label = models.CharField(max_length=120, blank=True)
    # Which app a push token belongs to: FamilyAI's own notices go to FamilyAI when it's on a phone.
    app = models.CharField(max_length=12, choices=[("main", "Family or Circle app"), ("familyai", "FamilyAI"), ("web", "Web version")], default="main")
    # The phone that registered a push token: once it's signed out or removed, nothing more is sent to it.
    device = models.ForeignKey("authn.RegisteredDevice", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # Which set of Android notice kinds this app has made (channels.py). 0: a version from before 0.18.0.
    channel_set = models.PositiveSmallIntegerField(default=0)
    verified_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    code_hash = models.CharField(max_length=64, blank=True)
    code_expires_at = models.DateTimeField(null=True, blank=True)
    code_attempts = models.PositiveSmallIntegerField(default=0)
    last_used_at = models.DateTimeField(null=True, blank=True)
    disabled_reason = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["kind", "-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["account", "kind", "address"], name="uniq_contact_per_account"),
        ]

    @property
    def usable(self) -> bool:
        return self.is_active and self.verified_at is not None

class RingChoice(UUIDPrimaryKeyModel, TimeStampedModel):
    """The person wants their phone to ring like an alarm when this event starts or this task is due.
    FamilyAI's own reminders keep theirs on the reminder (`ring`)."""

    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ring_choices")
    source_object_type = models.CharField(max_length=64)  # Event or Task
    source_object_id = models.UUIDField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["account", "source_object_type", "source_object_id"], name="uniq_ring_choice")]