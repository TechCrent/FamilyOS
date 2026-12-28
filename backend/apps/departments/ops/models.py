"""D20 technical operations records.

Phase 1 stores infrastructure inventory and health history. Phases 2–4 store
releases, migration visibility, integrity notes, job runs, backup records,
technical incidents, change records and privileged-access requests.

These are records of technical facts. They do not deploy, restart, dump,
apply schema changes, or read family, finance, welfare or message content
(D20 §2.1, rules 1, 2, 4 and 17).
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel


class Status(models.TextChoices):
    OK = "ok", "Healthy"
    DEGRADED = "degraded", "Degraded"
    DOWN = "down", "Down"
    SKIPPED = "skipped", "Not checked here"
    UNKNOWN = "unknown", "Unknown"


class InfrastructureComponent(UUIDPrimaryKeyModel, TimeStampedModel):
    """D20 §4 inventory. Discovered components are kept up to date by the
    health checks; operators can also record components the checks can't see
    (a router, an off-site backup disk, a domain registration)."""

    class Kind(models.TextChoices):
        APPLICATION = "application", "Application service"
        DATABASE = "database", "Database"
        CACHE = "cache", "Cache / message broker"
        WORKER = "worker", "Background worker"
        SCHEDULER = "scheduler", "Scheduler"
        STORAGE = "storage", "File storage"
        CLIENT = "client", "Client app"
        NETWORK = "network", "Network / access"
        BACKUP = "backup", "Backup"
        EXTERNAL = "external", "External service"
        OTHER = "other", "Other"

    key = models.SlugField(max_length=64, unique=True)
    name = models.CharField(max_length=255)
    kind = models.CharField(max_length=16, choices=Kind.choices)
    environment = models.CharField(max_length=16)
    discovered = models.BooleanField(default=False, help_text="Kept up to date by the health checks.")
    version = models.CharField(max_length=64, blank=True)
    location = models.CharField(max_length=255, blank=True, help_text="Host and port or path; never credentials.")
    responsible = models.CharField(max_length=255, blank=True)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    last_status = models.CharField(max_length=16, choices=Status.choices, default=Status.UNKNOWN)
    last_checked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["kind", "name"]


class HealthSnapshot(UUIDPrimaryKeyModel):
    """One check of one component (D20 §10). Kept for HEALTH_HISTORY_DAYS."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    component_key = models.SlugField(max_length=64, db_index=True)
    status = models.CharField(max_length=16, choices=Status.choices)
    latency_ms = models.FloatField(null=True, blank=True)
    detail = models.JSONField(default=dict, blank=True)
    environment = models.CharField(max_length=16)

    class Meta:
        ordering = ["-created_at"]


class Release(UUIDPrimaryKeyModel, TimeStampedModel):
    """A deployment record (D20 §5). Creating or completing one changes this row only."""

    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        IN_PROGRESS = "in_progress", "In progress"
        COMPLETED = "completed", "Completed"
        ROLLED_BACK = "rolled_back", "Rolled back"

    version = models.CharField(max_length=64)
    environment = models.CharField(max_length=16)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PLANNED, db_index=True)
    summary = models.TextField(blank=True, help_text="What changed. Saving this does not deploy it.")
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    rollback_reason = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["-created_at"]


class IntegrityCheck(UUIDPrimaryKeyModel):
    """One read-only database integrity note (D20 §6.3). No row contents, no SQL."""

    at = models.DateTimeField(default=timezone.now, db_index=True)
    status = models.CharField(max_length=16)
    pending_migrations = models.PositiveIntegerField(default=0)
    detail = models.JSONField(default=dict, blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["-at"]


class JobRun(UUIDPrimaryKeyModel, TimeStampedModel):
    """One background task attempt (D20 §8). Task name and outcome only; never arguments."""

    class Status(models.TextChoices):
        STARTED = "started", "Started"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"

    # Nothing reads this one (the list sorts and trims on started_at), and an index on a table that is written
    # every few seconds only costs space, so it has none. celery_id keeps its index: record_job_finish finds the
    # run to close by it, on every task that ends.
    created_at = models.DateTimeField(auto_now_add=True)
    task_name = models.CharField(max_length=255)
    celery_id = models.CharField(max_length=64, blank=True, db_index=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.STARTED, db_index=True)
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)
    error = models.CharField(max_length=500, blank=True)
    retries = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-started_at"]
        indexes = [models.Index(fields=["task_name", "-started_at"], name="ops_job_name_started")]


class BackupRun(UUIDPrimaryKeyModel, TimeStampedModel):
    """A record that a backup already happened (D20 §13). Nothing here copies or reads backup bytes."""

    class Kind(models.TextChoices):
        DATABASE = "database", "Database"
        STORAGE = "storage", "Storage"
        CONFIG = "config", "Configuration"

    class Status(models.TextChoices):
        RECORDED = "recorded", "Recorded"
        VERIFIED = "verified", "Verified"
        FAILED = "failed", "Failed"
        RESTORE_TESTED = "restore_tested", "Restore tested"

    kind = models.CharField(max_length=16, choices=Kind.choices, db_index=True)
    location = models.CharField(max_length=255, help_text="Path or label. Never credentials.")
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.RECORDED, db_index=True)
    checksum = models.CharField(
        max_length=128, blank=True, help_text="Recorded by an operator. This system does not read the backup file."
    )
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["-started_at"]


class TechnicalIncident(UUIDPrimaryKeyModel, TimeStampedModel):
    """A platform incident (D20 §15). Not a welfare case, and it alerts nobody in the family."""

    class Severity(models.TextChoices):
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"
        CRITICAL = "critical", "Critical"

    class Status(models.TextChoices):
        REPORTED = "reported", "Reported"
        ACKNOWLEDGED = "acknowledged", "Acknowledged"
        INVESTIGATING = "investigating", "Investigating"
        MITIGATED = "mitigated", "Mitigated"
        RESOLVED = "resolved", "Resolved"
        REVIEWED = "reviewed", "Reviewed"

    reference = models.CharField(max_length=32, unique=True)
    severity = models.CharField(max_length=16, choices=Severity.choices)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.REPORTED, db_index=True)
    summary = models.TextField(help_text="Technical summary only. No family messages, passwords, or keys.")
    timeline = models.JSONField(default=list, blank=True)
    resolution_confirmation = models.TextField(blank=True)
    same_operator = models.BooleanField(default=False)
    reported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["-created_at"]


class ChangeRecord(UUIDPrimaryKeyModel, TimeStampedModel):
    """A proposed technical change (D20 §17). Marking it done does not apply it."""

    class Status(models.TextChoices):
        PROPOSED = "proposed", "Proposed"
        APPROVED = "approved", "Approved"
        DONE = "done", "Done"
        REJECTED = "rejected", "Rejected"

    title = models.CharField(max_length=255)
    reason = models.TextField()
    environment = models.CharField(max_length=16)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PROPOSED, db_index=True)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["-created_at"]


class PrivilegedAccessRequest(UUIDPrimaryKeyModel, TimeStampedModel):
    """A request for privileged technical access (D20 §16). It never grants family data."""

    class Status(models.TextChoices):
        REQUESTED = "requested", "Requested"
        DENIED = "denied", "Denied"
        EXPIRED = "expired", "Closed"

    purpose = models.TextField(help_text="Why access was requested. Granting it is not possible here.")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.REQUESTED, db_index=True)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["-created_at"]

class ServicePause(UUIDPrimaryKeyModel, TimeStampedModel):
    """One emergency shutdown, from the moment the service was paused to the moment it was switched back on.

    The database is the one place the state lives, so every web and worker process sees it and a restart
    doesn't lose it. At most one row is active at a time. Nothing is deleted by pausing."""

    class Ended(models.TextChoices):
        CONSOLE = "console", "Lifted from the console"
        LIFT = "lift", "Lifted with the sign-in-free form"
        COMMAND = "command", "Lifted from the server"

    active = models.BooleanField(default=True)
    started_at = models.DateTimeField(default=timezone.now)
    started_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    started_by_label = models.CharField(max_length=255, blank=True)
    reason = models.CharField(max_length=500, blank=True)
    sign_out_everyone = models.BooleanField(default=False)
    sessions_ended = models.PositiveIntegerField(default=0)
    ended_at = models.DateTimeField(null=True, blank=True)
    ended_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    ended_by_label = models.CharField(max_length=255, blank=True)
    ended_how = models.CharField(max_length=16, choices=Ended.choices, blank=True)

    class Meta:
        ordering = ["-started_at"]
        constraints = [
            # Only one pause can be on at a time, whatever two simultaneous requests do.
            models.UniqueConstraint(fields=["active"], condition=models.Q(active=True), name="ops_one_active_pause"),
        ]

