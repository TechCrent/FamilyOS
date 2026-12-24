"""Record Celery task names and outcomes. Arguments are discarded and never stored.

No beat schedule is registered here. settings.py is left unchanged.
"""

from __future__ import annotations

_connected = False


def _task_name(sender, task) -> str:
    name = getattr(sender, "name", None) or getattr(task, "name", None) or "unknown"
    return str(name)[:255]


def _retries(sender) -> int:
    request = getattr(sender, "request", None)
    if request is None:
        return 0
    try:
        value = getattr(request, "retries", 0)
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def on_task_prerun(sender=None, task_id=None, task=None, args=None, kwargs=None, **extra):
    retries = _retries(sender)
    name = _task_name(sender, task)
    cid = "" if task_id is None else str(task_id)[:64]
    # Drop the payload before any write. Args and kwargs can carry private data.
    del args, kwargs, extra
    from .services import record_job_start

    record_job_start(name, celery_id=cid, retries=retries)


def on_task_postrun(sender=None, task_id=None, task=None, state=None, retval=None, args=None, kwargs=None, **extra):
    name = _task_name(sender, task)
    cid = "" if task_id is None else str(task_id)[:64]
    success = str(state or "") == "SUCCESS"
    del retval, args, kwargs, extra
    from .services import record_job_finish

    record_job_finish(name, celery_id=cid, success=success)


def on_task_failure(sender=None, task_id=None, exception=None, args=None, kwargs=None, einfo=None, **extra):
    name = _task_name(sender, task=None)
    # sender is the task on the failure signal.
    if sender is not None and getattr(sender, "name", None):
        name = str(sender.name)[:255]
    cid = "" if task_id is None else str(task_id)[:64]
    label = type(exception).__name__ if exception is not None else "Exception"
    del args, kwargs, einfo, extra, exception
    from .services import record_job_finish

    record_job_finish(name, celery_id=cid, success=False, error=label)


def connect() -> None:
    global _connected
    if _connected:
        return
    from celery.signals import task_failure, task_postrun, task_prerun

    task_prerun.connect(on_task_prerun, dispatch_uid="ops-job-prerun")
    task_postrun.connect(on_task_postrun, dispatch_uid="ops-job-postrun")
    task_failure.connect(on_task_failure, dispatch_uid="ops-job-failure")
    _connected = True
