"""Background jobs in plain words, for the Records tab and the issues list: what each one does, how often it should
run, and how its newest run ended. Names and outcomes only."""

from __future__ import annotations

import datetime

from celery.schedules import crontab
from django.conf import settings
from django.db.models import Count, Max, Min, Q
from django.utils import timezone

from .models import JobRun

DAY = datetime.timedelta(hours=24)
GRACE = datetime.timedelta(minutes=10)
CUT_OFF_AFTER = datetime.timedelta(hours=1)  # no job runs this long: a restart ended it
STATE_ORDER = {"failed": 0, "never": 1, "late": 1, "waiting": 2, "ok": 3}

NAMES = {
    "send_monthly_summaries_task": "Monthly report summaries",
    "business_daily_task": "Business reminders",
    "event_reminders_task": "Event reminders",
    "sync_google_calendars_task": "Google Calendar",
    "sync_google_link_task": "Google Calendar, one person",
    "contacts_daily_task": "Contact reminders",
    "directory_daily_task": "Subscription renewals",
    "documents_daily_task": "Documents past their keeping date",
    "education_daily_task": "School reminders",
    "finance_daily_task": "Money reminders",
    "governance_daily_task": "Office terms and rules",
    "households_daily_task": "Household routines",
    "publish_scheduled_announcements": "Scheduled announcements",
    "record_health_snapshot_task": "Service checks",
    "nightly_backup_task": "Nightly backup",
    "places_daily_task": "Requests and handovers",
    "deals_daily_task": "Deal reminders",
    "property_daily_task": "Property reminders",
    "social_daily_task": "Birthdays and traditions",
    "tasks_daily_task": "Task reminders",
    "task_time_reminders_task": "Reminders for tasks with a time",
    "advance_vault_succession_task": "Vault handovers",
    "welfare_emergencies_task": "Emergency follow-ups",
    "escalate_waiting_approvals_task": "Approvals waiting too long",
    "expire_overdue_approvals_task": "Expired approvals",
    "check_decision_chains_task": "Decision history check",
    "overdue_emergency_reviews_task": "Emergency reviews overdue",
    "purge_assistant_conversations_task": "Old FamilyAI chats removed",
    "advance_assistant_task": "FamilyAI task steps",
    "run_chat_ai": "Answering @ai in a chat",
    "run_assistant_job": "FamilyAI background work",
    "sweep_assistant_tasks_task": "FamilyAI tasks",
    "read_for_memories_task": "FamilyAI memory",
    "sweep_briefings_task": "FamilyAI briefings",
    "sweep_memories_task": "FamilyAI memory catch-up",
    "expire_oversight_votes_task": "Expired oversight votes",
    "expire_recovery_codes_task": "Expired recovery codes",
    "assign_two_step_deadlines_task": "Two-step sign-in reminders",
    "end_guardianship_at_coming_of_age_task": "Guardianships that end at 18",
    "expire_private_access_votes_task": "Expired private access votes",
    "deliver_due_notifications": "Scheduled notifications",
    "send_external_delivery": "Emails and push notifications sent",
    "send_security_email_task": "Security emails",
    "retry_queued_deliveries": "Unsent notifications tried again",
    "archive_old_notifications": "Old notifications archived",
}


def plain_name(task: str) -> str:
    last = task.rsplit(".", 1)[-1]
    return NAMES.get(last) or last.removesuffix("_task").replace("_", " ").capitalize()


def _every(schedule) -> datetime.timedelta:
    """How often it runs: a plain wait in seconds, or set times spread over the day."""
    if isinstance(schedule, crontab):
        return DAY / (len(schedule.hour) * len(schedule.minute))
    return datetime.timedelta(seconds=schedule)


def _schedule() -> dict[str, datetime.timedelta]:
    return {entry["task"]: _every(entry["schedule"]) for entry in settings.CELERY_BEAT_SCHEDULE.values()}


def _state(last: JobRun | None, last_at, every, recording_since) -> str:
    now = timezone.now()
    if last is not None and last.status == JobRun.Status.FAILED:
        return "failed"
    if every is None:
        return "ok"
    limit = 2 * every + GRACE
    if last_at is None:
        return "never" if recording_since and recording_since < now - limit else "waiting"
    return "late" if last_at < now - limit else "ok"


def summary() -> list[dict]:
    """One row per job, the ones that need attention first."""
    since = timezone.now() - DAY
    counts = {row["task_name"]: row for row in JobRun.objects.order_by().values("task_name").annotate(
        last_at=Max("started_at"),
        runs=Count("id", filter=Q(started_at__gte=since)),
        failures=Count("id", filter=Q(started_at__gte=since, status=JobRun.Status.FAILED)),
    )}
    recording_since = JobRun.objects.aggregate(first=Min("started_at"))["first"]
    schedule = _schedule()
    rows = []
    for task in {*schedule, *counts}:
        count = counts.get(task, {})
        finished = (JobRun.objects.filter(task_name=task).exclude(status=JobRun.Status.STARTED)
                    .order_by("-started_at").first() if count else None)
        every = schedule.get(task)
        last_at = count.get("last_at")
        rows.append({
            "task": task,
            "name": plain_name(task),
            "every_seconds": int(every.total_seconds()) if every else None,
            "state": _state(finished, last_at, every, recording_since),
            "last_run_at": last_at,
            "error": finished.error if finished and finished.status == JobRun.Status.FAILED else "",
            "runs_24h": count.get("runs", 0),
            "failures_24h": count.get("failures", 0),
        })
    return sorted(rows, key=lambda r: (STATE_ORDER[r["state"]], r["name"].lower()))


def shown_status(run: JobRun) -> str:
    """A run that never finished was cut off, for example by an update of the server; it isn't still going."""
    if run.status == JobRun.Status.STARTED and run.started_at < timezone.now() - CUT_OFF_AFTER:
        return "cut_off"
    return run.status
