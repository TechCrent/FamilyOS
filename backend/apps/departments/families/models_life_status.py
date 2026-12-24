"""Recording that a member has died or become incapacitated.

Never one person's word. A report takes effect once a second family member confirms
it, or a family vote passes. A mistaken record is corrected the same way, or at once
by the person themselves.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel


class LifeStatusReport(UUIDPrimaryKeyModel, TimeStampedModel):
    class Kind(models.TextChoices):
        DECEASED = "deceased", "Has died"
        INCAPACITATED = "incapacitated", "Is incapacitated"
        ALIVE = "alive", "Correction: is alive"
        RECOVERED = "recovered", "Correction: is no longer incapacitated"

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for a second person"
        VOTE = "vote", "Family vote open"
        CONFIRMED = "confirmed", "Confirmed"
        REJECTED = "rejected", "Not confirmed"
        WITHDRAWN = "withdrawn", "Withdrawn"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="life_status_reports")
    person = models.ForeignKey("identity.Person", on_delete=models.PROTECT, related_name="life_status_reports")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True)
    occurred_on = models.DateField(null=True, blank=True)
    details = models.TextField()
    reported_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="life_status_reports")
    confirmed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    confirmed_at = models.DateTimeField(null=True, blank=True)
    method = models.CharField(max_length=24, blank=True)  # second_person, family_vote, self
    approval_request = models.ForeignKey("approvals.ApprovalRequest", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-created_at"]
