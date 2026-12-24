from celery import shared_task


@shared_task
def contacts_daily_task():
    from .services import contacts_daily

    return contacts_daily()
