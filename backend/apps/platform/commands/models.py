"""Command registry and personal command history.

Discoverability does not grant execution authority.
Natural-language assistance remains assist-only (not implemented as executor).
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.departments import DEPARTMENT_CHOICES
from apps.platform.common.models import SoftArchiveModel, TimeStampedModel, UUIDPrimaryKeyModel


class CommandDefinition(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    code = models.CharField(max_length=128, unique=True)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    department = models.CharField(max_length=8, choices=DEPARTMENT_CHOICES, db_index=True)
    required_permissions = models.JSONField(default=list, blank=True)
    prerequisites = models.JSONField(default=list, blank=True)
    risk_classification = models.CharField(
        max_length=32,
        choices=[
            ("low", "Low"),
            ("medium", "Medium"),
            ("high", "High"),
            ("critical", "Critical"),
        ],
        default="low",
    )
    target_record_types = models.JSONField(default=list, blank=True)
    operation_interface = models.CharField(
        max_length=64,
        default="api",
        help_text="How the command is executed (api, navigation, external).",
    )
    requires_confirmation = models.BooleanField(default=True)
    requires_approval = models.BooleanField(default=False)
    metadata = models.JSONField(default=dict, blank=True)
    is_enabled = models.BooleanField(default=True)

    class Meta:
        ordering = ["department", "title"]

    def __str__(self) -> str:
        return self.code


class CommandShortcut(UUIDPrimaryKeyModel, TimeStampedModel):
    account = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="command_shortcuts",
    )
    command = models.ForeignKey(
        CommandDefinition, on_delete=models.CASCADE, related_name="shortcuts"
    )
    shortcut = models.CharField(max_length=64)
    alias = models.CharField(max_length=64, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["account", "shortcut"],
                name="uniq_account_shortcut",
            )
        ]


class CommandHistoryEntry(UUIDPrimaryKeyModel, TimeStampedModel):
    """Personal command usage history, not a substitute for audit/activity."""

    class Phase(models.TextChoices):
        SEARCHED = "searched", "Searched"
        DISCOVERED = "discovered", "Discovered"
        SELECTED = "selected", "Selected"
        ATTEMPTED = "attempted", "Attempted"
        AUTHORISED = "authorised", "Authorised"
        EXECUTED = "executed", "Executed"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    account = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="command_history",
    )
    command = models.ForeignKey(
        CommandDefinition,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="history_entries",
    )
    phase = models.CharField(max_length=32, choices=Phase.choices)
    query = models.CharField(max_length=255, blank=True)
    context = models.JSONField(default=dict, blank=True)
    success = models.BooleanField(null=True, blank=True)
    detail = models.TextField(blank=True)
