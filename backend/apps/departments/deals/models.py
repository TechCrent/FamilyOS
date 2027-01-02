"""Deals: a one-off piece of business that money is put into and shared out of when it ends.

Money is kept once, in Finance. A deal points at the book and account it uses; every move writes a journal there, and a
move is never edited: an undo posts the opposite journal (see posting.py)."""

from __future__ import annotations

import secrets

from django.conf import settings
from django.db import models

from apps.platform.common.models import SoftArchiveModel, TimeStampedModel, UUIDPrimaryKeyModel


class Deal(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        OPEN = "open", "Open"
        CLOSING = "closing", "Closing"
        CLOSED = "closed", "Closed"
        CANCELLED = "cancelled", "Cancelled"

    class Split(models.TextChoices):
        MONEY = "money", "By the money each put in"
        EQUAL = "equal", "Equal shares"
        AGREED = "agreed", "Agreed percentages"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="deals")
    public_id = models.CharField(max_length=32, unique=True, editable=False)
    name = models.CharField(max_length=255)
    what = models.TextField(blank=True)
    ownership = models.CharField(max_length=8, choices=[("private", "Private"), ("family", "Family")])
    owner_person = models.ForeignKey("identity.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="owned_deals",
                                     help_text="For a private deal: whose it is.")
    run_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    currency = models.CharField(max_length=3)
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)
    expected_return = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    holder = models.CharField(max_length=8, choices=[("us", "We hold the money"), ("partner", "A partner holds the money")], default="us")
    profit_split = models.CharField(max_length=8, choices=Split.choices, default=Split.MONEY)
    loss_split = models.CharField(max_length=8, choices=Split.choices, default=Split.MONEY)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN, db_index=True)
    entity = models.ForeignKey("finance.FinancialEntity", null=True, blank=True, on_delete=models.PROTECT, related_name="deals")
    account = models.ForeignKey("finance.FinancialAccount", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    investment = models.ForeignKey("finance.Investment", null=True, blank=True, on_delete=models.PROTECT, related_name="deals")
    notes = models.TextField(blank=True)
    # The figures proposed for closing, while it is closing (see closing.py).
    closing = models.JSONField(default=dict, blank=True)
    closed_on = models.DateField(null=True, blank=True)
    business_id = models.UUIDField(null=True, blank=True, help_text="The business this deal was turned into.")
    copied_from = models.UUIDField(null=True, blank=True)
    last_reminded_on = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["family_group", "status"])]

    def save(self, *args, **kwargs):
        if not self.public_id:
            self.public_id = f"DEAL-{secrets.token_hex(5).upper()}"
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.public_id} {self.name}"


class DealPartner(UUIDPrimaryKeyModel, TimeStampedModel):
    """One side of a deal: a family member, or a name only. Exactly one row is `ours`: the side whose book this is."""

    deal = models.ForeignKey(Deal, on_delete=models.CASCADE, related_name="partners")
    person = models.ForeignKey("identity.Person", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=255, blank=True)
    ours = models.BooleanField(default=False)
    put_in = models.DecimalField(max_digits=18, decimal_places=2, default=0, help_text="Kept up to date from the moves; never typed in.")
    percent = models.DecimalField(max_digits=7, decimal_places=4, null=True, blank=True, help_text="Their share when the split is agreed.")
    agreed_at = models.DateTimeField(null=True, blank=True, help_text="When a family member said yes to being named.")
    confirmed_at = models.DateTimeField(null=True, blank=True)
    confirmed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    proof_document_id = models.UUIDField(null=True, blank=True)
    dispute_note = models.TextField(blank=True)
    disputed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-ours", "created_at"]
        constraints = [
            models.UniqueConstraint(fields=["deal"], condition=models.Q(ours=True), name="uniq_deal_our_side"),
            models.UniqueConstraint(fields=["deal", "person"], condition=models.Q(person__isnull=False, ours=False), name="uniq_deal_partner_person"),
        ]


class DealMove(UUIDPrimaryKeyModel, TimeStampedModel):
    """Something that happened with the money. Never edited: an undo is a `reverse` move that points back at it."""

    class Kind(models.TextChoices):
        PUT_IN = "put_in", "Money put in"
        COST = "cost", "A cost"
        MONEY_BACK = "money_back", "Money back"
        SHARE_PAID = "share_paid", "A share paid out"
        SETTLE = "settle", "Closing"
        REVERSE = "reverse", "Undone"
        CARRIED = "carried", "Brought over from the last owner"

    class Status(models.TextChoices):
        WAITING = "waiting", "Waiting for the keeper"
        RECORDED = "recorded", "Recorded"
        DECLINED = "declined", "Not confirmed"
        WITHDRAWN = "withdrawn", "Taken back"

    deal = models.ForeignKey(Deal, on_delete=models.CASCADE, related_name="moves")
    seq = models.PositiveIntegerField(default=1, help_text="Its place in the deal's history; newest has the highest.")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RECORDED, db_index=True)
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    date = models.DateField()
    partner = models.ForeignKey(DealPartner, null=True, blank=True, on_delete=models.PROTECT, related_name="moves")
    account = models.ForeignKey("finance.FinancialAccount", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    journal = models.ForeignKey("finance.JournalEntry", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    transaction = models.OneToOneField("finance.Transaction", null=True, blank=True, on_delete=models.PROTECT, related_name="deal_move",
                                       help_text="The money record of what went through one of our accounts.")
    activity = models.ForeignKey("finance.InvestmentActivity", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    reverses = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="reversal")
    undone_by = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    note = models.CharField(max_length=255, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    answered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reason = models.CharField(max_length=255, blank=True)
    # The bank's or network's charge typed with it, joined to its money record once the keeper confirms (finance/charges.py).
    charge = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    charge_movement = models.CharField(max_length=16, blank=True, db_default="")

    class Meta:
        ordering = ["-seq"]
        indexes = [models.Index(fields=["deal", "status"])]
        constraints = [models.UniqueConstraint(fields=["deal", "seq"], name="uniq_deal_move_seq")]
