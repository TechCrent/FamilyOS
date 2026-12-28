"""A request to delete or correct something in the books, and what became of it (changes.py).

The vote itself is an approval request (platform/approvals); this row holds what the vote is about: what is asked,
what it would do, the figures before and after, and, for a delete, the 30 days in which it can be restored.
Nothing here is ever the books themselves: posted entries are only reversed and re-posted."""

from django.conf import settings
from django.db import models

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel


class FinanceChange(UUIDPrimaryKeyModel, TimeStampedModel):
    class Kind(models.TextChoices):
        DELETE = "delete", "Delete"
        CORRECT = "correct", "Correct"

    class Status(models.TextChoices):
        WAITING = "waiting", "Waiting for approval"
        DONE = "done", "Done"  # a delete: hidden, and can be restored for 30 days
        REJECTED = "rejected", "Turned down"
        WITHDRAWN = "withdrawn", "Withdrawn"
        LAPSED = "lapsed", "No longer possible"  # something changed after it was asked
        FAILED = "failed", "Could not be carried out"
        RESTORED = "restored", "Restored"
        ERASED = "erased", "Erased"  # never used: gone for good after 30 days
        KEPT = "kept", "Kept hidden"  # had real records: stays hidden, records kept

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=8, choices=Kind.choices)
    # account, book, investment, budget, plan, transaction, opening_balance
    target_type = models.CharField(max_length=24)
    target_id = models.UUIDField(db_index=True)
    target_name = models.CharField(max_length=255)
    # The book it sits in. A plain id, so erasing the book never touches this record of it.
    entity_ref = models.UUIDField(null=True, blank=True, db_index=True)
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    reason = models.TextField()
    approval = models.ForeignKey("approvals.ApprovalRequest", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.WAITING, db_index=True)
    # Nobody but the book's owner and the adults they chose sees what is in a private book.
    private_book = models.BooleanField(default=False)
    # What the target looked like when it was asked: if it differs when approved, the request lapses.
    fingerprint = models.CharField(max_length=64, blank=True)
    impact = models.JSONField(default=dict, blank=True)
    before = models.JSONField(default=dict, blank=True)
    after = models.JSONField(default=dict, blank=True)
    # What was hidden together with the target (ids by kind), so a restore brings back exactly that.
    cascaded = models.JSONField(default=dict, blank=True)
    # For a correction: the new records posted.
    result = models.JSONField(default=dict, blank=True)
    note = models.TextField(blank=True)
    applied_at = models.DateTimeField(null=True, blank=True)
    restorable_until = models.DateTimeField(null=True, blank=True, db_index=True)
    restored_at = models.DateTimeField(null=True, blank=True)
    restored_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["family_group", "status"])]
