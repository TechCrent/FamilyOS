"""Workflow registration foundations only.

Batch 8 product decisions remain deferred:
workflow creation authority, automation, sharing, offline/undo,
failure/compensation policies are not implemented here.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.departments import DEPARTMENT_CHOICES
from apps.platform.common.models import SoftArchiveModel, TimeStampedModel, UUIDPrimaryKeyModel


class WorkflowDefinition(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    """Registered workflow template metadata, not an execution engine."""

    code = models.CharField(max_length=128, unique=True)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    owning_department = models.CharField(max_length=8, choices=DEPARTMENT_CHOICES)
    participating_departments = models.JSONField(default=list, blank=True)
    # Opaque definition payload reserved for future approved builder semantics.
    definition = models.JSONField(default=dict, blank=True)
    version = models.PositiveIntegerField(default=1)
    is_enabled = models.BooleanField(default=False)
    notes = models.TextField(
        blank=True,
        default=(
            "Registration foundation only. Execution, automation, sharing and "
            "compensation policies deferred pending Batch 8."
        ),
    )
    registered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="registered_workflows",
    )

    class Meta:
        ordering = ["owning_department", "title"]


class WorkflowInstance(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    """Coordination shell for future parent workflows.

    Does not execute departmental operations. Status tracking only.
    """

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        REGISTERED = "registered", "Registered"
        # Batch 8: a person completes every step; nothing runs by itself.
        ACTIVE = "active", "In progress"
        DONE = "done", "Done"
        STOPPED = "stopped", "Stopped"
        CANCELLED = "cancelled", "Cancelled"

    family_group = models.ForeignKey(
        "families.FamilyGroup",
        on_delete=models.CASCADE,
        related_name="workflow_instances",
    )
    definition = models.ForeignKey(
        WorkflowDefinition,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="instances",
    )
    title = models.CharField(max_length=255)
    status = models.CharField(
        max_length=32, choices=Status.choices, default=Status.DRAFT
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="workflow_instances_created",
    )
    parent_approval = models.ForeignKey(
        "approvals.ApprovalRequest",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="workflow_instances",
    )
    metadata = models.JSONField(default=dict, blank=True)


class WorkflowStep(UUIDPrimaryKeyModel, TimeStampedModel):
    """One step of a running workflow (Batch 8.4-8.7). The template (templates.py) says what the step is;
    this records where it stands, who did it, and the record it produced, if any."""

    class Status(models.TextChoices):
        WAITING = "waiting", "Waiting for earlier steps"
        READY = "ready", "Ready"
        WAITING_APPROVAL = "waiting_approval", "Waiting for approval"
        DONE = "done", "Done"
        SKIPPED = "skipped", "Not needed"
        REFUSED = "refused", "Refused"
        CANCELLED = "cancelled", "Cancelled"

    instance = models.ForeignKey(WorkflowInstance, on_delete=models.CASCADE, related_name="steps")
    key = models.CharField(max_length=64)
    position = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.WAITING)
    done_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    done_at = models.DateTimeField(null=True, blank=True)
    linked_type = models.CharField(max_length=64, blank=True)
    linked_id = models.CharField(max_length=64, blank=True)
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["position"]
        constraints = [models.UniqueConstraint(fields=["instance", "key"], name="uniq_workflow_step")]
