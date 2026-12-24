"""D02 genealogy relationship records.

Explicit relationships are authoritative; derived paths must not overwrite them.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.models import SoftArchiveModel, TimeStampedModel, UUIDPrimaryKeyModel


class FamilyRelationship(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    class RelationshipType(models.TextChoices):
        BIOLOGICAL_PARENT = "biological_parent", "Biological parent"
        ADOPTIVE_PARENT = "adoptive_parent", "Adoptive parent"
        STEP_PARENT = "step_parent", "Step-parent"
        GUARDIAN = "guardian", "Guardian"
        LEGAL_DEPENDANT = "legal_dependant", "Legal dependant"
        SPOUSE = "spouse", "Husband or wife"
        FORMER_SPOUSE = "former_spouse", "Former husband or wife"
        PARTNER = "partner", "Partner"
        FORMER_PARTNER = "former_partner", "Former partner"
        SIBLING = "sibling", "Sibling"
        HALF_SIBLING = "half_sibling", "Half-sibling"
        MATERNAL_HALF_SIBLING = "maternal_half_sibling", "Half-sibling, same mother"
        PATERNAL_HALF_SIBLING = "paternal_half_sibling", "Half-sibling, same father"
        ADOPTIVE_SIBLING = "adoptive_sibling", "Adoptive sibling"
        STEP_SIBLING = "step_sibling", "Step-sibling"
        EXTENDED = "extended", "Extended family"
        CUSTOM = "custom", "Custom"

    class VerificationStatus(models.TextChoices):
        REPORTED = "reported", "Reported"
        UNVERIFIED = "unverified", "Unverified"
        EVIDENCE_SUBMITTED = "evidence_submitted", "Evidence submitted"
        UNDER_REVIEW = "under_review", "Under review"
        VERIFIED = "verified", "Verified"
        DISPUTED = "disputed", "Disputed"
        REJECTED = "rejected", "Rejected"
        CORRECTED = "corrected", "Corrected"

    family_group = models.ForeignKey(
        "families.FamilyGroup",
        on_delete=models.CASCADE,
        related_name="relationships",
    )
    from_person = models.ForeignKey(
        "identity.Person",
        on_delete=models.PROTECT,
        related_name="relationships_from",
    )
    to_person = models.ForeignKey(
        "identity.Person",
        on_delete=models.PROTECT,
        related_name="relationships_to",
    )
    relationship_type = models.CharField(
        max_length=64, choices=RelationshipType.choices, db_index=True
    )
    custom_label = models.CharField(max_length=255, blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    is_estimated = models.BooleanField(default=False)
    is_disputed = models.BooleanField(default=False)
    verification_status = models.CharField(
        max_length=32,
        choices=VerificationStatus.choices,
        default=VerificationStatus.REPORTED,
    )
    source_notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="recorded_relationships",
    )
    # Stage 2: approximate dates and ranges (§3.5), dispute and correction history.
    date_precision = models.CharField(max_length=16, default="exact")
    start_date_latest = models.DateField(null=True, blank=True)
    dispute_reason = models.TextField(blank=True)
    superseded_by = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="supersedes"
    )
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["family_group", "relationship_type"]),
            models.Index(fields=["from_person", "to_person"]),
        ]

    def __str__(self) -> str:
        return f"{self.from_person_id} -> {self.to_person_id} ({self.relationship_type})"


class FamilyLifeEvent(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    family_group = models.ForeignKey(
        "families.FamilyGroup",
        on_delete=models.CASCADE,
        related_name="life_events",
    )
    person = models.ForeignKey(
        "identity.Person",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="life_events",
    )
    event_type = models.CharField(max_length=64, db_index=True)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    occurred_on = models.DateField(null=True, blank=True)
    is_estimated = models.BooleanField(default=False)
    location = models.CharField(max_length=255, blank=True)
    privacy = models.CharField(
        max_length=32,
        choices=[
            ("family", "Family"),
            ("restricted", "Restricted"),
            ("private", "Private"),
        ],
        default="family",
    )
    verification_status = models.CharField(max_length=32, default="reported")
    # Stage 2 (§3.8): custom categories, approximate dates, associated people,
    # documents and contributors.
    custom_label = models.CharField(max_length=128, blank=True)
    date_precision = models.CharField(max_length=16, default="exact")
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="recorded_life_events",
    )
    associated_people = models.ManyToManyField(
        "identity.Person", blank=True, related_name="associated_life_events"
    )
    document_ids = models.JSONField(default=list, blank=True)
    dispute_reason = models.TextField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)
