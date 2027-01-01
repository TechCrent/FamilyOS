"""Repeating tasks on chosen weekdays, and a repeat set while the task is made."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.tasks import services as ts
from apps.departments.tasks import work
from apps.departments.tasks.models import Task, TaskSeries
from apps.departments.tasks.tests.test_tasks_phase2 import _client, _grant, _member
from apps.platform.common.exceptions import ValidationPlatformError

pytestmark = pytest.mark.django_db
D = datetime.date
MON = D(2027, 3, 1)  # a Monday


@pytest.fixture
def ama(family_group):
    return _member("ama", family_group)


def _made(account, family_group, due, **kw):
    return ts.create_task(account=account, family_group=family_group, title="Bins", due_date=due, **kw)


def _dates(series):
    return [o.due_date for o in series.occurrences.order_by("due_date")]


def _walk(series, count):
    """Finish each occurrence in turn, as the next one is made when one is done."""
    for _ in range(count):
        latest = series.occurrences.order_by("-due_date").first()
        Task.objects.filter(id=latest.id).update(status="completed")
        assert work.ensure_next_occurrence(series, today=latest.due_date) is not None
    return _dates(series)


def test_weekdays_run_across_weeks_and_first_day_counts(family_group, ama):
    task = _made(ama, family_group, D(2027, 3, 2))  # a Tuesday, not a chosen day
    series = work.make_recurring(account=ama, task=task, frequency="weekly", weekdays=[4, 0])
    assert series.weekdays == [0, 4]
    assert _walk(series, 4) == [D(2027, 3, 2), D(2027, 3, 5), D(2027, 3, 8), D(2027, 3, 12), D(2027, 3, 15)]


def test_every_second_week_on_two_days(family_group, ama):
    series = work.make_recurring(account=ama, task=_made(ama, family_group, MON), frequency="weekly", interval=2, weekdays=[0, 2])
    assert _walk(series, 3) == [MON, D(2027, 3, 3), D(2027, 3, 15), D(2027, 3, 17)]


def test_last_day_is_included_and_then_it_stops(family_group, ama):
    series = work.make_recurring(account=ama, task=_made(ama, family_group, MON), frequency="weekly", weekdays=[0, 3], until=D(2027, 3, 8))
    assert _walk(series, 2) == [MON, D(2027, 3, 4), D(2027, 3, 8)]
    latest = series.occurrences.order_by("-due_date").first()
    Task.objects.filter(id=latest.id).update(status="completed")
    assert work.ensure_next_occurrence(series, today=latest.due_date) is None
    series.refresh_from_db()
    assert not series.is_active


def test_forever_has_no_last_day(family_group, ama):
    series = work.make_recurring(account=ama, task=_made(ama, family_group, MON), frequency="weekly", weekdays=[0])
    assert series.until is None and len(_walk(series, 30)) == 31


def test_the_31st_in_february_uses_the_last_day(family_group, ama):
    series = work.make_recurring(account=ama, task=_made(ama, family_group, D(2027, 1, 31)), frequency="monthly")
    assert _walk(series, 3) == [D(2027, 1, 31), D(2027, 2, 28), D(2027, 3, 31), D(2027, 4, 30)]


def test_no_weekdays_behaves_as_before(family_group, ama):
    series = work.make_recurring(account=ama, task=_made(ama, family_group, D(2027, 3, 3)), frequency="weekly", interval=2)
    assert series.weekdays == [] and _walk(series, 2)[1:] == [D(2027, 3, 17), D(2027, 3, 31)]


def test_a_missed_occurrence_stays_open_and_only_one_is_made(family_group, ama):
    task = _made(ama, family_group, timezone.localdate() - datetime.timedelta(days=20))
    series = work.make_recurring(account=ama, task=task, frequency="daily", weekdays=None)
    assert work.ensure_next_occurrence(series) is not None
    assert series.occurrences.count() == 2
    task.refresh_from_db()
    assert task.status not in work.CLOSED


def test_bad_repeats_are_refused(family_group, ama):
    task = _made(ama, family_group, MON)
    for kw in ({"frequency": "daily", "weekdays": [1]}, {"frequency": "weekly", "weekdays": [7]},
               {"frequency": "weekly", "weekdays": ["Mon"]}, {"frequency": "weekly", "until": MON - datetime.timedelta(days=1)}):
        with pytest.raises(ValidationPlatformError):
            work.make_recurring(account=ama, task=task, **kw)
    assert not TaskSeries.objects.exists()


# --- while creating -----------------------------------------------------------------------------


def _post(c, **extra):
    return c.post("/api/v1/tasks/", {"title": "Bins", "due_date": "2027-03-02", **extra}, format="json")


def test_create_with_a_repeat(family_group, ama):
    c = _client("ama", family_group)
    r = _post(c, repeat={"frequency": "weekly", "interval": 1, "weekdays": [0, 4], "until": "2027-06-01"})
    assert r.status_code == 201, r.content
    body = r.json()
    assert body["series_id"] and "undo" in body
    s = TaskSeries.objects.get()
    assert (s.frequency, s.interval, s.weekdays, s.until, s.first_due) == ("weekly", 1, [0, 4], D(2027, 6, 1), D(2027, 3, 2))
    detail = c.get(f"/api/v1/tasks/{body['id']}/").json()["series"]
    assert detail["weekdays"] == [0, 4] and detail["frequency"] == "weekly"


def test_a_bad_repeat_makes_no_task(family_group, ama):
    c = _client("ama", family_group)
    assert _post(c, repeat={"frequency": "daily", "weekdays": [1]}).status_code == 400
    assert _post(c, repeat={"frequency": "fortnightly"}).status_code == 400
    assert c.post("/api/v1/tasks/", {"title": "No date", "repeat": {"frequency": "daily"}}, format="json").status_code == 400
    assert not Task.objects.exists() and not TaskSeries.objects.exists()


def test_create_without_repeat_is_unchanged(family_group, ama):
    r = _post(_client("ama", family_group))
    assert r.status_code == 201 and r.json()["series_id"] is None and not TaskSeries.objects.exists()


def test_a_proposal_cannot_repeat(family_group, ama):
    _member("kofi", family_group)
    r = _post(_client("kofi", family_group), owner_type="family", repeat={"frequency": "daily"})
    assert r.status_code == 400
    assert not Task.objects.exists() and not TaskSeries.objects.exists()


def test_a_family_manager_can_repeat_a_family_task(family_group, ama):
    _grant(ama, family_group, ts.PERM_MANAGE_COLLECTIVE)
    r = _post(_client("ama", family_group), owner_type="family", repeat={"frequency": "daily"})
    assert r.status_code == 201 and TaskSeries.objects.count() == 1


def test_undo_removes_the_series_too(family_group, ama):
    from apps.platform.common.undo import undo

    r = _post(_client("ama", family_group), repeat={"frequency": "daily"}).json()
    undo(account=ama, token=r["undo"])
    assert not Task.objects.exists() and not TaskSeries.objects.exists()


def test_deleting_one_occurrence_keeps_a_series_that_has_others(family_group, ama):
    series = work.make_recurring(account=ama, task=_made(ama, family_group, MON), frequency="daily")
    _walk(series, 1)
    series.occurrences.order_by("due_date").first().delete()
    assert TaskSeries.objects.filter(id=series.id).exists()


def test_repeat_later_takes_weekdays(family_group, ama):
    c = _client("ama", family_group)
    t = _post(c).json()
    r = c.post(f"/api/v1/tasks/{t['id']}/repeat/", {"frequency": "weekly", "weekdays": [2]}, format="json")
    assert r.status_code == 201 and TaskSeries.objects.get().weekdays == [2]
    t2 = _post(c).json()
    r = c.post(f"/api/v1/tasks/{t2['id']}/repeat/", {"frequency": "weekly"}, format="json")  # an old phone
    assert r.status_code == 201 and r.json()["series"]["weekdays"] == []


def test_subtasks_are_not_copied_to_the_next_occurrence(family_group, ama):
    r = _post(_client("ama", family_group), subtasks=[{"title": "Sort"}], repeat={"frequency": "daily"}).json()
    series = TaskSeries.objects.get()
    _walk(series, 1)
    nxt = series.occurrences.order_by("-due_date").first()
    assert not nxt.subtasks.exists() and Task.objects.get(id=r["id"]).subtasks.count() == 1
