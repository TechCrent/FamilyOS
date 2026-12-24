"""Activity events, things that happened.

Distinct from AuditRecord (authoritative who/what/when/authority)
and Notification (delivery to users).
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.platform.common.departments import DEPARTMENT_CHOICES
from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel


class ActivityEvent(UUIDPrimaryKeyModel, TimeStampedModel):
    family_group = models.ForeignKey(
        "families.FamilyGroup",
        on_delete=models.CASCADE,
        related_name="activity_events",
    )
    department = models.CharField(max_length=8, choices=DEPARTMENT_CHOICES, db_index=True)
    event_type = models.CharField(max_length=128, db_index=True)
    title = models.CharField(max_length=255)
    summary = models.TextField(blank=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="activity_events",
    )
    actor_person = models.ForeignKey(
        "identity.Person",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="activity_events",
    )
    source_object_type = models.CharField(max_length=128, blank=True)
    source_object_id = models.CharField(max_length=64, blank=True, db_index=True)
    importance = models.CharField(
        max_length=32,
        choices=[
            ("low", "Low"),
            ("normal", "Normal"),
            ("high", "High"),
            ("critical", "Critical"),
        ],
        default="normal",
        db_index=True,
    )
    status = models.CharField(max_length=64, blank=True)
    occurred_at = models.DateTimeField(default=timezone.now, db_index=True)
    # Permission visibility: empty means membership-gated only; codes require authz.
    required_permissions = models.JSONField(default=list, blank=True)
    # Record-level audience. When set, only these accounts may see the event,
    # on top of required_permissions (e.g. an approval decision is visible only
    # to its requester and approvers). Interim until per-record authorisation
    # in apps.platform.authz exists (reconciliation report §5 item 1).
    audience = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name="audience_activity_events",
    )
    metadata = models.JSONField(default=dict, blank=True)
    audit_record = models.ForeignKey(
        "audit.AuditRecord",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="activity_events",
    )
    is_hidden = models.BooleanField(default=False)
    # Batch 15, G5: an event that corrects or withdraws an earlier one links to it, so the earlier one can say
    # "Corrected later" and the correction can point back. The earlier event is never edited.
    corrects = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="corrections",
    )
    correction = models.CharField(
        max_length=16,
        blank=True,
        choices=[("corrected", "Corrected"), ("withdrawn", "Withdrawn")],
    )

    class Meta:
        ordering = ["-occurred_at", "-created_at"]
        indexes = [
            models.Index(fields=["family_group", "occurred_at"]),
            models.Index(fields=["department", "event_type"]),
        ]

    def __str__(self) -> str:
        return f"{self.department}:{self.event_type}:{self.title}"
