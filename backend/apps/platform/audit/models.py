"""Authoritative audit records.

Distinct from activity events and notifications.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.departments import DEPARTMENT_CHOICES
from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel


class AppendOnlyError(Exception):
    """Audit entries are never changed or removed."""


class AuditRecordQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise AppendOnlyError("Audit entries can't be changed.")

    def delete(self):
        raise AppendOnlyError("Audit entries can't be removed.")


class AuditRecord(UUIDPrimaryKeyModel, TimeStampedModel):
    """One entry in the family's log. Append-only: written once, never changed or removed."""

    family_group = models.ForeignKey(
        "families.FamilyGroup",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_records",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_actions",
    )
    actor_person = models.ForeignKey(
        "identity.Person",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_records",
    )
    department = models.CharField(max_length=8, choices=DEPARTMENT_CHOICES, db_index=True)
    action = models.CharField(max_length=128, db_index=True)
    object_type = models.CharField(max_length=128, blank=True)
    object_id = models.CharField(max_length=64, blank=True, db_index=True)
    summary = models.TextField()
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    request_id = models.CharField(max_length=64, blank=True, db_index=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    # Tamper-evidence foundation: hash chain can be extended later.
    content_hash = models.CharField(max_length=128, blank=True)
    previous_hash = models.CharField(max_length=128, blank=True)

    objects = AuditRecordQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["department", "action"]),
            models.Index(fields=["family_group", "created_at"]),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise AppendOnlyError("Audit entries can't be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise AppendOnlyError("Audit entries can't be removed.")

    def __str__(self) -> str:
        return f"{self.department}:{self.action}:{self.id}"


class AdminEditDispute(UUIDPrimaryKeyModel, TimeStampedModel):
    """A member's objection to something the console did.

    The console keeps the change (with a reason) or undoes it. If the member still
    disagrees after it is kept, they can call a family vote, and the outcome stands.
    """

    class Status(models.TextChoices):
        OPEN = "open", "Waiting for the administrator"
        KEPT = "kept", "Kept by the administrator"
        UNDONE = "undone", "Undone"
        VOTE = "vote", "Family vote open"
        UPHELD = "upheld", "The family sided with the member: to be undone"
        DISMISSED = "dismissed", "The family sided with the administrator"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="admin_edit_disputes")
    entry = models.ForeignKey(AuditRecord, on_delete=models.PROTECT, related_name="disputes")
    raised_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="admin_edit_disputes")
    reason = models.TextField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OPEN, db_index=True)
    answer = models.TextField(blank=True)
    answered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    answered_at = models.DateTimeField(null=True, blank=True)
    undo_note = models.TextField(blank=True)
    approval_request = models.ForeignKey("approvals.ApprovalRequest", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class FullLogRequest(UUIDPrimaryKeyModel, TimeStampedModel):
    """A member asking to read the whole family log.

    The administrator approves it, or after a refusal (or no answer) the member calls
    a family vote. Either way the log opens to them for 24 hours.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for the administrator"
        REFUSED = "refused", "Refused by the administrator"
        VOTE = "vote", "Family vote open"
        GRANTED = "granted", "Granted"
        REJECTED = "rejected", "The vote didn't pass"
        WITHDRAWN = "withdrawn", "Withdrawn"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="full_log_requests")
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="full_log_requests")
    reason = models.TextField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    answer = models.TextField(blank=True)
    granted_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    approval_request = models.ForeignKey("approvals.ApprovalRequest", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-created_at"]
