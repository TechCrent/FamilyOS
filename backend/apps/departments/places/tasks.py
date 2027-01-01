from celery import shared_task


@shared_task
def places_daily_task() -> dict:
    """Daily: replace approvers who left, move handovers on, close old requests, deletions that go ahead, erase after 30 days."""
    from .daily import places_daily

    return places_daily()
