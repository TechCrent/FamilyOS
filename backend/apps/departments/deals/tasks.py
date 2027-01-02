from celery import shared_task


@shared_task
def deals_daily_task() -> dict:
    """Daily: remind whoever runs a deal that is about to end, ends today, or is past its end."""
    from .daily import deals_daily

    return deals_daily()
