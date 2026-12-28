from celery import shared_task


@shared_task
def record_health_snapshot_task() -> str:
    """Run every health check and keep the result (D20 §10). Scheduled by beat."""
    from .checks import overall
    from .services import run_from_worker

    return overall(run_from_worker())
