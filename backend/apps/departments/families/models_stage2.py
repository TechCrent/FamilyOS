"""D02 Stage 2 records: evidence and verification history, identity
corrections and authorised merges, the family archive (with oral history),
multiple historical accounts kept side by side, and GEDCOM imports."""

from __future__ import annotations

import datetime

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.platform.common.models import SoftArchiveModel, TimeStampedModel, UUIDPrimaryKeyModel

USER = settings.AUTH_USER_MODEL


class Evidence(UUIDPrimaryKeyModel, TimeStampedModel):
    """Supporting evidence for a relationship, life event or identity detail (§3.11).

    Either a D11 document the submitter could see, or a written source citation
    (e.g. "Baptism register, St Mary's, 1932"). Evidence is never deleted.
    """

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="evidence")
    subject_type = models.CharField(max_length=32, db_index=True)  # relationship | life_event | correction
    subject_id = models.UUIDField(db_index=True)
    document_id = models.UUIDField(null=True, blank=True)
    source = models.TextField(blank=True)
    submitted_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["created_at"]


class VerificationEvent(UUIDPrimaryKeyModel, TimeStampedModel):
    """Every verification status change, with who and why (§3.11 evidence history)."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="verification_events")
    subject_type = models.CharField(max_length=32, db_index=True)
    subject_id = models.UUIDField(db_index=True)
    from_status = models.CharField(max_length=32, blank=True)
    to_status = models.CharField(max_length=32)
    actor = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    note = models.TextField(blank=True)

    class Meta:
        ordering = ["created_at"]


class IdentityCorrection(UUIDPrimaryKeyModel, TimeStampedModel):
    """A proposed correction to a person's identity details (§3.1). Applied
    corrections keep the old value, so the correction history is complete."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPLIED = "applied", "Applied"
        REJECTED = "rejected", "Rejected"
        WITHDRAWN = "withdrawn", "Withdrawn"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="identity_corrections")
    person = models.ForeignKey("identity.Person", on_delete=models.CASCADE, related_name="identity_corrections")
    field = models.CharField(max_length=64)
    old_value = models.TextField(blank=True)
    new_value = models.TextField(blank=True)
    reason = models.TextField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True)
    submitted_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    reviewed_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]


class IdentityMerge(UUIDPrimaryKeyModel, TimeStampedModel):
    """An authorised merge of a duplicate person record into another (§3.1).
    Proposed by one authorised person and approved by a different one."""

    class Status(models.TextChoices):
        PROPOSED = "proposed", "Proposed"
        COMPLETED = "completed", "Completed"
        REJECTED = "rejected", "Rejected"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="identity_merges")
    keep = models.ForeignKey("identity.Person", on_delete=models.PROTECT, related_name="+")
    duplicate = models.ForeignKey("identity.Person", on_delete=models.PROTECT, related_name="+")
    reason = models.TextField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PROPOSED, db_index=True)
    proposed_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    decided_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True)
    summary = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]


ARCHIVE_CATEGORIES = [
    "photograph", "video", "audio", "historical_document", "letter", "biography", "story",
    "event", "tradition", "genealogy_evidence", "publication", "oral_history",
]
DIGITISATION = ["not_digitised", "in_progress", "digitised", "born_digital", "not_applicable"]


class ArchiveCollection(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    """A named collection. Ordinary collections are open to active members;
    restricted ones only to the people named, the curator and archive managers (§6)."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="archive_collections")
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    restricted = models.BooleanField(default=False)
    allowed_people = models.ManyToManyField("identity.Person", blank=True, related_name="+")
    curator = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["family_group", "name"], name="uniq_archive_collection_name")]


class ArchiveItem(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    """One archive item: a photograph, letter, story, interview and so on (§3.9, §3.10).
    The file itself (if any) stays a D11 document under D11's own access rules."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="archive_items")
    collection = models.ForeignKey(ArchiveCollection, null=True, blank=True, on_delete=models.SET_NULL, related_name="items")
    category = models.CharField(max_length=32, db_index=True)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    tags = models.JSONField(default=list, blank=True)
    date = models.DateField(null=True, blank=True)
    date_precision = models.CharField(max_length=16, default="exact")
    date_text = models.CharField(max_length=128, blank=True)
    document_id = models.UUIDField(null=True, blank=True)
    people = models.ManyToManyField("identity.Person", blank=True, related_name="archive_items")
    branch = models.ForeignKey("families.FamilyBranch", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    life_event = models.ForeignKey("families.FamilyLifeEvent", null=True, blank=True, on_delete=models.SET_NULL, related_name="archive_items")
    contributor = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    source = models.TextField(blank=True)
    physical_location = models.CharField(max_length=255, blank=True)
    custodian = models.ForeignKey("identity.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    digitisation_status = models.CharField(max_length=32, default="not_applicable")
    # Oral history (§3.10).
    interview_date = models.DateField(null=True, blank=True)
    subjects = models.TextField(blank=True)
    transcript = models.TextField(blank=True)
    # Item-level restriction (in addition to a restricted collection).
    restricted = models.BooleanField(default=False)
    allowed_people = models.ManyToManyField("identity.Person", blank=True, related_name="+")
    downloads_allowed = models.BooleanField(default=True)

    class Meta:
        ordering = ["-created_at"]


class ArchiveRevision(UUIDPrimaryKeyModel, TimeStampedModel):
    """The item's descriptive details before each edit (§3.9 version history)."""

    item = models.ForeignKey(ArchiveItem, on_delete=models.CASCADE, related_name="revisions")
    snapshot = models.JSONField(default=dict)
    actor = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-created_at"]


class RestrictionRequest(UUIDPrimaryKeyModel, TimeStampedModel):
    """A contributor's or depicted person's request to restrict material about
    them (§6). The item is restricted at once while an archive manager decides."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        UPHELD = "upheld", "Upheld"
        LIFTED = "lifted", "Lifted"

    item = models.ForeignKey(ArchiveItem, on_delete=models.CASCADE, related_name="restriction_requests")
    requested_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    reason = models.TextField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    decided_by = models.ForeignKey(USER, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True)


class HistoricalAccount(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    """One contributor's account of a person or event. Accounts are never
    edited into each other: a conflicting account is a new record (§3.10)."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="historical_accounts")
    person = models.ForeignKey("identity.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="historical_accounts")
    life_event = models.ForeignKey("families.FamilyLifeEvent", null=True, blank=True, on_delete=models.SET_NULL, related_name="historical_accounts")
    title = models.CharField(max_length=255)
    text = models.TextField()
    source = models.TextField(blank=True)
    contributor = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    narrator = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["created_at"]


class RecordPhoto(UUIDPrimaryKeyModel, TimeStampedModel):
    """A photo on an archive item or a family story. Seen by exactly those who may see that record; the
    record's own checks run on every fetch (record_photos.py). Two stored copies: full size and a small preview."""

    item = models.ForeignKey(ArchiveItem, null=True, blank=True, on_delete=models.CASCADE, related_name="photos")
    story = models.ForeignKey(HistoricalAccount, null=True, blank=True, on_delete=models.CASCADE, related_name="photos")
    file = models.ForeignKey("files.FileAsset", on_delete=models.PROTECT, related_name="+")
    preview = models.ForeignKey("files.FileAsset", on_delete=models.PROTECT, related_name="+")
    caption = models.CharField(max_length=200, blank=True)
    position = models.PositiveSmallIntegerField(default=0)
    added_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["position", "created_at"]
        constraints = [models.CheckConstraint(
            condition=(models.Q(item__isnull=False, story__isnull=True) | models.Q(item__isnull=True, story__isnull=False)),
            name="record_photo_one_record")]


class HistoricalAccountNote(UUIDPrimaryKeyModel, TimeStampedModel):
    """A correction or contextual note attached to an account, never replacing it."""

    account = models.ForeignKey(HistoricalAccount, on_delete=models.CASCADE, related_name="notes")
    kind = models.CharField(max_length=16, default="context")  # context | correction
    text = models.TextField()
    author = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["created_at"]


class GedcomImport(UUIDPrimaryKeyModel, TimeStampedModel):
    """A GEDCOM file read for preview, then applied once (§3.12)."""

    class Status(models.TextChoices):
        PREVIEW = "preview", "Preview"
        APPLIED = "applied", "Applied"
        DISCARDED = "discarded", "Discarded"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="gedcom_imports")
    file_name = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PREVIEW)
    parsed = models.JSONField(default=dict)
    errors = models.JSONField(default=list)
    result = models.JSONField(default=dict, blank=True)
    uploaded_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    applied_at = models.DateTimeField(default=None, null=True, blank=True)

    @property
    def is_open(self) -> bool:
        return self.status == self.Status.PREVIEW and self.created_at > timezone.now() - datetime.timedelta(days=7)
