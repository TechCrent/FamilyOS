"""Subtasks written while creating the task: all of them are made with it, or nothing is."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.tasks.models import Task
from apps.platform.notifications.models import Notification

from .test_tasks import _client
from .test_tasks_phase2 import people  # noqa: F401

pytestmark = pytest.mark.django_db
URL = "/api/v1/tasks/"


def _day(n):
    return (timezone.localdate() + datetime.timedelta(days=n)).isoformat()


def test_subtasks_are_made_with_the_task(family_group, people):
    app = _client("ama", family_group)
    r = app.post(URL, {"title": "Plan the party", "due_date": _day(5), "subtasks": [
        {"title": " Book the hall ", "assignee": "kofi", "due_date": _day(2)}, {"title": "Buy drinks"}]}, format="json")
    assert r.status_code == 201, r.content
    detail = app.get(f"{URL}{r.json()['id']}/").json()
    assert [s["title"] for s in detail["subtasks"]] == ["Book the hall", "Buy drinks"]  # in the order written
    subs = {s["title"]: s for s in detail["subtasks"]}
    assert subs["Book the hall"]["assignee"] == "kofi" and subs["Book the hall"]["due_date"] == _day(2)
    assert subs["Buy drinks"]["due_date"] == _day(5)  # the task's own date unless it has one
    assert Notification.objects.filter(recipient=people["kofi"], source_object_id=subs["Book the hall"]["id"]).exists()
    # The list says how far they've got, and a subtask says what it belongs to.
    Task.objects.filter(id=subs["Buy drinks"]["id"]).update(status="completed")
    row = next(t for t in app.get(URL).json() if t["id"] == r.json()["id"])
    assert (row["subtasks_done"], row["subtasks_total"]) == (1, 2)
    assert app.get(f"{URL}{subs['Buy drinks']['id']}/").json()["parent"] == {"id": r.json()["id"], "title": "Plan the party"}
    # Someone who only sees their subtask isn't told the name of a private task.
    assert _client("kofi", family_group).get(f"{URL}{subs['Book the hall']['id']}/").json()["parent"] is None


@pytest.mark.parametrize("subtasks", [[{"title": ""}], [{"title": "x", "assignee": "nobody-here"}], [{"title": "x", "due_date": "soon"}],
                                      "x", ["x"], [{"title": "x"}] * 21])
def test_one_wrong_subtask_and_nothing_is_made(family_group, people, subtasks):
    r = _client("ama", family_group).post(URL, {"title": "Plan the party", "subtasks": subtasks}, format="json")
    assert r.status_code == 400 and not Task.objects.exists() and not Notification.objects.exists()


def test_the_list_counts_subtasks_in_one_question(family_group, people):
    app = _client("ama", family_group)
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    def questions():
        with CaptureQueriesContext(connection) as seen:
            assert app.get(URL).status_code == 200
        return sum("parent_id" in q["sql"] and "COUNT" in q["sql"] for q in seen)

    for n in range(3):
        assert app.post(URL, {"title": f"Task {n}", "subtasks": [{"title": "A step"}]}, format="json").status_code == 201
    assert questions() == 1


def test_undoing_takes_its_subtasks_and_their_notices_too(family_group, people):
    from apps.platform.common.undo import undo

    r = _client("ama", family_group).post(URL, {"title": "Plan the party", "subtasks": [{"title": "Book the hall", "assignee": "kofi"}]}, format="json")
    assert Notification.objects.filter(recipient=people["kofi"]).exists()
    undo(account=people["ama"], token=r.json()["undo"])
    assert not Task.objects.exists() and not Notification.objects.filter(recipient=people["kofi"]).exists()


def test_the_list_counts_subtasks_in_one_question(family_group, people):
    app = _client("ama", family_group)
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    def questions():
        with CaptureQueriesContext(connection) as seen:
            assert app.get(URL).status_code == 200
        return sum("parent_id" in q["sql"] and "COUNT" in q["sql"] for q in seen)

    for n in range(3):
        assert app.post(URL, {"title": f"Task {n}", "subtasks": [{"title": "A step"}]}, format="json").status_code == 201
    assert questions() == 1
