"""D04 Stage 2 records: sharing, history, collections, introductions,
organisation representatives, imports and identity merges."""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.models import SoftArchiveModel, TimeStampedModel, UUIDPrimaryKeyModel

USER = settings.AUTH_USER_MODEL
SECTIONS = ["channels", "addresses", "notes", "documents"]


class ContactShare(UUIDPrimaryKeyModel, TimeStampedModel):
    """One personal contact shared with one member, section by section (§14).
    A shared work number never implies the home address."""

    record = models.ForeignKey("contacts.ContactRecord", on_delete=models.CASCADE, related_name="shares")
    account = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="contact_shares")
    sections = models.JSONField(default=list)
    can_edit = models.BooleanField(default=False)
    expires_on = models.DateField(null=True, blank=True)
    granted_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    revoked_at = models.DateTimeField(null=True, blank=True)


class ContactHistory(UUIDPrimaryKeyModel, TimeStampedModel):
    """Who changed what, from what, why and on what source (§10.3)."""

    record = models.ForeignKey("contacts.ContactRecord", on_delete=models.CASCADE, related_name="history")
    actor = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=48)
    detail = models.JSONField(default=dict, blank=True)
    sensitive = models.BooleanField(default=False)
    on_behalf_of = models.ForeignKey("identity.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["created_at"]


class ContactCollection(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    """A named list of contacts that points at records without copying them (§12)."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="contact_collections")
    owner_account = models.ForeignKey(USER, null=True, blank=True, on_delete=models.CASCADE, related_name="contact_collections")
    shared_with_family = models.BooleanField(default=False)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    tags = models.JSONField(default=list, blank=True)
    notes = models.TextField(blank=True)
    records = models.ManyToManyField("contacts.ContactRecord", blank=True, related_name="collections")

    class Meta:
        ordering = ["name"]


class ContactIntroduction(UUIDPrimaryKeyModel, TimeStampedModel):
    """Who introduced whom, when and in what context (§16.5)."""

    owner = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    family_group = models.ForeignKey("families.FamilyGroup", null=True, on_delete=models.CASCADE, related_name="+")
    introducer = models.CharField(max_length=255)
    first = models.ForeignKey("contacts.ContactRecord", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    first_name = models.CharField(max_length=255, blank=True)
    second = models.ForeignKey("contacts.ContactRecord", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    second_name = models.CharField(max_length=255, blank=True)
    introduced_on = models.DateField(null=True, blank=True)
    context = models.TextField(blank=True)
    relationship_id = models.UUIDField(null=True, blank=True)

    class Meta:
        ordering = ["-introduced_on", "-created_at"]


class OrganisationRepresentative(UUIDPrimaryKeyModel, TimeStampedModel):
    """Representatives of an organisation contact, kept as history (§17.4)."""

    organisation = models.ForeignKey("contacts.ContactRecord", on_delete=models.CASCADE, related_name="representatives")
    representative = models.ForeignKey("contacts.ContactRecord", null=True, blank=True, on_delete=models.SET_NULL, related_name="represents")
    name = models.CharField(max_length=255)
    role = models.CharField(max_length=128, blank=True)
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)
    source = models.CharField(max_length=255, blank=True)
    recorded_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-starts_on", "-created_at"]


class ContactImport(UUIDPrimaryKeyModel, TimeStampedModel):
    """A CSV or vCard import: preview, apply, and rollback while untouched (§15.3)."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="contact_imports")
    owner = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="+")
    ownership_type = models.CharField(max_length=16, default="personal")
    file_name = models.CharField(max_length=255, blank=True)
    file_format = models.CharField(max_length=8)
    rows = models.JSONField(default=list)
    errors = models.JSONField(default=list)
    status = models.CharField(max_length=16, default="preview")  # preview | applied | rolled_back | discarded
    created_ids = models.JSONField(default=list, blank=True)
    applied_at = models.DateTimeField(null=True, blank=True)


class IdentityMergeRecord(UUIDPrimaryKeyModel, TimeStampedModel):
    """A reviewed merge of two global identities, reversible (§4.7)."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    keep = models.ForeignKey("contacts.ContactIdentity", on_delete=models.PROTECT, related_name="+")
    duplicate = models.ForeignKey("contacts.ContactIdentity", on_delete=models.PROTECT, related_name="+")
    moved_record_ids = models.JSONField(default=list)
    reason = models.TextField()
    merged_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    undone_at = models.DateTimeField(null=True, blank=True)
    undone_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    undo_reason = models.TextField(blank=True)
