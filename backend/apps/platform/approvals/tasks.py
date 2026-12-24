from celery import shared_task


@shared_task
def escalate_waiting_approvals_task() -> int:
    """Hourly (Batch 9): approvals undecided for 48 h, then 72 h."""
    from .escalation import escalate_waiting

    return escalate_waiting()


@shared_task
def expire_overdue_approvals_task() -> int:
    """Hourly (A9): undecided requests past their deadline expire. Never approved by time passing."""
    from .depth import expire_overdue

    return expire_overdue()


@shared_task
def check_decision_chains_task() -> int:
    """Nightly (A9): recompute every family's decision chain; a break alerts the console."""
    from .chain import check_all

    return len(check_all())


@shared_task
def overdue_emergency_reviews_task() -> int:
    """Daily (A9): emergency approvals not reviewed within 7 days are flagged to the console."""
    from .depth import overdue_emergency_reviews

    return overdue_emergency_reviews()
