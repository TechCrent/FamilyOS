"""Money sent to be recorded: someone who runs a business, property or deal but has no access to its book sends a sale or a
cost. The keeper of an account, or a manager of the book, confirms it, and only then is it recorded in Finance. The sender sees only
their own sending, never the book, its balance or its accounts."""

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel

from .models import MONEY, FinancialAccount, FinancialEntity, LedgerAccount, Transaction


class MoneySubmission(UUIDPrimaryKeyModel, TimeStampedModel):
    class Direction(models.TextChoices):
        IN = "in", "Money in"
        OUT = "out", "Money out"

    class Status(models.TextChoices):
        WAITING = "waiting", "Waiting"
        RECORDED = "recorded", "Recorded"
        DECLINED = "declined", "Not recorded"
        WITHDRAWN = "withdrawn", "Taken back"

    entity = models.ForeignKey(FinancialEntity, on_delete=models.PROTECT, related_name="submissions", help_text="The book the place chose.")
    target_type = models.CharField(max_length=16)  # business | property | deal (its marks hold the same, for the figures)
    target_id = models.UUIDField()
    direction = models.CharField(max_length=3, choices=Direction.choices)
    amount = models.DecimalField(**MONEY)
    currency = models.CharField(max_length=3)
    date = models.DateField()
    description = models.CharField(max_length=255)
    category = models.ForeignKey(LedgerAccount, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    document_id = models.UUIDField(null=True, blank=True)
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="money_sent")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.WAITING, db_index=True)
    account = models.ForeignKey(FinancialAccount, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", help_text="Chosen when it is confirmed.")
    transaction = models.ForeignKey(Transaction, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decline_reason = models.CharField(max_length=500, blank=True)
    reminded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="submission_amount_above_zero")]
        indexes = [models.Index(fields=["target_type", "target_id"]), models.Index(fields=["entity", "status"])]
