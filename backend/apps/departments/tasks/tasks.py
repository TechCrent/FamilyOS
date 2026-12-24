from celery import shared_task


@shared_task
def tasks_daily_task() -> dict:
    """Create the next occurrence of repeating tasks, then send due-date,
    overdue and escalation reminders (D09 §7.2-7.3, §14)."""
    from .work import generate_occurrences, send_reminders

    return {"occurrences": generate_occurrences(), "reminders": send_reminders()}