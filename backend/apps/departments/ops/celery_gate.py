"""While the service is paused no background task does work.

Every task runs through this base class (config/celery.py sets it as the app's Task class). When paused, a
task that a worker or the scheduler starts is skipped: it returns at once, does nothing and is acknowledged.
A task called directly in code (not through a worker) is not touched.

Skipping is safe for every task this system has, decided per kind:
- Scheduled (beat) tasks are sweeps over the database. Beat doesn't catch up on missed runs, so they simply
  carry on at their next tick, with nothing duplicated.
- One-off tasks (an email or push to send, an assistant job to run, a memory to read) each have a row in the
  database and a scheduled sweep that picks up whatever is still waiting: queued deliveries
  (retry_queued_deliveries), assistant jobs and tasks (sweep_assistant_tasks_task), conversations to read
  (sweep_memories_task). Re-sending the one-off as well would send twice, so it is not re-sent.
- The one one-off with no row is the security email (a sign-in or reset notice). A late one is worse than
  none, so it is dropped.

If the state can't be read the task runs (pause.is_paused never raises).
"""

from __future__ import annotations

import logging

from celery import Task

logger = logging.getLogger("apps.departments.ops.pause")


class PausableTask(Task):
    def __call__(self, *args, **kwargs):
        # Started by a worker, the scheduler or an eager call, the running request says so; a plain call in code doesn't.
        if not self.request.called_directly:
            from .pause import is_paused

            if is_paused():
                logger.warning("Service paused: task %s skipped", self.name)
                return None
        return super().__call__(*args, **kwargs)
