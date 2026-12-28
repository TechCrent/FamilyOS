"""Debts between people. Private to the two people: nothing in this file is ever listed for anyone else.

What is still owed is never stored. It is worked out from the confirmed repayments (see debts.left)."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel

from .models import MONEY, Transaction


class CostSplit(UUIDPrimaryKeyModel, TimeStampedModel):
    """One cost shared by several people. Each sharer's part is a PersonDebt pointing here."""

    class Method(models.TextChoices):
        EQUAL = "equal", "Equal parts"
        EXACT = "exact", "Exact amounts"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    paid_by = models.ForeignKey("identity.Person", on_delete=models.PROTECT, related_name="+")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    total = models.DecimalField(**MONEY)
    payer_share = models.DecimalField(**MONEY, default=0, help_text="The payer's own part, when they are one of the sharers.")
    currency = models.CharField(max_length=3)
    reason = models.CharField(max_length=255)
    happened_on = models.DateField()
    method = models.CharField(max_length=8, choices=Method.choices)
    client_key = models.CharField(max_length=64, null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["created_by", "client_key"], condition=Q(client_key__isnull=False),
                                               name="finance_costsplit_once_per_key")]


class PersonDebt(UUIDPrimaryKeyModel, TimeStampedModel):
    """Money one person lent another. One side may be someone outside the family, by name: then only `added_by` sees it."""

    class Status(models.TextChoices):
        WAITING = "waiting", "Waiting for a yes"
        AGREED = "agreed", "Agreed"
        DECLINED = "declined", "Said no"
        WITHDRAWN = "withdrawn", "Withdrawn"
        SETTLED = "settled", "Paid back"
        FORGIVEN = "forgiven", "Forgiven"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    lender = models.ForeignKey("identity.Person", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    borrower = models.ForeignKey("identity.Person", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    outside_name = models.CharField(max_length=120, blank=True)
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    amount = models.DecimalField(**MONEY)
    currency = models.CharField(max_length=3)
    reason = models.CharField(max_length=255)
    happened_on = models.DateField()
    pay_back_by = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.WAITING, db_index=True)
    decline_reason = models.CharField(max_length=255, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    split = models.ForeignKey(CostSplit, null=True, blank=True, on_delete=models.SET_NULL, related_name="debts")
    client_key = models.CharField(max_length=64, null=True, blank=True)
    # A dispute stays in the totals, marked, until both people have closed it.
    disputed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    dispute_reason = models.CharField(max_length=255, blank=True)
    disputed_at = models.DateTimeField(null=True, blank=True)
    dispute_closed_lender = models.BooleanField(default=False)
    dispute_closed_borrower = models.BooleanField(default=False)
    # "Add to my book": the entry each side put in their own personal book, once.
    lender_book_tx = models.ForeignKey(Transaction, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    borrower_book_tx = models.ForeignKey(Transaction, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    last_nudged_on = models.DateField(null=True, blank=True)  # the lender's own reminder, once a day
    last_reminded_on = models.DateField(null=True, blank=True)  # the automatic ones

    class Meta:
        ordering = ["-happened_on", "-created_at"]
        verbose_name = "record"
        verbose_name_plural = "records"
        constraints = [
            models.UniqueConstraint(fields=["added_by", "client_key"], condition=Q(client_key__isnull=False),
                                    name="finance_persondebt_once_per_key"),
            models.CheckConstraint(check=Q(lender__isnull=False) | Q(borrower__isnull=False), name="finance_persondebt_a_person"),
        ]


class DebtRepayment(UUIDPrimaryKeyModel, TimeStampedModel):
    """A part paid back, or a part the lender let go (`forgiven`). Only confirmed ones reduce what is left."""

    class Status(models.TextChoices):
        WAITING = "waiting", "Waiting for the lender"
        CONFIRMED = "confirmed", "Confirmed"
        REFUSED = "refused", "Not agreed"
        WITHDRAWN = "withdrawn", "Withdrawn"

    debt = models.ForeignKey(PersonDebt, on_delete=models.CASCADE, related_name="repayments")
    amount = models.DecimalField(**MONEY)
    paid_on = models.DateField()
    note = models.CharField(max_length=255, blank=True)
    forgiven = models.BooleanField(default=False)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.CONFIRMED, db_index=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    decided_reason = models.CharField(max_length=255, blank=True)
    client_key = models.CharField(max_length=64, null=True, blank=True)
    lender_book_tx = models.ForeignKey(Transaction, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    borrower_book_tx = models.ForeignKey(Transaction, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["paid_on", "created_at"]
        constraints = [models.UniqueConstraint(fields=["debt", "client_key"], condition=Q(client_key__isnull=False),
                                               name="finance_debtrepayment_once_per_key")]


class DebtChange(UUIDPrimaryKeyModel, TimeStampedModel):
    """A change to an agreed debt, waiting for the other person's yes."""

    class Status(models.TextChoices):
        WAITING = "waiting", "Waiting"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Not agreed"
        WITHDRAWN = "withdrawn", "Withdrawn"

    debt = models.ForeignKey(PersonDebt, on_delete=models.CASCADE, related_name="changes")
    proposed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    amount = models.DecimalField(**MONEY, null=True, blank=True)
    reason = models.CharField(max_length=255, blank=True)  # what the debt is for, as changed
    happened_on = models.DateField(null=True, blank=True)
    pay_back_by = models.DateField(null=True, blank=True)
    clear_pay_back_by = models.BooleanField(default=False)
    why = models.CharField(max_length=255, blank=True)  # why they ask
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.WAITING, db_index=True)
    decided_reason = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["created_at"]


class DebtEvent(UUIDPrimaryKeyModel, TimeStampedModel):
    """What happened, in plain words, for the two people only."""

    debt = models.ForeignKey(PersonDebt, on_delete=models.CASCADE, related_name="events")
    by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    text = models.CharField(max_length=500)

    class Meta:
        ordering = ["created_at"]
