from celery import shared_task


@shared_task
def property_daily_task() -> dict:
    """Rent charges up to today, overdue preventive maintenance, and insurance end reminders."""
    from .services import property_daily

    return property_daily()
