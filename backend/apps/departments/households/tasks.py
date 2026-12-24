from celery import shared_task


@shared_task
def households_daily_task() -> dict:
    """Open routine and checklist work, mark misses, and send household reminders."""
    from .operations import checklists_daily, routines_daily, utility_reading_tasks, warranty_reminders

    out = routines_daily()
    out.update(checklists_daily())
    out.update(warranty_reminders())
    out.update(utility_reading_tasks())
    return out
