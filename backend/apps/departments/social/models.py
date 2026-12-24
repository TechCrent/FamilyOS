"""D03 Relationships and Social Connections foundations.

Personal relationship records are private by default and owned by the individual.
Family administrators do not automatically receive access.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.models import SoftArchiveModel, TimeStampedModel, UUIDPrimaryKeyModel


class SocialRelationship(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    class Scope(models.TextChoices):
        PERSONAL = "personal", "Personal"
        FAMILY = "family", "Family collective"
        BUSINESS = "business", "Business"
        INSTITUTIONAL = "institutional", "Institutional"

    class Sensitivity(models.TextChoices):
        NORMAL = "normal", "Normal"
        SENSITIVE = "sensitive", "Sensitive"

    owner_account = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="owned_social_relationships",
        help_text="Owning individual's account for personal relationships (empty when the owner has no account).",
    )
    # Stage 2 (§4): the owning person (a represented child, say, without an
    # account), the owning business, and who actually created the record.
    owner_person = models.ForeignKey(
        "identity.Person", null=True, blank=True, on_delete=models.PROTECT, related_name="owned_social_relationships"
    )
    business = models.ForeignKey(
        "businesses.Business", null=True, blank=True, on_delete=models.CASCADE, related_name="social_relationships"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    scope = models.CharField(
        max_length=32, choices=Scope.choices, default=Scope.PERSONAL, db_index=True
    )
    family_group = models.ForeignKey(
        "families.FamilyGroup",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="social_relationships",
    )
    counterpart_person = models.ForeignKey(
        "identity.Person",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="social_relationships_as_counterpart",
    )
    counterpart_contact = models.ForeignKey(
        "contacts.ContactIdentity",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="social_relationships",
    )
    counterpart_name = models.CharField(max_length=255)
    relationship_category = models.CharField(
        max_length=64,
        help_text="friend, adviser, mentor, institution, etc.",
    )
    description = models.TextField(blank=True)
    sensitivity = models.CharField(
        max_length=32, choices=Sensitivity.choices, default=Sensitivity.NORMAL
    )
    # Stage 2 record structure (§4.3, §8.2, §10).
    counterpart_kind = models.CharField(max_length=16, default="person")  # person | organisation | family | institution
    institution_type = models.CharField(max_length=64, blank=True)
    location = models.CharField(max_length=255, blank=True)
    website = models.CharField(max_length=255, blank=True)
    origin = models.TextField(blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=16, default="active", db_index=True)
    importance = models.CharField(max_length=16, default="normal")
    source = models.TextField(blank=True)
    verification_status = models.CharField(max_length=16, default="reported")
    # Owner-only notes: never shared, never handed over unless explicitly chosen.
    private_notes = models.TextField(blank=True)
    associated_people = models.ManyToManyField("identity.Person", blank=True, related_name="+")
    responsible_account = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    # Family/institutional records: "family" (all active members) or "managers"
    # (relationship managers, the responsible person and the people involved).
    visibility = models.CharField(max_length=16, default="family")
    entrusted_responsibility = models.TextField(
        blank=True,
        help_text="Specific responsibility if this is a trusted relationship.",
    )
    responsibility_expires_on = models.DateField(null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["owner_account", "scope"]),
            models.Index(fields=["family_group", "scope"]),
        ]


class SocialInteraction(UUIDPrimaryKeyModel, TimeStampedModel):
    """Manual interaction logging only, never automatic surveillance (§11).
    The summary follows the relationship's sharing; the private note is only
    ever shown to whoever recorded it."""

    relationship = models.ForeignKey(
        SocialRelationship, on_delete=models.CASCADE, related_name="interactions"
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="recorded_social_interactions",
    )
    occurred_on = models.DateField(null=True, blank=True)
    summary = models.TextField()
    title = models.CharField(max_length=255, blank=True)
    kind = models.CharField(max_length=32, default="other")
    channel = models.CharField(max_length=255, blank=True)
    participants = models.TextField(blank=True)
    purpose = models.TextField(blank=True)
    outcome = models.TextField(blank=True)
    follow_up = models.TextField(blank=True)
    follow_up_task_id = models.UUIDField(null=True, blank=True)
    private_note = models.TextField(blank=True)
    document_ids = models.JSONField(default=list, blank=True)
    is_archived = models.BooleanField(default=False)
    metadata = models.JSONField(default=dict, blank=True)


from .models_stage2 import (  # noqa: E402,F401
    HandoverDesignation,
    InstitutionRepresentative,
    RelationshipEvent,
    RelationshipReminder,
    RelationshipShare,
    ResponsibilityIncident,
    SensitiveAccess,
    SensitiveAccessLog,
    SensitiveRecord,
    TrustedResponsibility,
)
