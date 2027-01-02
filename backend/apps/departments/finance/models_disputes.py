"""A dispute over a decision one approver made alone: another approver thinks it was wrong, and the console (or a family vote, when
the person behind the console is part of it) decides whether it stands. Rules: disputes.py."""

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel

from .models import FinancialEntity


class DecisionDispute(UUIDPrimaryKeyModel, TimeStampedModel):
    class Source(models.TextChoices):
        PAYMENT = "payment", "Payment or money request"
        CLAIM = "claim", "Expense claim"

    class Status(models.TextChoices):
        OPEN = "open", "Waiting for the console"
        VOTE = "vote", "Family vote open"
        KEPT = "kept", "Decision kept"
        CHANGED = "changed", "Decision changed"
        WITHDRAWN = "withdrawn", "Taken back"
        LAPSED = "lapsed", "No longer needed"

    entity = models.ForeignKey(FinancialEntity, on_delete=models.CASCADE, related_name="decision_disputes")
    source_type = models.CharField(max_length=8, choices=Source.choices)
    source_id = models.UUIDField()
    decision_key = models.CharField(max_length=64, help_text="Which decision this is about: a later one is a different matter.")
    verdict = models.CharField(max_length=8)  # approved | rejected: what was decided, and is disputed
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    raised_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    reason = models.TextField()
    status = models.CharField(max_length=9, choices=Status.choices, default=Status.OPEN, db_index=True)
    answer = models.TextField(blank=True)
    answered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True)
    approval_request = models.ForeignKey("approvals.ApprovalRequest", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["source_type", "source_id"], condition=Q(status__in=["open", "vote"]),
                                               name="one_open_dispute_per_decision")]
        indexes = [models.Index(fields=["entity", "source_id"])]
