"""Shared approval interface and integration foundations.

Owning departments remain authoritative for their approval processes.
D01 provides unified queues and coordination; it does not replace departmental rules.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.platform.common.departments import DEPARTMENT_CHOICES
from apps.platform.common.models import SoftArchiveModel, TimeStampedModel, UUIDPrimaryKeyModel


class ApprovalPolicy(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    family_group = models.ForeignKey(
        "families.FamilyGroup",
        on_delete=models.CASCADE,
        related_name="approval_policies",
    )
    department = models.CharField(max_length=8, choices=DEPARTMENT_CHOICES, db_index=True)
    code = models.CharField(max_length=64)
    name = models.CharField(max_length=255)
    version = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField(default=True)
    # Model types: sequential, parallel, unanimous, majority, quorum, conditional, threshold
    decision_model = models.CharField(max_length=64, default="sequential")
    definition = models.JSONField(default=dict, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["family_group", "department", "code", "version"],
                name="uniq_approval_policy_version",
            )
        ]


class ApprovalRequest(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SUBMITTED = "submitted", "Submitted"
        IN_REVIEW = "in_review", "In Review"
        CLARIFICATION = "clarification", "Clarification"
        CONDITIONALLY_APPROVED = "conditionally_approved", "Conditionally Approved"
        PARTIALLY_APPROVED = "partially_approved", "Partially Approved"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        RETURNED = "returned", "Returned"
        WITHDRAWN = "withdrawn", "Withdrawn"
        EXPIRED = "expired", "Expired"
        EMERGENCY_APPROVED = "emergency_approved", "Emergency Approved"
        CLOSED = "closed", "Closed"

    family_group = models.ForeignKey(
        "families.FamilyGroup",
        on_delete=models.CASCADE,
        related_name="approval_requests",
    )
    department = models.CharField(max_length=8, choices=DEPARTMENT_CHOICES, db_index=True)
    policy = models.ForeignKey(
        ApprovalPolicy,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="requests",
    )
    policy_version = models.PositiveIntegerField(default=1)
    title = models.CharField(max_length=255)
    summary = models.TextField(blank=True)
    status = models.CharField(
        max_length=32, choices=Status.choices, default=Status.DRAFT, db_index=True
    )
    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="approval_requests_created",
    )
    source_object_type = models.CharField(max_length=128, blank=True)
    source_object_id = models.CharField(max_length=64, blank=True)
    request_version = models.PositiveIntegerField(default=1)
    parent_request = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="child_requests",
        help_text="Cross-department parent workflow coordination.",
    )
    deadline_at = models.DateTimeField(null=True, blank=True)
    is_emergency = models.BooleanField(default=False)
    emergency_justification = models.TextField(blank=True)
    requires_retrospective_review = models.BooleanField(default=False)
    metadata = models.JSONField(default=dict, blank=True)
    # A9: an emergency approval (welfare only) is reviewed by another approver within 7 days.
    review_due_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_outcome = models.CharField(max_length=16, blank=True)  # "confirmed" | "concern"
    review_note = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["family_group", "status"]),
            models.Index(fields=["department", "status"]),
        ]


class ApprovalStep(UUIDPrimaryKeyModel, TimeStampedModel):
    request = models.ForeignKey(
        ApprovalRequest, on_delete=models.CASCADE, related_name="steps"
    )
    sequence = models.PositiveIntegerField(default=1)
    name = models.CharField(max_length=255, blank=True)
    mode = models.CharField(
        max_length=32,
        choices=[
            ("sequential", "Sequential"),
            ("parallel", "Parallel"),
        ],
        default="sequential",
    )
    status = models.CharField(max_length=32, default="pending")
    required_approvals = models.PositiveIntegerField(default=1)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["sequence", "created_at"]


class ApprovalDecision(UUIDPrimaryKeyModel, TimeStampedModel):
    class Decision(models.TextChoices):
        APPROVE = "approve", "Approve"
        REJECT = "reject", "Reject"
        RETURN = "return", "Return"
        ABSTAIN = "abstain", "Abstain"
        CONDITIONAL = "conditional", "Conditional"
        PARTIAL = "partial", "Partial"
        ESCALATE = "escalate", "Escalate"
        DELEGATE = "delegate", "Delegate"
        REASSIGN = "reassign", "Reassign"

    request = models.ForeignKey(
        ApprovalRequest, on_delete=models.CASCADE, related_name="decisions"
    )
    step = models.ForeignKey(
        ApprovalStep,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="decisions",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="approval_decisions",
    )
    decision = models.CharField(max_length=32, choices=Decision.choices)
    reason = models.TextField(blank=True)
    conditions = models.JSONField(default=list, blank=True)
    approved_components = models.JSONField(default=list, blank=True)
    # Previous decisions remain attributed; corrections create new records.
    supersedes = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="superseded_by",
    )
    content_hash = models.CharField(max_length=128, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    # A9: decided by a stand-in for this approver while they're away ("decided by X for Y").
    on_behalf_of = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                     related_name="+")
    # A9: each family's decisions form one hash chain; a nightly check recomputes it.
    chain_seq = models.PositiveBigIntegerField(null=True, blank=True)
    prev_hash = models.CharField(max_length=64, blank=True)
    record_hash = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["created_at"]


class ApprovalAssignment(UUIDPrimaryKeyModel, TimeStampedModel):
    request = models.ForeignKey(
        ApprovalRequest, on_delete=models.CASCADE, related_name="assignments"
    )
    step = models.ForeignKey(
        ApprovalStep,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="assignments",
    )
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="approval_assignments",
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="approval_assignments_made",
    )
    is_delegate = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    reason = models.TextField(blank=True)
    valid_until = models.DateTimeField(null=True, blank=True)


class ApprovalEvidence(UUIDPrimaryKeyModel, TimeStampedModel):
    request = models.ForeignKey(
        ApprovalRequest, on_delete=models.CASCADE, related_name="evidence"
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="approval_evidence_uploads",
    )
    label = models.CharField(max_length=255)
    file_asset = models.ForeignKey(
        "files.FileAsset",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="approval_evidence",
    )
    external_reference = models.CharField(max_length=512, blank=True)
    # Uploading evidence does not establish authenticity or legal sufficiency.
    verification_status = models.CharField(max_length=32, default="unverified")
    expires_at = models.DateTimeField(null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)


class ApprovalDiscussion(UUIDPrimaryKeyModel, TimeStampedModel):
    class Visibility(models.TextChoices):
        REQUESTER = "requester", "Requester-facing"
        APPROVER = "approver", "Approver deliberation"
        OBSERVER = "observer", "Observer"

    request = models.ForeignKey(
        ApprovalRequest, on_delete=models.CASCADE, related_name="discussions"
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="approval_discussion_messages",
    )
    visibility = models.CharField(max_length=32, choices=Visibility.choices)
    body = models.TextField()
    metadata = models.JSONField(default=dict, blank=True)


class DecisionChainHead(models.Model):
    """The last link of a family's decision chain, saved with each new decision, so a removed last decision is
    noticed too."""

    family_group = models.OneToOneField("families.FamilyGroup", on_delete=models.CASCADE, primary_key=True,
                                        related_name="+")
    seq = models.PositiveBigIntegerField(default=0)
    hash = models.CharField(max_length=64, blank=True)
    checked_at = models.DateTimeField(null=True, blank=True)
    broken_at_seq = models.PositiveBigIntegerField(null=True, blank=True)
    alerted_at = models.DateTimeField(null=True, blank=True)


class ApprovalDelegation(UUIDPrimaryKeyModel, TimeStampedModel):
    """Someone decides your approvals for a set time while you're away. You still can too."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    delegator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="approval_delegations_given")
    delegate = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="approval_delegations_held")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    reason = models.CharField(max_length=255, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-starts_at"]

    def is_active(self, at=None) -> bool:
        at = at or timezone.now()
        return self.ended_at is None and self.starts_at <= at < self.ends_at


class ApprovalWatcher(UUIDPrimaryKeyModel, TimeStampedModel):
    """Sees a request and its decisions; can't decide or join the approvers' discussion."""

    request = models.ForeignKey(ApprovalRequest, on_delete=models.CASCADE, related_name="watchers")
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["request", "account"], name="uniq_approval_watcher")]


class ApprovalCondition(UUIDPrimaryKeyModel, TimeStampedModel):
    """A condition set by a conditional approval. The request reads "Approved, conditions open" until each is
    ticked off with proof."""

    request = models.ForeignKey(ApprovalRequest, on_delete=models.CASCADE, related_name="condition_items")
    decision = models.ForeignKey(ApprovalDecision, null=True, on_delete=models.SET_NULL, related_name="+")
    text = models.CharField(max_length=500)
    met_at = models.DateTimeField(null=True, blank=True)
    met_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    proof_note = models.TextField(blank=True)
    proof_document_id = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["created_at"]
