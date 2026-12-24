"""D11 Documents and Records, Phase 1 foundation.

A file (the stored bytes, apps.platform.files.FileAsset) is kept separate from the
document (metadata, ownership, permissions, lifecycle) that describes it
(D11 §3, §3.4). Uploading a document does not make you its owner (§4.1), and a
document is private unless explicitly shared (§4.3). Classification labels
describe sensitivity; they never grant or deny access on their own (§5.2).
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.models import SoftArchiveModel, TimeStampedModel, UUIDPrimaryKeyModel


class DocumentCategory(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    """Configurable categories (§5.1). System categories have no family; a
    family may add its own."""

    family_group = models.ForeignKey(
        "families.FamilyGroup",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="document_categories",
    )
    code = models.SlugField(max_length=64)
    name = models.CharField(max_length=255)
    is_system = models.BooleanField(default=False)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["family_group", "code"], name="uniq_document_category")
        ]

    def __str__(self) -> str:
        return self.name


class Document(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    class Kind(models.TextChoices):
        DOCUMENT = "document", "Document"
        FORMAL_RECORD = "formal_record", "Formal record"

    class OwnerType(models.TextChoices):
        PERSONAL = "personal", "An individual"
        FAMILY = "family", "The family group"
        BUSINESS = "business", "A business"
        PROPERTY = "property", "A property"
        LEGAL_ENTITY = "legal_entity", "A legal entity"

    class Classification(models.TextChoices):
        PUBLIC = "public", "Public"
        FAMILY_SHARED = "family_shared", "Family-shared"
        RESTRICTED = "restricted", "Restricted"
        CONFIDENTIAL = "confidential", "Confidential"
        HIGHLY_CONFIDENTIAL = "highly_confidential", "Highly confidential"
        LEGALLY_RESTRICTED = "legally_restricted", "Legally restricted"

    class Status(models.TextChoices):
        # §7 states used so far.
        ACTIVE = "active", "Active"
        ARCHIVED = "archived", "Archived"
        SUPERSEDED = "superseded", "Superseded"
        PENDING_DISPOSAL = "pending_disposal", "Due for retention review"
        DISPOSED = "disposed", "Disposed"

    family_group = models.ForeignKey(
        "families.FamilyGroup", on_delete=models.CASCADE, related_name="documents"
    )
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.DOCUMENT)
    category = models.ForeignKey(
        DocumentCategory, null=True, blank=True, on_delete=models.SET_NULL, related_name="documents"
    )
    classification = models.CharField(
        max_length=24, choices=Classification.choices, default=Classification.RESTRICTED
    )
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.ACTIVE, db_index=True
    )

    # Ownership (§4): explicit and separate from who uploaded it.
    owner_type = models.CharField(max_length=16, choices=OwnerType.choices)
    owner_person = models.ForeignKey(
        "identity.Person",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="owned_documents",
        help_text="Set when owner_type is personal.",
    )
    owner_object_id = models.CharField(
        max_length=64,
        blank=True,
        help_text="Business, property or legal entity id when owned by one of those.",
    )
    custodian = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="documents_in_custody",
        help_text="Responsible for managing the document; not necessarily its owner.",
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="documents_uploaded"
    )
    originator = models.CharField(
        max_length=255, blank=True, help_text="Author or issuing organisation."
    )
    source = models.CharField(max_length=255, blank=True)
    document_date = models.DateField(null=True, blank=True)
    verification_status = models.CharField(max_length=32, default="unverified")

    file = models.ForeignKey("files.FileAsset", on_delete=models.PROTECT, related_name="documents")
    # Phase 2
    current_version = models.PositiveIntegerField(default=1)
    superseded_by = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="supersedes")
    superseded_on = models.DateField(null=True, blank=True)
    supersede_reason = models.CharField(max_length=255, blank=True)
    retain_until = models.DateField(null=True, blank=True)
    legal_hold = models.BooleanField(default=False)
    legal_hold_reason = models.CharField(max_length=500, blank=True)
    legal_hold_authority = models.CharField(max_length=255, blank=True)
    disposal_requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    disposal_reason = models.CharField(max_length=500, blank=True)
    disposed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["family_group", "owner_type"]),
            models.Index(fields=["family_group", "status"]),
        ]

    def __str__(self) -> str:
        return self.title


class DocumentTag(UUIDPrimaryKeyModel, TimeStampedModel):
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="tags")
    name = models.CharField(max_length=64, db_index=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["document", "name"], name="uniq_document_tag")
        ]


class DocumentShare(UUIDPrimaryKeyModel, TimeStampedModel):
    """An explicit grant to one account (§13). Revoking stops future access; it
    cannot recall a copy already downloaded (§13.3)."""

    class Access(models.TextChoices):
        VIEW = "view", "View and download"
        EDIT = "edit", "Edit details"

    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="shares")
    account = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="document_shares"
    )
    access = models.CharField(max_length=8, choices=Access.choices, default=Access.VIEW)
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="document_shares_granted"
    )
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["document", "account"], name="uniq_document_share")
        ]



class DocumentVersion(UUIDPrimaryKeyModel, TimeStampedModel):
    """One stored version (§8). Each keeps its own file and checksum; a new
    version never replaces an earlier one's content."""

    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="versions")
    number = models.PositiveIntegerField()
    file = models.ForeignKey("files.FileAsset", on_delete=models.PROTECT, related_name="document_versions")
    checksum_sha256 = models.CharField(max_length=64)
    summary = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    restored_from = models.PositiveIntegerField(null=True, blank=True)
    scan_status = models.CharField(max_length=16, default="not_scanned")  # clean | not_scanned

    class Meta:
        ordering = ["-number"]
        constraints = [models.UniqueConstraint(fields=["document", "number"], name="uniq_document_version")]


class DocumentEvent(UUIDPrimaryKeyModel, TimeStampedModel):
    """Lifecycle history people can read (§7.1); the audit chain keeps the
    tamper-evident copy."""

    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="events")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=32)
    summary = models.CharField(max_length=255)

    class Meta:
        ordering = ["-created_at"]


class RetentionRule(UUIDPrimaryKeyModel, TimeStampedModel):
    """How long documents in a category are kept before review (§15.1).
    Reaching it never deletes anything by itself."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="retention_rules")
    category = models.ForeignKey(DocumentCategory, on_delete=models.CASCADE, related_name="retention_rules")
    keep_years = models.PositiveSmallIntegerField()
    basis = models.CharField(max_length=255, help_text="Why: a law, a family decision, a practical need.")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["family_group", "category"], name="uniq_retention_rule")]


class DisposalRecord(UUIDPrimaryKeyModel, TimeStampedModel):
    """What remains after disposal: the certificate (§15.4)."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    document_id = models.UUIDField()
    title = models.CharField(max_length=255)
    versions = models.PositiveIntegerField()
    checksums = models.JSONField(default=list)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    reason = models.CharField(max_length=500)


class DocumentLink(UUIDPrimaryKeyModel, TimeStampedModel):
    """A document attached to a record in another area: a title deed to a property, a school
    result to an enrolment. The area keeps the
    record; Documents keeps the document. Removing the link never removes the document."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="links")
    record_type = models.CharField(max_length=64, help_text="The record type's registered name, e.g. Property.")
    record_id = models.CharField(max_length=64)
    kind = models.CharField(max_length=64, help_text="What the document is for this record, e.g. title_deed.")
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["document", "record_type", "record_id"], name="uniq_document_link"),
        ]
        indexes = [models.Index(fields=["family_group", "record_type", "record_id"])]
