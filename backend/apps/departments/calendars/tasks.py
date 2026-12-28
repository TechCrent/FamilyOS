from celery import shared_task


@shared_task
def event_reminders_task() -> int:
    """Send event reminders that have come due (D08 §14.1)."""
    from .planning import send_event_reminders

    return send_event_reminders()


@shared_task
def sync_google_calendars_task() -> int:
    """Copy for every Google Calendar link that is due (the optional two-way link; does nothing without a Google client)."""
    from . import google_sync

    count = 0
    for link_id in google_sync.due_links():
        google_sync.sync_link(link_id)
        count += 1
    return count


@shared_task
def sync_google_link_task(link_id: str) -> str:
    from . import google_sync

    return google_sync.sync_link(link_id)
