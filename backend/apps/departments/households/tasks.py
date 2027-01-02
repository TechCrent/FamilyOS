from celery import shared_task


@shared_task
def households_daily_task() -> dict:
    """Open routine and checklist work, mark misses, and send household reminders."""
    from .handoff import roles_ran_out
    from .operations import checklists_daily, routines_daily, utility_reading_tasks, warranty_reminders
    from .home_asks import close_stale
    from .repairs import repairs_daily

    out = {**roles_ran_out(), **routines_daily()}
    out.update(checklists_daily())
    out.update(warranty_reminders())
    out.update(utility_reading_tasks())
    out.update(repairs_daily())
    out.update(close_stale())
    return out
