"""The private calendar links a person gives to other calendar apps (Google Calendar, Apple Calendar, ...).

Only a hash of each link's secret is kept; the secret itself is shown once, when the link is made. What a link
shows is worked out for the person on every fetch (feed_build.py), so nothing here ever holds an event.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel


class CalendarFeed(UUIDPrimaryKeyModel, TimeStampedModel):
    class Details(models.TextChoices):
        FULL = "full", "Full details"
        BUSY = "busy", "Busy only"

    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="calendar_feeds")
    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    name = models.CharField(max_length=60)
    secret_hash = models.CharField(max_length=64, unique=True)
    details = models.CharField(max_length=8, choices=Details.choices, default=Details.FULL)
    include_tasks = models.BooleanField(default=False)
    include_reminders = models.BooleanField(default=False)
    include_birthdays = models.BooleanField(default=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    stopped_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self) -> str:
        return self.name
