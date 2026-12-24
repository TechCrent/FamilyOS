"""Pins and recently opened.

Both are private to the person and hold only a reference (kind + id), never a title or any content: what
shows is worked out when they're read, from what the person may see at that moment. A pin to something
they've lost access to simply stops showing."""

from django.conf import settings
from django.db import models

from apps.platform.common.models import UUIDPrimaryKeyModel


class Pin(UUIDPrimaryKeyModel):
    class Kind(models.TextChoices):
        AREA = "area", "Area"
        RECORD = "record", "Record"
        COMMAND = "command", "Favourite command"

    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="pins")
    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=8, choices=Kind.choices)
    # An area key ("finance"), a record type ("Property"), or "" for a command.
    object_type = models.CharField(max_length=64, blank=True)
    # The record's id, the area key again, or the command code.
    object_id = models.CharField(max_length=128)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(fields=["account", "family_group", "kind", "object_type", "object_id"], name="uniq_pin")
        ]


class RecentItem(UUIDPrimaryKeyModel):
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="recent_items")
    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    object_type = models.CharField(max_length=64)
    object_id = models.CharField(max_length=128)
    opened_at = models.DateTimeField(db_index=True)

    class Meta:
        ordering = ["-opened_at"]
        constraints = [
            models.UniqueConstraint(fields=["account", "family_group", "object_type", "object_id"], name="uniq_recent")
        ]
