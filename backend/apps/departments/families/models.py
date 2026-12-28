"""D02 Family and Members Management, foundational models.

Full genealogy, archive and evidence modules will expand later.
This foundation supports multi-family isolation for the whole platform.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.platform.common.models import SoftArchiveModel, TimeStampedModel, UUIDPrimaryKeyModel


class FamilyGroup(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    slug = models.SlugField(max_length=64, unique=True)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    history = models.TextField(blank=True)
    status = models.CharField(
        max_length=32,
        choices=[
            ("active", "Active"),
            ("inactive", "Inactive"),
            ("archived", "Archived"),
        ],
        default="active",
        db_index=True,
    )
    settings = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class FamilyBranch(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    family_group = models.ForeignKey(
        FamilyGroup, on_delete=models.CASCADE, related_name="branches"
    )
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    parent_branch = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="child_branches",
    )

    class Meta:
        ordering = ["name"]
        unique_together = [("family_group", "name")]

    def __str__(self) -> str:
        return f"{self.family_group.name} / {self.name}"


class FamilyMembership(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    """Membership of a Person in a FamilyGroup.

    Distinct from application permissions and account status.
    """

    class MembershipStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        ACTIVE = "active", "Active"
        INACTIVE = "inactive", "Inactive"
        SUSPENDED = "suspended", "Suspended"
        DECEASED = "deceased", "Deceased"
        ARCHIVED = "archived", "Archived"

    family_group = models.ForeignKey(
        FamilyGroup, on_delete=models.CASCADE, related_name="memberships"
    )
    person = models.ForeignKey(
        "identity.Person",
        on_delete=models.PROTECT,
        related_name="family_memberships",
    )
    branch = models.ForeignKey(
        FamilyBranch,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="memberships",
    )
    status = models.CharField(
        max_length=32,
        choices=MembershipStatus.choices,
        default=MembershipStatus.PENDING,
        db_index=True,
    )
    joined_on = models.DateField(null=True, blank=True)
    left_on = models.DateField(null=True, blank=True)
    is_temporary = models.BooleanField(default=False)
    is_honorary = models.BooleanField(default=False)
    notes = models.TextField(blank=True)
    # Descriptive family role (e.g. "elder", "head of branch"). Never an
    # application permission: those live in apps.platform.authz (§3.3).
    family_role = models.CharField(max_length=128, blank=True)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="requested_memberships",
    )
    review_note = models.TextField(blank=True)
    # Added on one person's word: a green dot on the tree until someone else confirms it (confirmations.py).
    needs_confirmation = models.BooleanField(default=False)
    confirmed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    confirmed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["family_group", "person"],
                name="uniq_family_person_membership",
            )
        ]
        indexes = [
            models.Index(fields=["family_group", "status"]),
        ]

    def __str__(self) -> str:
        return f"{self.person_id} in {self.family_group_id} ({self.status})"


class FamilyMembershipEvent(UUIDPrimaryKeyModel, TimeStampedModel):
    membership = models.ForeignKey(
        FamilyMembership, on_delete=models.CASCADE, related_name="events"
    )
    event_type = models.CharField(max_length=64)
    from_status = models.CharField(max_length=32, blank=True)
    to_status = models.CharField(max_length=32, blank=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="membership_events",
    )
    reason = models.TextField(blank=True)
    occurred_at = models.DateTimeField(default=timezone.now)
    metadata = models.JSONField(default=dict, blank=True)


# Genealogy / life-event foundations (same app for Django discovery).
from .models_relationships import FamilyLifeEvent, FamilyRelationship  # noqa: E402
from .models_life_status import LifeStatusReport  # noqa: E402,F401
from .models_stage2 import (  # noqa: E402,F401
    ArchiveCollection,
    ArchiveItem,
    ArchiveRevision,
    Evidence,
    GedcomImport,
    HistoricalAccount,
    HistoricalAccountNote,
    IdentityCorrection,
    IdentityMerge,
    RecordPhoto,
    RestrictionRequest,
    VerificationEvent,
)
