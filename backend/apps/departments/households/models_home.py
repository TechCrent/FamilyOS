"""A household asks a person to let it live in their private home (home_asks.py)."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel


class HomeAsk(UUIDPrimaryKeyModel, TimeStampedModel):
    """The household's manager asks a PERSON, never a property: nothing here says whether that person owns a home. The asked
    person answers by choosing one of their own homes (and perhaps a part of it), or says no."""

    class Status(models.TextChoices):
        WAITING = "waiting", "Waiting"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"
        WITHDRAWN = "withdrawn", "Withdrawn"
        ENDED = "ended", "Moved out"
        CLOSED = "closed", "Closed"

    household = models.ForeignKey("households.Household", on_delete=models.CASCADE, related_name="home_asks")
    asked = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    asked_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    note = models.CharField(max_length=500, blank=True)
    basis = models.CharField(max_length=24)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.WAITING, db_index=True)
    answered_at = models.DateTimeField(null=True, blank=True)
    answer_note = models.CharField(max_length=500, blank=True)
    link = models.ForeignKey("households.HouseholdProperty", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    approval = models.ForeignKey("approvals.ApprovalRequest", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["household", "asked"], condition=Q(status="waiting"), name="one_waiting_home_ask")]
