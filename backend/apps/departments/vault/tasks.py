from celery import shared_task


@shared_task
def advance_vault_succession_task() -> int:
    """End waiting periods, expire offers, and pass ownership after an incapacity."""
    from .succession import advance

    return advance()
