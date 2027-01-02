"""Which business, property, deal or part a piece of money belongs to (marks).

Money is kept once, in a Finance book. A mark says how much of one record (the carrier: a transaction, a payment request, a claim,
a regular payment ...) belongs to one place. A record may be split between places; its marks never add up to more than it is.
Marks are only a label: nothing here moves money, and a mark never changes a balance."""

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel

from .models import MONEY, FinancialEntity


class MoneyMark(UUIDPrimaryKeyModel, TimeStampedModel):
    class Target(models.TextChoices):
        BUSINESS = "business", "Business"
        PROPERTY = "property", "Property"
        DEAL = "deal", "Deal"
        PART = "part", "Part of a property"

    entity = models.ForeignKey(FinancialEntity, on_delete=models.PROTECT, related_name="marks", help_text="The book the carrier is in.")
    carrier_type = models.CharField(max_length=24)  # transaction | payment_request | expense_claim | regular_payment | payment_due | contribution_due | submission | deposit_kept | investment
    carrier_id = models.UUIDField()
    target_type = models.CharField(max_length=16, choices=Target.choices)
    target_id = models.UUIDField()
    amount = models.DecimalField(**MONEY, help_text="In the carrier's own currency.")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["carrier_type", "carrier_id", "target_type", "target_id"], name="one_mark_per_carrier_and_place"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="mark_amount_above_zero"),
        ]
        indexes = [models.Index(fields=["target_type", "target_id"]), models.Index(fields=["carrier_type", "carrier_id"])]
        ordering = ["created_at"]
