from celery import shared_task


@shared_task
def expire_recovery_codes_task() -> int:
    """Approved assisted-recovery codes that weren't used in time stop working."""
    from .recovery import expire_recoveries

    return expire_recoveries()


@shared_task
def assign_two_step_deadlines_task() -> int:
    """Hourly: adults without two-step sign-in get a deadline, and one reminder a day until they turn it on."""
    from .two_step import assign_deadlines, remind_daily

    return assign_deadlines() + remind_daily()
