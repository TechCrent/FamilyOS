"""The family's tasks are for every member to see, and a task can be for several people, any of whom can do it."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.tasks import services as ts
from apps.departments.tasks import work
from apps.departments.tasks.models import Task
from apps.platform.authz.services import has_permission
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

from .test_tasks import _client, _grant
from .test_tasks_phase2 import people  # noqa: F401

pytestmark = pytest.mark.django_db


def _family_task(people, fg, *for_whom, **more):
    if not has_permission(account=people["ama"], family_group=fg, permission_code=ts.PERM_MANAGE_COLLECTIVE):
        _grant(people["ama"], fg, ts.PERM_MANAGE_COLLECTIVE)
    return ts.create_task(account=people["ama"], family_group=fg, title="Paint the gate", owner_type="family",
                          assignees=[people[p] for p in for_whom], **more)


def _sees(account, fg, task):
    listed = task.id in {t.id for t in ts.visible_tasks(account=account, family_group=fg)}
    assert listed == ts.can_view(account=account, task=task)
    return listed


def test_everyone_sees_a_family_task_but_only_looks(family_group, people):
    task = _family_task(people, family_group, "kofi")
    yaw = people["yaw"]
    assert _sees(yaw, family_group, task)
    assert not any(ts.allowed_actions(account=yaw, task=task).values())
    for action in ("accept", "start", "submit"):
        with pytest.raises(PermissionDeniedError):
            ts.perform_action(account=yaw, task=task, action=action)
    with pytest.raises(PermissionDeniedError):
        ts.update_task(account=yaw, task=task, changes={"title": "x"})
    assert not _client("yaw", family_group).get("/api/v1/tasks/?mine=1").json()
    # Their own calendar feed doesn't fill up with it.
    assert task not in ts.visible_tasks(account=yaw, family_group=family_group, concerning=True)


def test_private_ones_stay_private(family_group, people):
    yaw = people["yaw"]
    assert not _sees(yaw, family_group, _family_task(people, family_group, draft=True))
    mine = ts.create_task(account=people["ama"], family_group=family_group, title="See the doctor")
    assert not _sees(yaw, family_group, mine)
    from_elsewhere = _family_task(people, family_group, source_object_type="Incident", source_object_id="1", originating_department="D15")
    assert not _sees(yaw, family_group, from_elsewhere)


def test_someone_outside_the_family_sees_none(family_group, people):
    from apps.departments.families.models import FamilyMembership

    stranger = people["outsider_in_family"]
    FamilyMembership.objects.filter(person=stranger.person).delete()
    assert not ts.can_view(account=stranger, task=_family_task(people, family_group))


def test_any_of_them_can_do_it_for_all(family_group, people):
    kofi, esi = people["kofi"], people["esi"]
    task = _family_task(people, family_group, "kofi", "esi")
    assert task.status == "assigned" and [a.username for a in ts.doers(task)] == ["kofi", "esi"]
    assert Notification.objects.filter(recipient__in=[kofi, esi], source_object_id=str(task.id)).count() == 2
    row = _client("esi", family_group).get("/api/v1/tasks/?mine=1").json()[0]
    assert row["is_mine"] and row["assignees"] == ["kofi", "esi"]
    ts.perform_action(account=esi, task=task, action="accept")
    ts.perform_action(account=esi, task=task, action="submit")
    task.refresh_from_db()
    assert task.status == "completed" and task.completed_by == esi
    assert Notification.objects.filter(recipient=kofi, title__startswith="Done by").exists()
    assert not Notification.objects.filter(recipient=esi, title__startswith="Done by").exists()
    d = _client("kofi", family_group).get(f"/api/v1/tasks/{task.id}/").json()
    assert d["completed_by"] == "esi" and d["participants"] == [] and set(d["names"]) >= {"kofi", "esi"}


def test_one_that_needs_checking_still_does(family_group, people):
    task = _family_task(people, family_group, "kofi", "esi", requires_verification=True)
    ts.perform_action(account=people["esi"], task=task, action="accept")
    ts.perform_action(account=people["esi"], task=task, action="submit")
    assert task.status == "under_review"
    with pytest.raises(PermissionDeniedError):  # being on it too doesn't make someone its reviewer
        ts.perform_action(account=people["kofi"], task=task, action="approve")


def test_declining_leaves_it_to_the_others(family_group, people):
    task = _family_task(people, family_group, "kofi", "esi")
    ts.perform_action(account=people["kofi"], task=task, action="decline", reason="Away")
    assert task.status == "assigned" and ts.doers(task) == [people["esi"]]
    assert not ts.is_doer(task, people["kofi"])
    ts.perform_action(account=people["esi"], task=task, action="decline", reason="Away too")
    assert task.status == "awaiting_assignment" and ts.doers(task) == []


def test_reassigning_and_handing_over(family_group, people):
    ama, kofi, esi, yaw = (people[p] for p in ("ama", "kofi", "esi", "yaw"))
    task = _family_task(people, family_group, "kofi", "esi")
    work.handover(account=esi, task=task, to=yaw, reason="Busy")
    assert set(ts.doers(task)) == {yaw, kofi}
    with pytest.raises(ValidationPlatformError):
        work.add_participant(account=ama, task=task, user=kofi, role="reviewer")
    with pytest.raises(ValidationPlatformError):
        work.add_participant(account=ama, task=task, user=esi, role="assignee")
    # An older app sends one person: it is then for that person alone.
    r = _client("ama", family_group).post(f"/api/v1/tasks/{task.id}/assign/", {"assignee": "esi"}, format="json")
    assert r.status_code == 200 and r.json()["assignees"] == ["esi"]
    r = _client("ama", family_group).post(f"/api/v1/tasks/{task.id}/assign/", {"assignees": ["esi", "kofi", "esi"]}, format="json")
    assert r.json()["assignees"] == ["esi", "kofi"]
    r = _client("ama", family_group).post(f"/api/v1/tasks/{task.id}/assign/", {"assignees": []}, format="json")
    assert r.json()["assignees"] == [] and r.json()["status"] == "awaiting_assignment"


def test_reminders_and_repeats_reach_all_of_them(family_group, people):
    today = timezone.localdate()
    task = _family_task(people, family_group, "kofi", "esi", due_date=today)
    work.make_recurring(account=people["ama"], task=task, frequency="daily")
    Notification.objects.all().delete()
    work.send_reminders(today=today)
    assert {n.recipient.username for n in Notification.objects.filter(title__startswith="Due today")} == {"kofi", "esi"}
    nxt = work.ensure_next_occurrence(task.series, today=today + datetime.timedelta(days=1))
    assert set(ts.doers(Task.objects.get(id=nxt.id))) == {people["kofi"], people["esi"]}


def test_too_many_people_is_refused(family_group, people, django_user_model):
    with pytest.raises(ValidationPlatformError):
        ts._people(None, [type("A", (), {"id": i})() for i in range(ts.MAX_DOERS + 1)], family_group)


def test_onlookers_dont_get_the_conversation_or_the_files(family_group, people):
    from apps.departments.documents import area_links

    task = _family_task(people, family_group, "kofi")
    work.add_comment(account=people["kofi"], task=task, body="The receipt is attached")
    with pytest.raises(PermissionDeniedError):
        work.add_comment(account=people["yaw"], task=task, body="hello")
    seen = _client("yaw", family_group).get(f"/api/v1/tasks/{task.id}/").json()
    assert seen["title"] == "Paint the gate" and seen["comments"] == []
    assert _client("kofi", family_group).get(f"/api/v1/tasks/{task.id}/").json()["comments"]
    ids = {"family_group": family_group, "record_ids": [str(task.id)]}
    assert area_links._task_sees(account=people["yaw"], **ids) == []
    assert area_links._task_sees(account=people["kofi"], **ids) == [str(task.id)]


def test_parts_and_repeats_of_a_restricted_task_stay_restricted(family_group, people):
    due = timezone.localdate() - datetime.timedelta(days=1)
    task = _family_task(people, family_group, "kofi", source_object_type="Incident", source_object_id="1", originating_department="D15", due_date=due)
    part = work.create_subtask(account=people["ama"], parent=task, title="Call the clinic")
    series = work.make_recurring(account=people["ama"], task=task, frequency="weekly")
    again = work.ensure_next_occurrence(series)
    for t in (part, again):
        assert not t.source_object_type
        assert not _sees(people["yaw"], family_group, t)
    plain = _family_task(people, family_group)
    assert _sees(people["yaw"], family_group, work.create_subtask(account=people["ama"], parent=plain, title="Buy paint"))


def test_the_second_answer_is_checked_against_the_first(family_group, people):
    task = _family_task(people, family_group, "kofi", "yaw")
    late = Task.objects.get(pk=task.pk)
    ts.perform_action(account=people["kofi"], task=task, action="accept")
    ts.perform_action(account=people["kofi"], task=task, action="start")
    ts.perform_action(account=people["kofi"], task=task, action="submit")
    with pytest.raises(ValidationPlatformError):
        ts.perform_action(account=people["yaw"], task=late, action="decline", reason="busy")
    task.refresh_from_db()
    assert task.status == Task.Status.COMPLETED and task.completed_by_id == people["kofi"].id


def test_someone_made_a_doer_no_longer_checks_it(family_group, people):
    task = _family_task(people, family_group, "kofi")
    work.add_participant(account=people["ama"], task=task, user=people["yaw"], role="reviewer")
    ts.assign_task(account=people["ama"], task=task, assignees=[people["kofi"], people["yaw"]])
    assert not work.designated(task, people["yaw"], "reviewer")
