"""D19 Analytics and Reporting (spec §27).

Phase 1: data-source registration, controlled departmental ingestion, the
analytical dataset foundation, provenance, basic dashboards (through D01's
dashboards) and standard visualisations.

Phase 2: private report definitions, immutable runs, templates, KPI
definitions and export. A report stores source codes, not another person's
rows. Running it recomputes each source for the owner.

Analytical results are derived, never authoritative (§2.3, rule 1). Every
dataset is computed for one viewer from the departments' own permission-
aware functions, so an aggregate can only count what that viewer may see
(§2.2, rule 3). Runs keep provenance and freshness (§10.3, rule 18).
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel


class DataSource(UUIDPrimaryKeyModel, TimeStampedModel):
    """A registered analytical source and its current definition version.
    Definitions live in code (apps/departments/analytics/sources.py); this row records
    them so runs can cite the exact version used (rule 8)."""

    code = models.CharField(max_length=128, unique=True)
    department = models.CharField(max_length=8)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    method = models.TextField(blank=True, help_text="How the figure is calculated, in plain words.")
    unit = models.CharField(max_length=32, blank=True)
    version = models.PositiveIntegerField(default=1)
    chart = models.CharField(max_length=16, default="bar")
    min_group_size = models.PositiveSmallIntegerField(default=0, help_text="Hide breakdowns smaller than this (0 = none).")
    sensitive = models.BooleanField(default=False)

    class Meta:
        ordering = ["department", "code"]


class SourceSetting(UUIDPrimaryKeyModel, TimeStampedModel):
    """Per-family switch, set by analytics administrators (d19.analytics.administer).
    Switching a source on gives nobody access to data they couldn't already see."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="analytics_settings")
    source = models.ForeignKey(DataSource, on_delete=models.CASCADE, related_name="settings")
    enabled = models.BooleanField(default=True)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["family_group", "source"], name="uniq_analytics_setting")]


class DatasetRun(UUIDPrimaryKeyModel):
    """One computation of a dataset for one viewer: provenance and freshness
    (§2.3, §10.3). The rows are that viewer's own permitted aggregate."""

    class Status(models.TextChoices):
        OK = "ok", "Complete"
        PARTIAL = "partial", "Incomplete"
        FAILED = "failed", "Failed"

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    source = models.ForeignKey(DataSource, on_delete=models.CASCADE, related_name="runs")
    definition_version = models.PositiveIntegerField()
    status = models.CharField(max_length=8, choices=Status.choices)
    records_considered = models.PositiveIntegerField(default=0)
    rows = models.JSONField(default=list, blank=True)
    suppressed_groups = models.PositiveSmallIntegerField(default=0)
    duration_ms = models.FloatField(default=0)
    error = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]


class ReportDefinition(UUIDPrimaryKeyModel, TimeStampedModel):
    """Private to the owner. Holds source codes only, so another member
    cannot open it and see the owner's rows. They create their own report
    and it recomputes for them (§2.2)."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    source_codes = models.JSONField(blank=True, default=list)

    class Meta:
        ordering = ["-created_at"]


class ReportRun(UUIDPrimaryKeyModel):
    """One immutable computation for one owner. The snapshot keeps the title,
    source codes and each source's definition version, so editing or deleting
    the definition does not rewrite history (rule 8)."""

    class Status(models.TextChoices):
        OK = "ok", "Complete"
        PARTIAL = "partial", "Incomplete"
        FAILED = "failed", "Failed"

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    definition = models.ForeignKey(
        ReportDefinition, null=True, blank=True, on_delete=models.SET_NULL, related_name="runs",
    )
    status = models.CharField(max_length=8, choices=Status.choices)
    snapshot = models.JSONField(blank=True, default=dict)
    results = models.JSONField(blank=True, default=list)

    class Meta:
        ordering = ["-created_at"]


class KpiDefinition(UUIDPrimaryKeyModel, TimeStampedModel):
    """A private target against one source. Evaluating it is informational:
    missing the target creates nothing in any other department (§6.2, rule 10)."""

    class Direction(models.TextChoices):
        AT_LEAST = "at_least", "At least"
        AT_MOST = "at_most", "At most"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    title = models.CharField(max_length=255)
    source_code = models.CharField(max_length=128)
    target = models.DecimalField(max_digits=14, decimal_places=4)
    direction = models.CharField(max_length=16, choices=Direction.choices)
    unit = models.CharField(max_length=32, blank=True)

    class Meta:
        ordering = ["-created_at"]


class Scenario(UUIDPrimaryKeyModel, TimeStampedModel):
    """A private what-if plan for one finance book (D19 Phase 4). Only its owner ever sees it. It changes nothing."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    book_id = models.UUIDField()
    title = models.CharField(max_length=160)
    months = models.PositiveSmallIntegerField(default=12)
    monthly_in_change = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    monthly_out_change = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    # [{"month": 1..months, "amount": signed, "label": str}]: one-off money in (+) or out (-).
    one_offs = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-updated_at"]


class ReportSubscription(UUIDPrimaryKeyModel, TimeStampedModel):
    """A report the person picked for their monthly summary on the 1st (D19 Phase 5)."""

    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    definition = models.ForeignKey(ReportDefinition, on_delete=models.CASCADE, related_name="subscriptions")
    last_sent_month = models.DateField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["account", "definition"], name="uniq_report_subscription")]
