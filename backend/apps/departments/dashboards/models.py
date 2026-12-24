"""D01 Personal Command Dashboard foundations.

Widgets present departmental data; they are not authoritative sources.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.departments import DEPARTMENT_CHOICES
from apps.platform.common.models import SoftArchiveModel, TimeStampedModel, UUIDPrimaryKeyModel


class WidgetDefinition(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    code = models.CharField(max_length=128, unique=True)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    department = models.CharField(max_length=8, choices=DEPARTMENT_CHOICES, db_index=True)
    data_source = models.CharField(
        max_length=255,
        help_text="Registered departmental data source key; not a local authoritative store.",
    )
    required_permissions = models.JSONField(default=list, blank=True)
    default_width = models.PositiveSmallIntegerField(default=4)
    default_height = models.PositiveSmallIntegerField(default=2)
    min_width = models.PositiveSmallIntegerField(default=2)
    min_height = models.PositiveSmallIntegerField(default=1)
    max_width = models.PositiveSmallIntegerField(default=12)
    max_height = models.PositiveSmallIntegerField(default=6)
    config_schema = models.JSONField(default=dict, blank=True)
    is_system = models.BooleanField(default=True)
    is_enabled = models.BooleanField(default=True)

    class Meta:
        ordering = ["department", "title"]

    def __str__(self) -> str:
        return self.code


class DashboardTemplate(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    code = models.CharField(max_length=64, unique=True)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    family_group = models.ForeignKey(
        "families.FamilyGroup",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="dashboard_templates",
        help_text="Null for system templates; set for family-approved templates.",
    )
    layout = models.JSONField(default=dict, blank=True)
    is_system = models.BooleanField(default=True)


class Dashboard(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="dashboards",
    )
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    is_default = models.BooleanField(default=False)
    # Private to its creator unless shared (Batch 15, G4: DashboardShare). Viewers read; only the owner edits.
    layout = models.JSONField(default=dict, blank=True)
    template = models.ForeignKey(
        DashboardTemplate,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="dashboards",
    )
    family_context = models.ForeignKey(
        "families.FamilyGroup",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="context_dashboards",
    )

    class Meta:
        ordering = ["title"]
        indexes = [
            models.Index(fields=["owner", "is_default"]),
        ]


class DashboardShare(UUIDPrimaryKeyModel):
    """A board shared with one family member (Batch 15, G4). They see it read-only, with figures worked out from
    their own access, never the owner's."""

    dashboard = models.ForeignKey(Dashboard, on_delete=models.CASCADE, related_name="shares")
    account = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="shared_dashboards"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [models.UniqueConstraint(fields=["dashboard", "account"], name="uniq_dashboard_share")]


class DashboardSection(UUIDPrimaryKeyModel, TimeStampedModel):
    dashboard = models.ForeignKey(
        Dashboard, on_delete=models.CASCADE, related_name="sections"
    )
    title = models.CharField(max_length=255, blank=True)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "created_at"]


class DashboardWidget(UUIDPrimaryKeyModel, TimeStampedModel):
    dashboard = models.ForeignKey(
        Dashboard, on_delete=models.CASCADE, related_name="widgets"
    )
    section = models.ForeignKey(
        DashboardSection,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="widgets",
    )
    widget = models.ForeignKey(
        WidgetDefinition, on_delete=models.PROTECT, related_name="placements"
    )
    title_override = models.CharField(max_length=255, blank=True)
    position_x = models.PositiveSmallIntegerField(default=0)
    position_y = models.PositiveSmallIntegerField(default=0)
    width = models.PositiveSmallIntegerField(default=4)
    height = models.PositiveSmallIntegerField(default=2)
    config = models.JSONField(default=dict, blank=True)
    is_visible = models.BooleanField(default=True)

    class Meta:
        ordering = ["position_y", "position_x"]


class FamilyOverviewSnapshot(UUIDPrimaryKeyModel, TimeStampedModel):
    """Derived hierarchical overview summary, not authoritative departmental data."""

    family_group = models.ForeignKey(
        "families.FamilyGroup",
        on_delete=models.CASCADE,
        related_name="overview_snapshots",
    )
    generated_for = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="family_overview_snapshots",
    )
    hierarchy = models.JSONField(default=dict, blank=True)
    department_summaries = models.JSONField(default=dict, blank=True)
    generated_at = models.DateTimeField(auto_now_add=True)


class SuggestionDismissal(UUIDPrimaryKeyModel):
    """Batch 14: a Home suggestion this person dismissed. The key names the record and its state
    (e.g. a task and its due date), so the same suggestion comes back only if that changes."""

    created_at = models.DateTimeField(auto_now_add=True)
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    key = models.CharField(max_length=200)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["account", "family_group", "key"], name="uniq_suggestion_dismissal")]
