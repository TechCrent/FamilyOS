from celery import shared_task


@shared_task
def send_monthly_summaries_task() -> int:
    """Daily (D19 Phase 5); sends on the 1st: each person's picked reports, run for them."""
    from .planning import send_monthly_summaries

    return send_monthly_summaries()
