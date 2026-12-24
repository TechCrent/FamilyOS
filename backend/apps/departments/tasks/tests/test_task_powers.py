"""Audit batch P7: the apps show exactly the task actions the server allows, with people's names."""
import pytest

from apps.departments.tasks import services as ts
from apps.departments.tasks import work

from .test_tasks import _client, _grant
from .test_tasks_phase2 import _task, people  # noqa: F401


def _can(account, task):
    task.refresh_from_db()
    return ts.allowed_actions(account=account, task=task)


@pytest.mark.django_db
def test_reviewers_verifiers_and_the_doer_get_the_right_buttons(family_group, people):
    ama, kofi, esi = people["ama"], people["kofi"], people["esi"]
    task = _task(people, family_group, assignee=kofi, requires_verification=True)
    work.add_participant(account=ama, task=task, user=esi, role="reviewer")
    ts.perform_action(account=kofi, task=task, action="accept")
    assert _can(ama, task)["block"] and _can(ama, task)["hold"]  # a manager may report a blocker
    assert _can(ama, task)["edit"] and _can(ama, task)["assign"] and not _can(kofi, task)["edit"]
    assert _can(kofi, task)["handover"] and not _can(ama, task)["handover"]
    ts.perform_action(account=kofi, task=task, action="submit")
    assert _can(esi, task)["approve"] and _can(esi, task)["reject"]  # the named reviewer
    assert not _can(kofi, task)["approve"]  # never your own claim
    assert not _can(people["yaw"], task)["approve"]
    ts.perform_action(account=esi, task=task, action="approve")
    assert not _can(esi, task)["verify"]  # not the one who approved
    assert _can(ama, task)["verify"]


@pytest.mark.django_db
def test_a_proposer_may_edit_but_not_publish(family_group, people):
    kofi = people["kofi"]
    proposal = ts.create_task(account=kofi, family_group=family_group, title="Family reunion venue", owner_type="family")
    assert proposal.status == "proposed"
    can = _can(kofi, proposal)
    assert can["edit"] and not can["publish"] and not can["assign"]


@pytest.mark.django_db
def test_task_detail_and_workload_name_people(family_group, people):
    ama, kofi = people["ama"], people["kofi"]
    kofi.person.preferred_name = "Kofi Mensah"
    kofi.person.save()
    task = _task(people, family_group, assignee=kofi)
    d = _client("ama", family_group).get(f"/api/v1/tasks/{task.id}/").json()
    assert d["names"]["kofi"] == "Kofi Mensah" and "accept" in d["can"]  
    _grant(ama, family_group, ts.PERM_MANAGE_COLLECTIVE)
    ts.create_task(account=ama, family_group=family_group, title="Family roof", owner_type="family", assignee=kofi)
    rows = work.workload(account=ama, family_group=family_group)
    assert {"person": "Kofi Mensah", "username": "kofi"}.items() <= next(r for r in rows if r["username"] == "kofi").items()
