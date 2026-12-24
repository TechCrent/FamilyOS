from celery import shared_task


@shared_task
def social_daily_task():
    from .services import social_daily

    return social_daily()
