from celery import shared_task


@shared_task
def business_daily_task() -> dict:
    """Licence expiry, contract end-date reminders, and external access reviews."""
    from .services import business_daily

    return business_daily()
