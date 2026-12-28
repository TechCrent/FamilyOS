"""The optional two-way link between a person's family calendar and a calendar in their own Google account.

Off unless the server has a Google client set up (GOOGLE_CALENDAR_CLIENT_ID / _SECRET) and the person chose it. Google
gives us one long-lived refresh token; it is kept encrypted (apps.platform.common.crypto) and never leaves the server.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel

REFRESH_PURPOSE = "calendars.google_refresh"
VERIFIER_PURPOSE = "calendars.google_pkce"


class GoogleCalendarLink(UUIDPrimaryKeyModel, TimeStampedModel):
    class Status(models.TextChoices):
        ACTIVE = "active", "Connected"
        NEEDS_RECONNECT = "needs_reconnect", "Needs connecting again"
        STOPPED = "stopped", "Stopped"

    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="google_calendar_links")
    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE, db_index=True)
    refresh_token_encrypted = models.TextField(blank=True)
    google_calendar_id = models.CharField(max_length=256, blank=True)
    default_calendar = models.ForeignKey("calendars.Calendar", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    sync_token = models.CharField(max_length=512, blank=True)
    connected_at = models.DateTimeField(null=True, blank=True)
    last_synced_at = models.DateTimeField(null=True, blank=True)
    next_sync_at = models.DateTimeField(null=True, blank=True, db_index=True)
    failures = models.PositiveSmallIntegerField(default=0)
    last_error = models.CharField(max_length=32, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["account", "family_group"], name="uniq_google_link_per_person")]


class GoogleAuthState(UUIDPrimaryKeyModel, TimeStampedModel):
    """One go at connecting. `state` goes to Google and back through the browser; `claim` stays in the app that started it.
    Only the app holding the claim, in the session that started it, can turn the result into a connection."""

    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    session = models.ForeignKey("authn.AuthSession", on_delete=models.CASCADE, related_name="+")
    state_hash = models.CharField(max_length=64, unique=True)
    claim_hash = models.CharField(max_length=64, unique=True)
    verifier_encrypted = models.TextField(blank=True)
    redirect_uri = models.CharField(max_length=300)
    expires_at = models.DateTimeField(db_index=True)
    used_at = models.DateTimeField(null=True, blank=True)  # Google came back with this state (once only)
    result = models.CharField(max_length=8, blank=True)  # "ok" or "failed"
    pending_refresh_encrypted = models.TextField(blank=True)
    pending_until = models.DateTimeField(null=True, blank=True)
    claimed_at = models.DateTimeField(null=True, blank=True)


class GoogleEventMap(UUIDPrimaryKeyModel, TimeStampedModel):
    """Which Google event is the copy of which family event, and what was last sent, so nothing loops."""

    class Source(models.TextChoices):
        FAMILY = "family", "Made from a family event"
        GOOGLE = "google", "Made from a Google event"

    link = models.ForeignKey(GoogleCalendarLink, on_delete=models.CASCADE, related_name="maps")
    event = models.ForeignKey("calendars.Event", on_delete=models.CASCADE, related_name="+")
    key = models.CharField(max_length=40, default="main")  # "main", or the id of one changed or added repeat
    google_event_id = models.CharField(max_length=128)
    source = models.CharField(max_length=8, choices=Source.choices, default=Source.FAMILY)
    full = models.BooleanField(default=True)  # false: a "Busy" copy, never written back
    sent_hash = models.CharField(max_length=64, blank=True)
    sent_fields_hash = models.CharField(max_length=64, blank=True)
    google_etag = models.CharField(max_length=128, blank=True)
    google_deleted = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["link", "google_event_id"], name="uniq_google_map_id"),
            models.UniqueConstraint(fields=["link", "event", "key"], name="uniq_google_map_event"),
        ]
