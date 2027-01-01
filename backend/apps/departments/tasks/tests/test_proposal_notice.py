"""A member's task proposal reaches those who can publish it; finished work in another area closes its task."""

import pytest

from apps.departments.tasks import services, system
from apps.platform.notifications.models import Notification

from .test_tasks import _grant, _member


@pytest.mark.django_db
def test_a_family_task_proposal_tells_the_people_who_can_publish_it(family_group):
    ada, kofi, esi = (_member(n, family_group) for n in ("ada", "kofi", "esi"))
    _grant(ada, family_group, services.PERM_MANAGE_COLLECTIVE)
    task = services.create_task(account=kofi, family_group=family_group, title="Fix the gate", owner_type="family")
    told = Notification.objects.filter(source_object_type="Task", source_object_id=str(task.id))
    assert [n.recipient for n in told] == [ada]  # not the proposer, not an ordinary member
    assert "publish" in told[0].title


@pytest.mark.django_db
def test_system_helpers_close_and_release_tasks(family_group):
    ada, kofi = _member("ada", family_group), _member("kofi", family_group)
    task = services.create_task(account=ada, family_group=family_group, title="Buy rice", assignee=kofi)
    released = system.release_task(task.id, ada, "He left")
    assert released.assignee is None and released.status == "awaiting_assignment"
    assert system.release_task(task.id, ada) is None  # nobody left to take it from
    assert system.finish_task(task.id, ada, "Bought") is True
    task.refresh_from_db()
    assert task.status == "completed" and task.completed_by == ada
    assert system.finish_task(task.id, ada) is False  # already closed
