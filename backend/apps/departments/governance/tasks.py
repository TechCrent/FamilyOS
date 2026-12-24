from celery import shared_task


@shared_task
def governance_daily_task() -> dict:
    """End terms that have run out (and their delegations), and bring approved
    instrument versions into force on their effective date."""
    from .proceedings import close_due
    from .services import activate_due_versions, expire_terms

    return {"terms_expired": expire_terms(), "versions_in_force": activate_due_versions(), "votes_closed": close_due()}
