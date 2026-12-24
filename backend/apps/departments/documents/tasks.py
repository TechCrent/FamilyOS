from celery import shared_task


@shared_task
def documents_daily_task() -> int:
    """Flag documents whose retention period has ended (D11 §15). Never deletes."""
    from .lifecycle import flag_due

    return flag_due()
