from celery import shared_task

MORNING = 7


@shared_task
def tasks_daily_task() -> dict:
    """Create the next occurrence of repeating tasks, then send due-date,
    overdue and escalation reminders (D09 §7.2-7.3, §14)."""
    from zoneinfo import ZoneInfo

    from django.conf import settings
    from django.utils import timezone

    from .work import generate_occurrences, send_reminders

    # The job runs every hour; a day's reminders come in its morning, not just after midnight.
    morning = timezone.now().astimezone(ZoneInfo(settings.HOME_TIME_ZONE)).hour >= MORNING
    return {"occurrences": generate_occurrences(), "reminders": send_reminders() if morning else 0}


@shared_task
def task_time_reminders_task() -> int:
    """Remind people of tasks that have a due time."""
    from .work import send_timed_reminders

    return send_timed_reminders()
