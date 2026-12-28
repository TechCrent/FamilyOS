"""The family's tasks are for every member to see. Their conversation and files stay with the people on them."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.tasks import services as ts
from apps.departments.tasks import work
from apps.platform.authz.services import has_permission
from apps.platform.common.exceptions import PermissionDeniedError

from .test_tasks import _client, _grant
from .test_tasks_phase2 import people  # noqa: F401

pytestmark = pytest.mark.django_db


def _family_task(people, fg, *for_whom, **more):
    if not has_permission(account=people["ama"], family_group=fg, permission_code=ts.PERM_MANAGE_COLLECTIVE):
        _grant(people["ama"], fg, ts.PERM_MANAGE_COLLECTIVE)
    return ts.create_task(account=people["ama"], family_group=fg, title="Paint the gate", owner_type="family",
                          assignee=people[for_whom[0]] if for_whom else None, **more)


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
