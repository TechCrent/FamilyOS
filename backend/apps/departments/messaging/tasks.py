from celery import shared_task


@shared_task
def publish_scheduled_announcements() -> int:
    """Post announcements whose publishing time has come (D10 §8.2)."""
    from .features import publish_due

    return publish_due()
