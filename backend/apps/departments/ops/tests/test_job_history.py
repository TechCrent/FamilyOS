"""Slimmer database: worked job runs are kept 2 days, failed ones 14, the newest success of every
job always, and the Overview's job list still tells the truth."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.ops import jobs, services
from apps.departments.ops.models import JobRun

pytestmark = pytest.mark.django_db
OK, FAILED, STARTED = JobRun.Status.SUCCEEDED, JobRun.Status.FAILED, JobRun.Status.STARTED


def _run(task, status, days_ago, hours=0):
    return JobRun.objects.create(task_name=task, status=status, celery_id=f"{task}{days_ago}{hours}{status}",
                                 started_at=timezone.now() - datetime.timedelta(days=days_ago, hours=hours))


def test_worked_runs_go_after_two_days_and_failed_after_fourteen():
    recent, old_ok, recent_fail, old_fail, cut_off = (
        _run("a", OK, 1), _run("a", OK, 3), _run("a", FAILED, 10), _run("a", FAILED, 15), _run("a", STARTED, 5))
    services.trim_job_history()
    kept = set(JobRun.objects.values_list("id", flat=True))
    assert kept == {recent.id, recent_fail.id}
    assert old_ok.id not in kept and old_fail.id not in kept and cut_off.id not in kept


def test_the_newest_success_of_each_job_is_always_kept():
    only = _run("quiet", OK, 40)
    older = _run("quiet", OK, 50)
    _run("busy", OK, 0)
    other = _run("monthly", OK, 30)
    services.trim_job_history()
    kept = set(JobRun.objects.values_list("id", flat=True))
    assert only.id in kept and other.id in kept and older.id not in kept


def test_it_deletes_in_batches(monkeypatch):
    monkeypatch.setattr(services, "JOB_DELETE_BATCH", 3)
    for hours in range(10):
        _run("a", OK, 5, hours)
    _run("a", OK, 0)
    assert services.trim_job_history() == 10
    assert JobRun.objects.count() == 1


def test_the_job_list_still_tells_the_truth_with_the_short_history():
    _run("apps.x.tasks.finance_daily_task", OK, 30)  # kept as the newest success, though it is old
    _run("apps.x.tasks.tasks_daily_task", OK, 3)
    _run("apps.x.tasks.tasks_daily_task", FAILED, 1)
    services.trim_job_history()
    rows = {r["task"]: r for r in jobs.summary()}
    assert rows["apps.x.tasks.finance_daily_task"]["last_run_at"] is not None  # shows when it last worked
    assert rows["apps.x.tasks.tasks_daily_task"]["state"] == "failed"
