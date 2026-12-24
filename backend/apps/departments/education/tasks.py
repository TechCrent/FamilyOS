from celery import shared_task


@shared_task
def education_daily_task():
    from .stage2 import education_daily

    return education_daily()
