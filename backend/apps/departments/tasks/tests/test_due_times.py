"""R3: a task can be due at a time of day, and is overdue from then."""
import datetime

import pytest
from django.utils import timezone

from apps.departments.tasks import work
from apps.departments.tasks.models import Task
from apps.departments.tasks.tests.test_tasks_phase2 import _client, _task, people  # noqa: F401


@pytest.mark.django_db
def test_a_due_time_is_kept_shown_and_used_for_overdue(family_group, people):
    ama = _client("ama", family_group)
    now = timezone.localtime()
    r = ama.post("/api/v1/tasks/", {"title": "Call the plumber", "due_date": str(now.date()), "due_time": "07:05"},
                 format="json")
    assert r.status_code == 201, r.content
    body = r.json()
    assert body["due_time"] == "07:05"
    task = Task.objects.get(id=body["id"])

    morning = now.replace(hour=7, minute=0, second=0, microsecond=0)
    assert not work.is_overdue(task, morning)
    assert work.is_overdue(task, morning + datetime.timedelta(minutes=6))
    # Without a time it's only overdue the next day.
    task.due_time = None
    assert not work.is_overdue(task, now.replace(hour=23, minute=59))
    assert work.is_overdue(task, now + datetime.timedelta(days=1))

    r = ama.patch(f"/api/v1/tasks/{task.id}/", {"due_time": "18:30"}, format="json")
    assert r.status_code == 200 and r.json()["due_time"] == "18:30"
    assert ama.patch(f"/api/v1/tasks/{task.id}/", {"due_time": "half six"}, format="json").status_code == 400

    start = timezone.make_aware(datetime.datetime.combine(now.date(), datetime.time.min))
    rows = ama.get("/api/v1/calendar/tasks-due/", {"start": start.isoformat(),
                                                   "end": (start + datetime.timedelta(days=1)).isoformat()}).json()
    assert any(row["id"] == str(task.id) and row["due_time"] == "18:30" for row in rows)


@pytest.mark.django_db
def test_clearing_the_date_clears_the_time(family_group, people):
    ama = _client("ama", family_group)
    body = ama.post("/api/v1/tasks/", {"title": "Post the letter", "due_date": "2027-01-04", "due_time": "09:00"},
                    format="json").json()
    r = ama.patch(f"/api/v1/tasks/{body['id']}/", {"due_date": ""}, format="json")
    assert r.status_code == 200 and r.json()["due_date"] is None and r.json()["due_time"] is None


@pytest.mark.django_db
def test_the_steps_inside_a_task_say_when_they_are_overdue(family_group, people):
    """The phone and the console colour a late step red, as they do a late task."""
    from apps.departments.tasks.views import _detail

    ama = people["ama"]
    parent = _task(people, family_group, title="Paint the gate", assignee=ama)
    today = timezone.localdate()
    for title, days in (("Late", -1), ("Not yet", 3)):
        step = work.create_subtask(account=ama, parent=parent, title=title, assignee=ama)
        Task.objects.filter(pk=step.pk).update(due_date=today + datetime.timedelta(days=days))
    steps = _client("ama", family_group).get(f"/api/v1/tasks/{parent.id}/").json()["subtasks"]
    assert {s["title"]: s["overdue"] for s in steps} == {"Late": True, "Not yet": False}
