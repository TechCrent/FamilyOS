from celery import shared_task

from .authority import end_guardianship_at_coming_of_age


@shared_task
def end_guardianship_at_coming_of_age_task() -> int:
    """Daily: end guardian delegations over people who have turned 18."""
    ended = end_guardianship_at_coming_of_age()
    # Children's early money access closes at 18 too (finance plan, Part A).
    from apps.departments.finance.services import end_child_money_at_18

    end_child_money_at_18()
    return ended


@shared_task
def expire_private_access_votes_task() -> int:
    """Every 15 minutes: close private-access votes past their deadline and tell the requester."""
    from .private_access import expire_open_requests

    return expire_open_requests()
