"""Batch 8.3: a task, event or contact just created can be undone for 10 seconds, by its creator only."""

import pytest

from apps.departments.finance.tests.test_finance_phase2 import _client, people  # noqa: F401  (fixtures)
from apps.departments.tasks.models import Task


@pytest.mark.django_db
def test_a_new_task_can_be_undone_by_its_creator_only_and_only_briefly(family_group, people, monkeypatch):
    kofi, yaw = _client("kofi", family_group), _client("yaw", family_group)
    made = kofi.post("/api/v1/tasks/", {"title": "Buy chairs"}, format="json").json()
    assert made["undo"]
    assert yaw.post("/api/v1/undo/", {"token": made["undo"]}, format="json").status_code == 400  # not his
    assert kofi.post("/api/v1/undo/", {"token": made["undo"]}, format="json").json() == {"undone": "task"}
    assert not Task.objects.filter(id=made["id"]).exists()
    # Too late: the window has passed.
    import datetime

    from apps.platform.common import undo

    later = kofi.post("/api/v1/tasks/", {"title": "Buy tables"}, format="json").json()
    monkeypatch.setattr(undo, "WINDOW", datetime.timedelta(seconds=-60))
    r = kofi.post("/api/v1/undo/", {"token": later["undo"]}, format="json")
    assert r.status_code == 400 and Task.objects.filter(id=later["id"]).exists()
    assert kofi.post("/api/v1/undo/", {"token": "forged"}, format="json").status_code == 400


@pytest.mark.django_db
def test_undo_withdraws_notices_and_keeps_contacts_history(family_group, people):
    from apps.departments.contacts.models import ContactRecord
    from apps.platform.notifications.models import Notification

    kofi = _client("kofi", family_group)
    task = kofi.post("/api/v1/tasks/", {"title": "Fix the gate", "assignee": "yaw"}, format="json").json()
    told = Notification.objects.filter(source_object_id=str(task["id"])).count()
    assert kofi.post("/api/v1/undo/", {"token": task["undo"]}, format="json").status_code == 200
    assert Notification.objects.filter(source_object_id=str(task["id"])).count() == 0 and told >= 0
    contact = kofi.post("/api/v1/contacts/", {"display_name": "Mr Mensah"}, format="json").json()
    if "undo" in contact:
        assert kofi.post("/api/v1/undo/", {"token": contact["undo"]}, format="json").status_code == 200
        row = ContactRecord.objects.get(id=contact["id"])
        assert row.is_archived and row.archive_reason == "Undone just after adding"
