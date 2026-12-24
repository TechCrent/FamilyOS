"""Authorisation: family-scoped roles and permissions.

Family administrators do not automatically receive confidential departmental access.
Technical operators do not automatically receive family-content authority.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.departments import DEPARTMENT_CHOICES
from apps.platform.common.models import SoftArchiveModel, TimeStampedModel, UUIDPrimaryKeyModel


class Permission(UUIDPrimaryKeyModel, TimeStampedModel):
    code = models.CharField(max_length=128, unique=True)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    department = models.CharField(max_length=8, choices=DEPARTMENT_CHOICES, db_index=True)
    is_sensitive = models.BooleanField(default=False)

    class Meta:
        ordering = ["code"]

    def __str__(self) -> str:
        return self.code


class Role(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    """Role definitions may be system-wide templates or family-specific."""

    family_group = models.ForeignKey(
        "families.FamilyGroup",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="roles",
        help_text="Null for platform template roles.",
    )
    code = models.CharField(max_length=64)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    department = models.CharField(
        max_length=8,
        choices=DEPARTMENT_CHOICES,
        blank=True,
        help_text="Optional departmental scope for the role.",
    )
    is_system = models.BooleanField(default=False)
    permissions = models.ManyToManyField(Permission, blank=True, related_name="roles")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["family_group", "code"],
                name="uniq_role_code_per_family",
            )
        ]

    def __str__(self) -> str:
        scope = self.family_group_id or "platform"
        return f"{self.code}@{scope}"


class RoleAssignment(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    account = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="role_assignments",
    )
    family_group = models.ForeignKey(
        "families.FamilyGroup",
        on_delete=models.CASCADE,
        related_name="role_assignments",
    )
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="assignments")
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="granted_role_assignments",
    )
    valid_from = models.DateTimeField(null=True, blank=True)
    valid_until = models.DateTimeField(null=True, blank=True)
    reason = models.TextField(blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["account", "family_group"]),
        ]

    def __str__(self) -> str:
        return f"{self.account_id}:{self.role.code}@{self.family_group_id}"


class DirectPermissionGrant(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    """Exceptional direct grants; prefer role assignments."""

    account = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="direct_permission_grants",
    )
    family_group = models.ForeignKey(
        "families.FamilyGroup",
        on_delete=models.CASCADE,
        related_name="direct_permission_grants",
    )
    permission = models.ForeignKey(
        Permission, on_delete=models.CASCADE, related_name="direct_grants"
    )
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="issued_permission_grants",
    )
    valid_until = models.DateTimeField(null=True, blank=True)
    reason = models.TextField(blank=True)


# --- Shared platform primitives -----------------------------------------------
# specs/platform-delegated-authority-and-emergency-access.md.
# Departments configure these with their own scopes instead of building their
# own representative or break-glass models.


class DelegatedAuthority(UUIDPrimaryKeyModel, TimeStampedModel):
    """One person acting for another, within declared scopes (spec §2).

    Revoking it ends every scope it granted, in every department, at once.
    """

    class Basis(models.TextChoices):
        PARENTAL_AUTHORITY = "parental_authority", "Parental authority"
        LEGAL_GUARDIANSHIP = "legal_guardianship", "Legal guardianship"
        POWER_OF_ATTORNEY = "power_of_attorney", "Power of attorney"
        INFORMAL_FAMILY = "informal_family", "Informal family delegation"
        ELECTED_OFFICE = "elected_office", "Elected or appointed office"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        REVOKED = "revoked", "Revoked"
        ENDED = "ended", "Ended (reached expiry or coming of age)"

    family_group = models.ForeignKey(
        "families.FamilyGroup", on_delete=models.CASCADE, related_name="delegations"
    )
    represented = models.ForeignKey(
        "identity.Person", on_delete=models.PROTECT, related_name="delegations_received"
    )
    representative = models.ForeignKey(
        "identity.Person", on_delete=models.PROTECT, related_name="delegations_held"
    )
    basis = models.CharField(max_length=32, choices=Basis.choices)
    reason = models.TextField(blank=True)
    restricted_actions = models.JSONField(
        default=list, blank=True, help_text="Explicit denials, as 'DEPT:resource_type:action'."
    )
    evidence = models.ForeignKey(
        "files.FileAsset", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    starts_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    review_at = models.DateTimeField(null=True, blank=True)
    may_subdelegate = models.BooleanField(default=False)
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="delegations_granted"
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="delegations_approved",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    ended_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="delegations_ended",
    )
    end_reason = models.TextField(blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["representative", "status"]),
            models.Index(fields=["represented", "status"]),
        ]


class DelegatedAuthorityScope(UUIDPrimaryKeyModel, TimeStampedModel):
    """One (department, resource type, actions) scope of a delegation."""

    delegation = models.ForeignKey(
        DelegatedAuthority, on_delete=models.CASCADE, related_name="scopes"
    )
    department = models.CharField(max_length=8, choices=DEPARTMENT_CHOICES)
    resource_type = models.CharField(max_length=128)
    permitted_actions = models.JSONField(default=list)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["delegation", "department", "resource_type"],
                name="uniq_delegation_scope",
            )
        ]


class EmergencyAccessGrant(UUIDPrimaryKeyModel, TimeStampedModel):
    """Time-boxed break-glass access to one department's resources (spec §3).

    Audited when granted, never only on review; every grant needs a
    retrospective review.
    """

    class ReviewOutcome(models.TextChoices):
        APPROPRIATE = "appropriate", "Appropriate"
        INAPPROPRIATE = "inappropriate", "Inappropriate"

    family_group = models.ForeignKey(
        "families.FamilyGroup", on_delete=models.CASCADE, related_name="emergency_grants"
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="emergency_grants"
    )
    department = models.CharField(max_length=8, choices=DEPARTMENT_CHOICES)
    resource_type = models.CharField(max_length=128)
    resource_id = models.CharField(
        max_length=64, blank=True, help_text="Empty means every resource of this type."
    )
    justification = models.TextField()
    verification_method = models.CharField(max_length=128)
    starts_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="emergency_grants_revoked",
    )
    audit_record = models.ForeignKey(
        "audit.AuditRecord", null=True, on_delete=models.SET_NULL, related_name="+"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="emergency_grants_reviewed",
    )
    review_outcome = models.CharField(
        max_length=16, choices=ReviewOutcome.choices, blank=True
    )
    review_notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-starts_at"]
        indexes = [models.Index(fields=["family_group", "reviewed_at"])]


class PrivateAccessRequest(UUIDPrimaryKeyModel, TimeStampedModel):
    class Kind(models.TextChoices):
        CONSENT = "consent", "Member consent"
        VOTE = "vote", "Family vote"

    class Status(models.TextChoices):
        PENDING = "pending", "Awaiting the member"
        VOTE = "vote", "Family vote open"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        EXPIRED = "expired", "Expired"
        REVOKED = "revoked", "Revoked"

    class AccessLevel(models.TextChoices):
        VIEW = "view", "View"
        EDIT = "edit", "View and edit"

    family_group = models.ForeignKey(
        "families.FamilyGroup", on_delete=models.CASCADE, related_name="private_access_requests"
    )
    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="private_access_requests"
    )
    subject = models.ForeignKey(
        "identity.Person", on_delete=models.PROTECT, related_name="private_access_requests"
    )
    department = models.CharField(max_length=8)
    resource_type = models.CharField(max_length=128)
    resource_id = models.CharField(max_length=64, blank=True)
    reason = models.TextField()
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.CONSENT)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True)
    access_level = models.CharField(max_length=16, choices=AccessLevel.choices, default=AccessLevel.VIEW)
    is_emergency = models.BooleanField(default=False)
    objection = models.TextField(blank=True)
    # What the member chose to share (record ids); empty means the request's record, or the
    # member's whole area. Never anyone else's records.
    chosen_ids = models.JSONField(default=list, blank=True)
    # "Share all my ..." rather than records the member ticked.
    shared_all = models.BooleanField(default=False)
    # The member's reason when they refused, shown to voters if it goes to a vote.
    refusal_reason = models.TextField(blank=True)
    deadline_at = models.DateTimeField(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="private_access_decisions",
    )
    approval_request_id = models.UUIDField(null=True, blank=True, db_index=True)
    grant = models.ForeignKey(
        EmergencyAccessGrant,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="private_access_requests",
    )
    audit_record = models.ForeignKey(
        "audit.AuditRecord", null=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["family_group", "status"]),
            models.Index(fields=["subject", "status"]),
        ]
