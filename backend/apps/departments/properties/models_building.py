"""Building work: a project, its stages, the costs agreed for each, and what has been paid of them (building.py)."""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel

USER = settings.AUTH_USER_MODEL


class BuildProject(UUIDPrimaryKeyModel, TimeStampedModel):
    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        GOING = "going", "Being built"
        STOPPED = "stopped", "Stopped"
        DONE = "done", "Finished"

    property = models.ForeignKey("properties.Property", on_delete=models.CASCADE, related_name="building_projects")
    component = models.ForeignKey("properties.PropertyComponent", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    name = models.CharField(max_length=255)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PLANNED)
    currency = models.CharField(max_length=3)
    limit = models.DecimalField(max_digits=16, decimal_places=2, help_text="Family property: a cost that takes a contractor past this in one stage needs one other adult.")
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    # Linked so it is seen beside the work, and never counted a second time.
    investment_id = models.UUIDField(null=True, blank=True)
    loan_id = models.UUIDField(null=True, blank=True)
    created_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    history = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-created_at"]


class BuildStage(UUIDPrimaryKeyModel, TimeStampedModel):
    class Status(models.TextChoices):
        WAITING = "waiting", "Not started"
        GOING = "going", "Under way"
        DONE = "done", "Finished"

    project = models.ForeignKey(BuildProject, on_delete=models.CASCADE, related_name="stages")
    name = models.CharField(max_length=255)
    position = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.WAITING)
    budget = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    contractor = models.ForeignKey("properties.Contractor", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["position", "created_at"]


class BuildCost(UUIDPrimaryKeyModel, TimeStampedModel):
    """A cost agreed before anything is paid. Payments are only ever made against one of these."""

    class Status(models.TextChoices):
        WAITING = "waiting", "Waiting for a yes"
        AGREED = "agreed", "Agreed"
        REFUSED = "refused", "Turned down"
        WITHDRAWN = "withdrawn", "Withdrawn"
        CLOSED = "closed", "Closed"  # nothing more will be paid on it

    stage = models.ForeignKey(BuildStage, on_delete=models.PROTECT, related_name="costs")
    what = models.CharField(max_length=255)
    contractor = models.ForeignKey("properties.Contractor", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    contractor_name = models.CharField(max_length=255, blank=True)
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.WAITING, db_index=True)
    over_limit = models.BooleanField(default=False)
    document_id = models.UUIDField(null=True, blank=True)
    proposed_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    agreed_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    agreed_at = models.DateTimeField(null=True, blank=True)
    reason = models.TextField(blank=True)

    class Meta:
        ordering = ["created_at"]


class BuildPayment(UUIDPrimaryKeyModel, TimeStampedModel):
    class Status(models.TextChoices):
        ASKED = "asked", "To be paid"  # asked of whoever keeps the money
        PAID = "paid", "Paid"  # its finance record says the rest (waiting for the keeper, settled, reversed)
        DECLINED = "declined", "Not paid"
        WITHDRAWN = "withdrawn", "Withdrawn"

    cost = models.ForeignKey(BuildCost, on_delete=models.PROTECT, related_name="payments")
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    date = models.DateField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ASKED)
    note = models.CharField(max_length=255, blank=True)
    asked_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    decided_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reason = models.TextField(blank=True)
    finance_transaction_id = models.UUIDField(null=True, blank=True, unique=True)

    class Meta:
        ordering = ["date", "created_at"]
