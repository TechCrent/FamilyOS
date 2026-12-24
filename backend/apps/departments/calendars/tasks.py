from celery import shared_task


@shared_task
def event_reminders_task() -> int:
    """Send event reminders that have come due (D08 §14.1)."""
    from .planning import send_event_reminders

    return send_event_reminders()
