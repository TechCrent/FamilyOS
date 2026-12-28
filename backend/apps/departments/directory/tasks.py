"""D18 daily reminders (spec §6.1, §17, rule 12). Scheduled in config/settings.py."""

from celery import shared_task


@shared_task
def directory_daily_task() -> dict:
    """Remind subscription owners of a renewal or trial end within 14 days, once.

    The reminder is not confirmation of payment or of renewal.
    """
    from .services import send_due_reminders

    return send_due_reminders()
