from celery import shared_task


@shared_task
def expire_oversight_votes_task() -> int:
    """Close dispute and full-log votes whose deadline has passed."""
    from .oversight import expire_votes

    return expire_votes()
