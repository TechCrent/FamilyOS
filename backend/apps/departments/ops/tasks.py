from celery import shared_task


@shared_task
def record_health_snapshot_task() -> str:
    """Run every health check and keep the result (D20 §10). Scheduled by beat."""
    from .checks import overall
    from .services import run_from_worker

    return overall(run_from_worker())


@shared_task
def nightly_backup_task() -> str:
    """Copies the database and uploaded files to the backup storage, once after each BACKUP_TIME. Asked every hour, so a
    failed night is tried again. Off until it is set up, or when BACKUP_BY_WORKER is off because another part does it."""
    from django.conf import settings

    from . import offsite

    if not settings.BACKUP_BY_WORKER or not offsite.configured():
        return "off"
    with offsite.only_one() as mine:
        kinds = offsite.due() if mine else []
        if not kinds:
            return "nothing due"
        return "done" if offsite.run(kinds=kinds) else "failed"
