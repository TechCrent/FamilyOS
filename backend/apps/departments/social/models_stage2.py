"""D03 Stage 2 records: sharing, history, reminders, institution
representatives, trusted responsibilities, sensitive records and handover."""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.models import SoftArchiveModel, TimeStampedModel, UUIDPrimaryKeyModel

USER = settings.AUTH_USER_MODEL


class RelationshipShare(UUIDPrimaryKeyModel, TimeStampedModel):
    """One relationship shared with one person (§5.4). Sharing a relationship
    never exposes the rest of the owner's network, nor the private notes."""

    relationship = models.ForeignKey("social.SocialRelationship", on_delete=models.CASCADE, related_name="shares")
    account = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="social_shares")
    include_interactions = models.BooleanField(default=False)
    expires_on = models.DateField(null=True, blank=True)
    granted_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    revoked_at = models.DateTimeField(null=True, blank=True)


class RelationshipEvent(UUIDPrimaryKeyModel, TimeStampedModel):
    """Every change to a relationship, with who made it (§10)."""

    relationship = models.ForeignKey("social.SocialRelationship", on_delete=models.CASCADE, related_name="events")
    actor = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=64)
    changes = models.JSONField(default=dict, blank=True)
    note = models.TextField(blank=True)
    on_behalf_of = models.ForeignKey("identity.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["created_at"]


class RelationshipReminder(UUIDPrimaryKeyModel, TimeStampedModel):
    """A follow-up, call, visit, birthday or other reminder (§12)."""

    relationship = models.ForeignKey("social.SocialRelationship", on_delete=models.CASCADE, related_name="reminders")
    created_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    assigned_to = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="social_reminders")
    title = models.CharField(max_length=255)
    kind = models.CharField(max_length=32, default="follow_up")
    due_on = models.DateField()
    repeat = models.CharField(max_length=16, default="none")  # none | weekly | monthly | yearly
    completed_at = models.DateTimeField(null=True, blank=True)
    notified_on = models.DateField(null=True, blank=True)
    task_id = models.UUIDField(null=True, blank=True)
    cancelled = models.BooleanField(default=False)

    class Meta:
        ordering = ["due_on"]


class InstitutionRepresentative(UUIDPrimaryKeyModel, TimeStampedModel):
    """Who represents an institution, family or business in the relationship.
    A change of representative ends the old row rather than overwriting it (§8.2)."""

    relationship = models.ForeignKey("social.SocialRelationship", on_delete=models.CASCADE, related_name="representatives")
    name = models.CharField(max_length=255)
    person = models.ForeignKey("identity.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    role = models.CharField(max_length=128, blank=True)
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)
    recorded_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-starts_on", "-created_at"]


RESPONSIBILITY_CATEGORIES = [
    "property_access", "property_supervision", "key_custody", "document_custody", "record_safeguarding",
    "emergency_assistance", "emergency_contact", "family_representation", "business_representation", "witness",
    "collection_delivery", "confidential_instructions", "event_coordination", "other",
]


class TrustedResponsibility(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    """A specific duty entrusted to a person or organisation (§9). An internal
    operational record, never legal authority, and never a trust rating."""

    class Status(models.TextChoices):
        PROPOSED = "proposed", "Proposed"
        AUTHORISED = "authorised", "Authorised, awaiting acceptance"
        ACTIVE = "active", "Active"
        UNDER_REVIEW = "under_review", "Under review"
        COMPLETED = "completed", "Completed"
        REVOKED = "revoked", "Revoked"
        DECLINED = "declined", "Declined"
        REASSIGNED = "reassigned", "Reassigned"
        EXPIRED = "expired", "Expired"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="trusted_responsibilities")
    reference = models.CharField(max_length=16, blank=True)
    category = models.CharField(max_length=32)
    custom_label = models.CharField(max_length=128, blank=True)
    scope = models.TextField()
    responsible_account = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="trusted_responsibilities")
    responsible_name = models.CharField(max_length=255, blank=True)  # an external person or organisation
    relationship = models.ForeignKey("social.SocialRelationship", null=True, blank=True, on_delete=models.SET_NULL, related_name="responsibilities")
    related_type = models.CharField(max_length=32, blank=True)  # property | business | event | document | other
    related_id = models.CharField(max_length=64, blank=True)
    related_label = models.CharField(max_length=255, blank=True)
    personal = models.BooleanField(default=False)  # entrusted by an individual about their own affairs
    proposed_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    authorised_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    authorised_at = models.DateTimeField(null=True, blank=True)
    starts_on = models.DateField(null=True, blank=True)
    expires_on = models.DateField(null=True, blank=True)
    review_on = models.DateField(null=True, blank=True)
    conditions = models.TextField(blank=True)
    evidence_document_id = models.UUIDField(null=True, blank=True)
    requires_acceptance = models.BooleanField(default=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    may_delegate = models.BooleanField(default=False)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="delegations")
    replaced_by = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="replaces")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PROPOSED, db_index=True)
    completion_notes = models.TextField(blank=True)
    history = models.JSONField(default=list, blank=True)
    expiry_warned_on = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class ResponsibilityIncident(UUIDPrimaryKeyModel, TimeStampedModel):
    responsibility = models.ForeignKey(TrustedResponsibility, on_delete=models.CASCADE, related_name="incidents")
    reported_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    description = models.TextField()


SENSITIVE_CATEGORIES = [
    "business_dispute", "conflict_of_interest", "financial_disagreement", "formal_complaint", "documented_misconduct",
    "safety_concern", "personal_dispute", "legal_conflict", "other",
]
CLASSIFICATIONS = ["firsthand", "reported", "documentary", "official_finding", "unverified_allegation", "disputed_claim"]


class SensitiveRecord(UUIDPrimaryKeyModel, TimeStampedModel):
    """A restricted relationship matter (§13). Visible only to its creator and
    people explicitly granted access, never through family administration,
    search or analytics. Statuses describe handling, not a verdict on anyone."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SUBMITTED = "submitted", "Submitted"
        UNDER_REVIEW = "under_review", "Under review"
        CONFIRMED = "confirmed", "Confirmed"
        DISPUTED = "disputed", "Disputed"
        RESOLVED = "resolved", "Resolved"
        ARCHIVED = "archived", "Archived"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="sensitive_relationship_records")
    subject = models.CharField(max_length=255)
    category = models.CharField(max_length=32)
    classification = models.CharField(max_length=32)
    description = models.TextField()
    matter_date = models.DateField(null=True, blank=True)
    people = models.ManyToManyField("identity.Person", blank=True, related_name="+")
    external_parties = models.TextField(blank=True)
    relationship = models.ForeignKey("social.SocialRelationship", null=True, blank=True, on_delete=models.SET_NULL, related_name="sensitive_records")
    source = models.TextField(blank=True)
    purpose = models.TextField(blank=True)
    evidence_document_ids = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    resolution_notes = models.TextField(blank=True)
    retain_until = models.DateField(null=True, blank=True)
    history = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-created_at"]


class SensitiveAccess(UUIDPrimaryKeyModel, TimeStampedModel):
    record = models.ForeignKey(SensitiveRecord, on_delete=models.CASCADE, related_name="access")
    account = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    can_edit = models.BooleanField(default=False)
    can_review = models.BooleanField(default=False)
    can_export = models.BooleanField(default=False)
    granted_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    revoked_at = models.DateTimeField(null=True, blank=True)


class SensitiveAccessLog(UUIDPrimaryKeyModel, TimeStampedModel):
    record = models.ForeignKey(SensitiveRecord, on_delete=models.CASCADE, related_name="access_log")
    account = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=32)

    class Meta:
        ordering = ["-created_at"]


HANDOVER_PARTS = ["basic", "context", "history", "interactions", "follow_ups", "responsibilities", "instructions", "private_notes"]


class HandoverDesignation(UUIDPrimaryKeyModel, TimeStampedModel):
    """The owner names one relationship, a recipient, what to release and when (§15)."""

    class Status(models.TextChoices):
        DESIGNATED = "designated", "Designated"
        RELEASED = "released", "Released"
        CANCELLED = "cancelled", "Cancelled"

    relationship = models.ForeignKey("social.SocialRelationship", on_delete=models.CASCADE, related_name="handovers")
    owner = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    recipient = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="social_handovers")
    replacement = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    parts = models.JSONField(default=list)
    condition = models.CharField(max_length=16)  # death | incapacity | other
    condition_detail = models.TextField(blank=True)
    instructions = models.TextField(blank=True)
    effective_from = models.DateField(null=True, blank=True)
    expires_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DESIGNATED)
    released_at = models.DateTimeField(null=True, blank=True)
    released_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    released_to = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    release_evidence = models.TextField(blank=True)
    snapshot = models.JSONField(default=dict, blank=True)
