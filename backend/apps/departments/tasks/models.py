"""D09 Tasks and Responsibilities, Phase 1 foundation (spec §2.2, §3, §4, §5.2-5.4, §15, §26).

Ownership and assignment are different things (§3.1, §24 rules 1-2): a task
belongs to its owner (a person, the family, a business, a property or a legal
entity) and is carried out by its assignee. A completion claim is not a
verified completion (§4.2, §24 rule 5), and nobody reviews or verifies their
own claim (§15.3).

Multiple assignees, acceptance/rejection workflows, deadlines and reminders,
recurrence, subtasks, dependencies and projects belong to later phases (§26).
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.models import SoftArchiveModel, TimeStampedModel, UUIDPrimaryKeyModel


class TaskCategory(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    """Configurable categories (§5.2). System categories have no family."""

    family_group = models.ForeignKey(
        "families.FamilyGroup", null=True, blank=True, on_delete=models.CASCADE, related_name="task_categories"
    )
    code = models.SlugField(max_length=64)
    name = models.CharField(max_length=255)
    is_system = models.BooleanField(default=False)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["family_group", "code"], name="uniq_task_category")]

    def __str__(self) -> str:
        return self.name


class Task(UUIDPrimaryKeyModel, TimeStampedModel):
    class Kind(models.TextChoices):  # §2.2
        TASK = "task", "Task (reaches an outcome)"
        RESPONSIBILITY = "responsibility", "Responsibility (ongoing)"
        MILESTONE = "milestone", "Milestone (a point to reach)"

    class DeadlineKind(models.TextChoices):  # §7.1
        TARGET = "target", "Target date"
        MANDATORY = "mandatory", "Mandatory deadline"

    class OwnerType(models.TextChoices):  # §3.1
        PERSONAL = "personal", "An individual"
        FAMILY = "family", "The family group"
        BUSINESS = "business", "A business"
        PROPERTY = "property", "A property"
        LEGAL_ENTITY = "legal_entity", "A legal entity"
        HOUSEHOLD = "household", "A household"  # last: projects only ever use the first two

    class Priority(models.TextChoices):  # §5.3
        CRITICAL = "critical", "Critical"
        HIGH = "high", "High"
        NORMAL = "normal", "Medium"
        LOW = "low", "Low"
        OPTIONAL = "optional", "Optional"

    class Status(models.TextChoices):  # §4.1
        DRAFT = "draft", "Draft"
        PROPOSED = "proposed", "Proposed"
        AWAITING_ASSIGNMENT = "awaiting_assignment", "Awaiting assignment"
        ASSIGNED = "assigned", "Assigned"
        ACCEPTED = "accepted", "Accepted"
        IN_PROGRESS = "in_progress", "In progress"
        ON_HOLD = "on_hold", "On hold"
        BLOCKED = "blocked", "Blocked"
        UNDER_REVIEW = "under_review", "Under review (completion claimed)"
        COMPLETED = "completed", "Completed"
        VERIFIED = "verified", "Verified"
        REJECTED = "rejected", "Completion rejected"
        CANCELLED = "cancelled", "Cancelled"
        ARCHIVED = "archived", "Archived"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="tasks")
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.TASK)
    responsibility = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="generated_tasks",
        help_text="The ongoing responsibility this task was raised under, if any.",
    )
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    expected_outcome = models.TextField(blank=True)
    completion_criteria = models.TextField(blank=True)
    category = models.ForeignKey(
        TaskCategory, null=True, blank=True, on_delete=models.SET_NULL, related_name="tasks"
    )
    priority = models.CharField(max_length=16, choices=Priority.choices, default=Priority.NORMAL)
    due_date = models.DateField(null=True, blank=True)
    # An optional time of day on the due date (develop-readiness R3): overdue from that time, not the next day.
    due_time = models.TimeField(null=True, blank=True)
    # Phase 2
    start_date = models.DateField(null=True, blank=True)
    deadline_kind = models.CharField(max_length=16, choices=DeadlineKind.choices, default=DeadlineKind.TARGET)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="subtasks")
    project = models.ForeignKey("Project", null=True, blank=True, on_delete=models.SET_NULL, related_name="tasks")
    series = models.ForeignKey("TaskSeries", null=True, blank=True, on_delete=models.SET_NULL, related_name="occurrences")
    reminder_days = models.JSONField(default=list, blank=True, help_text="Days before the due date to remind, e.g. [3, 1, 0].")
    # For a task with a due time: whole minutes before it. Null: the usual times (notifications/lead.py). []: none.
    reminder_minutes = models.JSONField(null=True, blank=True, default=None)
    reminders_snoozed_until = models.DateField(null=True, blank=True)
    block_resolver = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
        help_text="Who can clear the blocker (§8.2).",
    )
    status = models.CharField(
        max_length=24, choices=Status.choices, default=Status.AWAITING_ASSIGNMENT, db_index=True
    )
    status_before_archive = models.CharField(max_length=24, blank=True)

    owner_type = models.CharField(max_length=16, choices=OwnerType.choices)
    owner_person = models.ForeignKey(
        "identity.Person", null=True, blank=True, on_delete=models.PROTECT, related_name="owned_tasks"
    )
    owner_object_id = models.CharField(max_length=64, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="tasks_created"
    )
    # Where the task came from (§3.2): a department and, optionally, a record.
    originating_department = models.CharField(max_length=8, default="D09")
    source_object_type = models.CharField(max_length=64, blank=True)
    source_object_id = models.CharField(max_length=64, blank=True)

    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="tasks_assigned"
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    assigned_at = models.DateTimeField(null=True, blank=True)

    # Household work for someone who can't open the app (a driver, a cleaner): whoever has the task sees it is for them.
    for_person = models.ForeignKey("identity.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    requires_verification = models.BooleanField(
        default=False, help_text="Completion must be reviewed by someone other than the claimant (§4.2)."
    )
    completion_claimed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    completion_claimed_at = models.DateTimeField(null=True, blank=True)
    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
        help_text="Who accepted the completion (the reviewer, or the claimant when no review is needed).",
    )
    completed_at = models.DateTimeField(null=True, blank=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["family_group", "status"]),
            models.Index(fields=["family_group", "assignee"]),
        ]

    def __str__(self) -> str:
        return self.title


class TaskChange(UUIDPrimaryKeyModel, TimeStampedModel):
    """Task history (§15.4): every change, with before/after values and the
    reason. Reopening adds to it and never erases earlier completions (§4.3)."""

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="history")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=32)
    changes = models.JSONField(default=dict, blank=True)
    reason = models.TextField(blank=True)

    class Meta:
        ordering = ["created_at"]



class TaskParticipant(UUIDPrimaryKeyModel, TimeStampedModel):
    """Everyone involved beyond the lead assignee (§6.3). The task's owner stays
    accountable; the lead assignee (Task.assignee) does the work."""

    class Role(models.TextChoices):
        # The task is for several people: Task.assignee is the first of them, these are the rest.
        # Any one of them may do it, and it is then done for all. Set through assigning, never as a helper.
        ASSIGNEE = "assignee", "One of the people it's for"
        SUPPORT = "support", "Supporting assignee"
        REVIEWER = "reviewer", "Reviewer"
        VERIFIER = "verifier", "Verifier"
        WATCHER = "watcher", "Kept informed"

    class Response(models.TextChoices):
        PENDING = "pending", "Not yet answered"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="participants")
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="task_participations")
    role = models.CharField(max_length=16, choices=Role.choices)
    response = models.CharField(max_length=16, choices=Response.choices, default=Response.PENDING)
    response_reason = models.TextField(blank=True)
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["role", "created_at"]
        constraints = [models.UniqueConstraint(fields=["task", "account", "role"], name="uniq_task_participant_role")]


class ChecklistItem(UUIDPrimaryKeyModel, TimeStampedModel):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="checklist")
    text = models.CharField(max_length=255)
    position = models.PositiveSmallIntegerField(default=0)
    done_at = models.DateTimeField(null=True, blank=True)
    done_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["position", "created_at"]


class TaskDependency(UUIDPrimaryKeyModel, TimeStampedModel):
    """Finish-to-start: `task` can't start or be completed until `depends_on`
    is done (§8.1). Cycles are refused."""

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="dependencies")
    depends_on = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="dependents")
    note = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["task", "depends_on"], name="uniq_task_dependency")]


class TaskComment(UUIDPrimaryKeyModel, TimeStampedModel):
    class Kind(models.TextChoices):
        COMMENT = "comment", "Comment"
        QUESTION = "question", "Question / clarification"
        PROGRESS = "progress", "Progress update"

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.COMMENT)
    body = models.TextField()

    class Meta:
        ordering = ["created_at"]


class TaskSeries(UUIDPrimaryKeyModel, TimeStampedModel):
    """A repeating task (§7.2). Each occurrence is its own Task; missed ones
    stay overdue rather than being replaced (§7.3, rule 7)."""

    class Frequency(models.TextChoices):
        DAILY = "daily", "Daily"
        WEEKLY = "weekly", "Weekly"
        MONTHLY = "monthly", "Monthly"
        YEARLY = "yearly", "Yearly"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="task_series")
    frequency = models.CharField(max_length=8, choices=Frequency.choices)
    interval = models.PositiveSmallIntegerField(default=1)
    first_due = models.DateField()
    weekdays = models.JSONField(default=list, db_default=[], blank=True, help_text="0 = Monday to 6 = Sunday; empty = the first day's weekday.")
    until = models.DateField(null=True, blank=True)
    template = models.JSONField(default=dict, help_text="Fields each new occurrence starts from.")
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")


class TaskReminderLog(UUIDPrimaryKeyModel, TimeStampedModel):
    """One row per reminder sent, so none is sent twice."""

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="reminder_log")
    kind = models.CharField(max_length=16)  # before | overdue | escalation
    key = models.CharField(max_length=32)  # e.g. "before:1:2026-11-20"

    class Meta:
        constraints = [models.UniqueConstraint(fields=["task", "key"], name="uniq_task_reminder")]


class Project(UUIDPrimaryKeyModel, TimeStampedModel):
    """Collective work (§9). Members and the manager see the project and its
    tasks; family projects are also visible to collective-task viewers."""

    class Status(models.TextChoices):
        PLANNING = "planning", "Planning"
        ACTIVE = "active", "Active"
        ON_HOLD = "on_hold", "On hold"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="task_projects")
    name = models.CharField(max_length=255)
    objective = models.TextField(blank=True)
    owner_type = models.CharField(max_length=16, choices=Task.OwnerType.choices[:2], default="personal")
    owner_person = models.ForeignKey("identity.Person", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    manager = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="managed_projects")
    members = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="task_projects")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    start_date = models.DateField(null=True, blank=True)
    target_date = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["name"]
