"""D18 daily reminders (spec §6.1, §17, rule 12).

Add this to CELERY_BEAT_SCHEDULE in config/settings.py:

    "directory-daily": {
        "task": "apps.departments.directory.tasks.directory_daily_task",
        "schedule": 60.0 * 60 * 24,
    },
"""

from celery import shared_task


@shared_task
def directory_daily_task() -> dict:
    """Remind subscription owners of a renewal or trial end within 14 days, once.

    The reminder is not confirmation of payment or of renewal.
    """
    from .services import send_due_reminders

    return send_due_reminders()
