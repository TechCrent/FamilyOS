"""A business that runs a property, or part of one, for its owner (operating.py)."""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel

USER = settings.AUTH_USER_MODEL


class OperatingAgreement(UUIDPrimaryKeyModel, TimeStampedModel):
    class Kind(models.TextChoices):
        OWNED = "owned", "Same owner"
        LEASE = "lease", "Rents it"
        MANAGEMENT = "management", "Manages it for the owner"

    class Status(models.TextChoices):
        OFFERED = "offered", "Waiting for the business"
        ACTIVE = "active", "Running it"
        DECLINED = "declined", "Turned down"
        WITHDRAWN = "withdrawn", "Withdrawn"
        ENDED = "ended", "Ended"

    property = models.ForeignKey("properties.Property", on_delete=models.CASCADE, related_name="operators")
    component = models.ForeignKey("properties.PropertyComponent", null=True, blank=True, on_delete=models.PROTECT, related_name="+")  # none: all of it
    business = models.ForeignKey("businesses.Business", on_delete=models.CASCADE, related_name="operates")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OFFERED, db_index=True)
    starts_on = models.DateField()
    ends_on = models.DateField(null=True, blank=True)
    repair_limit = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    tenancy = models.OneToOneField("properties.Tenancy", null=True, blank=True, on_delete=models.PROTECT, related_name="operated_under")  # a lease's rent
    rent_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    rent_frequency = models.CharField(max_length=16, blank=True)
    notes = models.TextField(blank=True)
    offered_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    answered_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    answered_at = models.DateTimeField(null=True, blank=True)
    ended_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    end_reason = models.TextField(blank=True)
    history = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-created_at"]
