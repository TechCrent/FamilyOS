"""D04 Contacts Directory foundations.

Global contact identities are reusable. Ownership is separate and hybrid:
personal (private by default), family, business, or institutional.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.models import SoftArchiveModel, TimeStampedModel, UUIDPrimaryKeyModel


class ContactIdentity(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    class IdentityType(models.TextChoices):
        PERSON = "person", "Person"
        BUSINESS = "business", "Business"
        GOVERNMENT = "government", "Government agency"
        EDUCATION = "education", "Educational institution"
        RELIGIOUS = "religious", "Religious institution"
        NGO = "ngo", "NGO / foundation"
        COMMUNITY = "community", "Community organisation"
        ASSOCIATION = "association", "Professional association"
        OTHER = "other", "Other"

    display_name = models.CharField(max_length=255)
    identity_type = models.CharField(
        max_length=32, choices=IdentityType.choices, default=IdentityType.PERSON
    )
    # Optional link to platform Person when the contact is also a known person.
    linked_person = models.ForeignKey(
        "identity.Person",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="contact_identities",
    )
    notes = models.TextField(blank=True)
    # Stage 2 (§4.3): names, references, source, verification, merges.
    legal_name = models.CharField(max_length=255, blank=True)
    aliases = models.JSONField(default=list, blank=True)
    description = models.TextField(blank=True)
    website = models.CharField(max_length=255, blank=True)
    registration_reference = models.CharField(max_length=128, blank=True)
    source = models.CharField(max_length=255, blank=True)
    verification_status = models.CharField(max_length=24, default="reported")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    merged_into = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="merged_identities")
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["display_name"]
        indexes = [models.Index(fields=["display_name"])]

    def __str__(self) -> str:
        return self.display_name


class ContactRecord(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    """Owned contact entry referencing a reusable identity."""

    class OwnershipType(models.TextChoices):
        PERSONAL = "personal", "Personal"
        FAMILY = "family", "Family"
        BUSINESS = "business", "Business"
        INSTITUTIONAL = "institutional", "Institutional"

    identity = models.ForeignKey(
        ContactIdentity, on_delete=models.PROTECT, related_name="records"
    )
    ownership_type = models.CharField(
        max_length=32, choices=OwnershipType.choices, db_index=True
    )
    owner_account = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="personal_contacts",
        help_text="Set for personal ownership.",
    )
    family_group = models.ForeignKey(
        "families.FamilyGroup",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="family_contacts",
        help_text="Set for family ownership.",
    )
    # Business/institution owner IDs deferred until D06 entities exist.
    external_owner_ref = models.CharField(max_length=128, blank=True)
    is_emergency = models.BooleanField(default=False)
    is_important = models.BooleanField(default=False)
    category = models.CharField(max_length=64, blank=True)
    visibility_notes = models.TextField(blank=True)
    # Stage 2 (§5, §6, §11, §16, §17).
    owner_person = models.ForeignKey("identity.Person", null=True, blank=True, on_delete=models.PROTECT, related_name="owned_contacts")
    business = models.ForeignKey("businesses.Business", null=True, blank=True, on_delete=models.CASCADE, related_name="contacts")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    responsible_account = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    categories = models.JSONField(default=list, blank=True)
    tags = models.JSONField(default=list, blank=True)
    organisation_name = models.CharField(max_length=255, blank=True)
    title = models.CharField(max_length=128, blank=True)
    occupation = models.CharField(max_length=128, blank=True)
    preferred_method = models.CharField(max_length=24, blank=True)
    communication_restrictions = models.TextField(blank=True)
    availability = models.TextField(blank=True)
    instructions = models.TextField(blank=True)
    shared_notes = models.TextField(blank=True)
    private_notes = models.TextField(blank=True)
    emergency_kind = models.CharField(max_length=32, blank=True)
    emergency_priority = models.PositiveSmallIntegerField(null=True, blank=True)
    verification_status = models.CharField(max_length=24, default="reported")
    last_verified_on = models.DateField(null=True, blank=True)
    review_every_days = models.PositiveIntegerField(null=True, blank=True)
    next_review_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=16, default="active")
    inactive_reason = models.CharField(max_length=255, blank=True)
    document_ids = models.JSONField(default=list, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["ownership_type", "family_group"]),
            models.Index(fields=["owner_account", "ownership_type"]),
        ]


class ContactChannel(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    record = models.ForeignKey(
        ContactRecord, on_delete=models.CASCADE, related_name="channels"
    )
    channel_type = models.CharField(
        max_length=32,
        choices=[
            ("phone", "Phone"),
            ("mobile", "Mobile"),
            ("email", "Email"),
            ("whatsapp", "WhatsApp"),
            ("other", "Other"),
        ],
    )
    value = models.CharField(max_length=255)
    label = models.CharField(max_length=64, blank=True)
    is_primary = models.BooleanField(default=False)
    is_sensitive = models.BooleanField(
        default=False,
        help_text="Sensitive channels require additional permission for family contacts.",
    )
    # Stage 2 (§7.3, §10).
    source = models.CharField(max_length=255, blank=True)
    verification_status = models.CharField(max_length=24, default="reported")
    verified_at = models.DateTimeField(null=True, blank=True)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    is_preferred = models.BooleanField(default=False)
    valid_from = models.DateField(null=True, blank=True)
    valid_until = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=16, default="current")  # current | proposed | outdated | incorrect
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    replaces = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="replaced_by")
    reason = models.CharField(max_length=255, blank=True)


class ContactAddress(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    record = models.ForeignKey(
        ContactRecord, on_delete=models.CASCADE, related_name="addresses"
    )
    label = models.CharField(max_length=64, blank=True)
    line1 = models.CharField(max_length=255)
    line2 = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=128, blank=True)
    region = models.CharField(max_length=128, blank=True)
    postal_code = models.CharField(max_length=32, blank=True)
    country = models.CharField(max_length=64, blank=True)
    is_sensitive = models.BooleanField(default=False)
    # Stage 2 (§8).
    category = models.CharField(max_length=24, default="office")
    area = models.CharField(max_length=128, blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    source = models.CharField(max_length=255, blank=True)
    verification_status = models.CharField(max_length=24, default="reported")
    valid_from = models.DateField(null=True, blank=True)
    valid_until = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=16, default="current")
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")


from .models_stage2 import (  # noqa: E402,F401
    ContactCollection,
    ContactHistory,
    ContactImport,
    ContactIntroduction,
    ContactShare,
    IdentityMergeRecord,
    OrganisationRepresentative,
)
