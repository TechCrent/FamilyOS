"""D09 Tasks and Responsibilities, Phase 1 (spec §2.2, §3, §4, §15, §24)."""

import datetime

import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.platform.authz.record_visibility import can_view_record
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification
from apps.departments.tasks import services
from apps.departments.tasks.models import Task, TaskCategory

PASSWORD = "CorrectHorseBattery1!"


def _member(username, family_group):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1990, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(
        family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE
    )
    return account


def _grant(account, family_group, code):
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    perm, _ = Permission.objects.get_or_create(code=code, defaults={"name": code, "department": "D09"})
    role = Role.objects.create(
        family_group=family_group, code=f"r-{account.username}-{code}", name=code, department="D09"
    )
    role.permissions.add(perm)
    RoleAssignment.objects.create(account=account, family_group=family_group, role=role)


def _client(username, family_group):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(
        request=request, username=username, password=PASSWORD,
        device_fingerprint=f"{username}-device", family_group_id=str(family_group.id),
    )
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


def _sees(account, family_group, task):
    return any(t.id == task.id for t in services.visible_tasks(account=account, family_group=family_group))


def _act(account, task, action, reason=""):
    return services.perform_action(account=account, task=task, action=action, reason=reason)


@pytest.fixture
def ada(family_group):
    return _member("ada", family_group)


@pytest.fixture
def kofi(family_group):
    return _member("kofi", family_group)


@pytest.fixture
def esi(family_group):
    return _member("esi", family_group)


@pytest.mark.django_db
def test_system_categories_are_seeded():
    assert TaskCategory.objects.filter(family_group=None, is_system=True).count() == 13


@pytest.mark.django_db
def test_personal_tasks_are_private_even_from_administrators(family_group, ada, kofi):
    _grant(kofi, family_group, services.PERM_MANAGE_COLLECTIVE)
    task = services.create_task(account=ada, family_group=family_group, title="Renew passport")
    assert task.owner_person_id == ada.person_id and task.status == "awaiting_assignment"
    assert _sees(ada, family_group, task)
    assert not _sees(kofi, family_group, task)
    assert not can_view_record(account=kofi, family_group=family_group, object_type="Task", object_id=task.id)


@pytest.mark.django_db
def test_assignment_does_not_transfer_ownership(family_group, ada, kofi):
    task = services.create_task(account=ada, family_group=family_group, title="Fix tap", assignee=kofi)
    assert task.status == "assigned" and task.owner_person_id == ada.person_id
    assert _sees(kofi, family_group, task)
    assert Notification.objects.filter(recipient=kofi, source_object_id=str(task.id)).exists()
    # The assignee works the task but cannot edit, reassign or cancel it.
    with pytest.raises(PermissionDeniedError):
        services.update_task(account=kofi, task=task, changes={"title": "Something else"})
    with pytest.raises(PermissionDeniedError):
        services.assign_task(account=kofi, task=task, assignee=None)
    with pytest.raises(PermissionDeniedError):
        _act(kofi, task, "cancel", "no")
    _act(kofi, task, "accept")
    _act(kofi, task, "start")
    assert task.status == "in_progress"


@pytest.mark.django_db
def test_self_assigned_task_needs_no_acceptance(family_group, ada):
    task = services.create_task(account=ada, family_group=family_group, title="Gym", assignee=ada)
    assert task.status == "accepted"


@pytest.mark.django_db
def test_completion_claim_is_not_verification(family_group, ada, kofi, esi):
    task = services.create_task(
        account=ada, family_group=family_group, title="File tax return", assignee=kofi, requires_verification=True,
    )
    _act(kofi, task, "accept")
    _act(kofi, task, "start")
    _act(kofi, task, "submit")
    assert task.status == "under_review" and task.completion_claimed_by == kofi and task.completed_by is None
    # Only the owner (a manager) reviews; the assignee can't approve their own claim.
    with pytest.raises(PermissionDeniedError):
        _act(kofi, task, "approve")
    with pytest.raises(ValidationPlatformError):
        _act(ada, task, "reject")  # needs a reason
    _act(ada, task, "reject", "Receipt missing")
    assert task.status == "rejected"
    _act(kofi, task, "start")
    _act(kofi, task, "submit")
    _act(ada, task, "approve")
    assert task.status == "completed" and task.completed_by == ada
    # The reviewer cannot also be the independent verifier.
    with pytest.raises(PermissionDeniedError):
        _act(ada, task, "verify")


@pytest.mark.django_db
def test_nobody_verifies_their_own_work(family_group, ada, kofi):
    from apps.platform.authz.authority import grant_delegation

    task = services.create_task(account=ada, family_group=family_group, title="Paint fence", assignee=ada)
    _act(ada, task, "submit")
    assert task.status == "completed"
    with pytest.raises(PermissionDeniedError):
        _act(ada, task, "verify")
    grant_delegation(
        family_group=family_group, represented=ada.person, representative=kofi.person,
        basis="informal_family", granted_by=ada,
        scopes=[{"department": "D09", "resource_type": "Task", "permitted_actions": ["view", "edit"]}],
    )
    _act(kofi, task, "verify")
    assert task.status == "verified" and task.verified_by == kofi


@pytest.mark.django_db
def test_reopening_keeps_earlier_completion(family_group, ada, kofi):
    task = services.create_task(account=ada, family_group=family_group, title="Clean gutters", assignee=kofi)
    _act(kofi, task, "accept")
    _act(kofi, task, "submit")
    with pytest.raises(ValidationPlatformError):
        _act(ada, task, "reopen")  # needs a reason
    _act(ada, task, "reopen", "Still blocked")
    assert task.status == "in_progress" and task.completed_by is None
    reopened = task.history.get(action="reopen")
    assert reopened.changes["previous_completion"]["completed_by"] == "kofi"
    assert reopened.reason == "Still blocked"
    assert task.history.filter(action="submit").exists()


@pytest.mark.django_db
def test_cancellation_rules(family_group, ada, kofi):
    draft = services.create_task(account=ada, family_group=family_group, title="Idea", draft=True)
    _act(ada, draft, "cancel")  # a draft needs no reason
    live = services.create_task(account=ada, family_group=family_group, title="Real", assignee=kofi)
    with pytest.raises(ValidationPlatformError):
        _act(ada, live, "cancel")
    _act(ada, live, "cancel", "No longer needed")
    with pytest.raises(ValidationPlatformError):
        services.update_task(account=ada, task=live, changes={"title": "x"})
    _act(ada, live, "archive")
    assert not _sees(ada, family_group, live)
    _act(ada, live, "restore")
    assert live.status == "cancelled"
    assert [h.action for h in live.history.all()] == ["created", "cancel", "archive", "restore"]


@pytest.mark.django_db
def test_drafts_are_invisible_to_the_assignee_until_published(family_group, ada, kofi):
    task = services.create_task(account=ada, family_group=family_group, title="Plan", draft=True, assignee=kofi)
    assert task.assignee is None
    assert not _sees(kofi, family_group, task)
    with pytest.raises(ValidationPlatformError):
        services.assign_task(account=ada, task=task, assignee=kofi)
    _act(ada, task, "publish")
    services.assign_task(account=ada, task=task, assignee=kofi)
    assert _sees(kofi, family_group, task) and task.status == "assigned"


@pytest.mark.django_db
def test_family_tasks_are_proposed_by_members_and_published_by_managers(family_group, ada, kofi, esi):
    _grant(ada, family_group, services.PERM_MANAGE_COLLECTIVE)
    _grant(esi, family_group, services.PERM_VIEW_COLLECTIVE)
    proposal = services.create_task(account=kofi, family_group=family_group, title="Fix the gate", owner_type="family")
    assert proposal.status == "proposed"
    with pytest.raises(PermissionDeniedError):
        services.create_task(account=kofi, family_group=family_group, title="X", owner_type="family", assignee=kofi)
    # The proposer may refine it, but not publish it.
    services.update_task(account=kofi, task=proposal, changes={"description": "Hinge broken"})
    with pytest.raises(PermissionDeniedError):
        _act(kofi, proposal, "publish")
    assert _sees(esi, family_group, proposal)
    _act(ada, proposal, "publish")
    assert proposal.status == "awaiting_assignment"
    services.assign_task(account=ada, task=proposal, assignee=kofi)
    # Once published, the proposer is no longer a manager.
    with pytest.raises(PermissionDeniedError):
        services.update_task(account=kofi, task=proposal, changes={"description": "y"})


@pytest.mark.django_db
def test_other_families_and_assignees_outside_the_family(family_group, other_family, ada):
    outsider = _member("outsider", other_family)
    with pytest.raises(ValidationPlatformError):
        services.create_task(account=ada, family_group=family_group, title="X", assignee=outsider)
    task = services.create_task(account=ada, family_group=family_group, title="Mine")
    assert services.visible_tasks(account=outsider, family_group=family_group) == []
    with pytest.raises(PermissionDeniedError):
        services.get_task(account=outsider, task_id=task.id, family_group=family_group)


@pytest.mark.django_db
def test_responsibility_generates_tasks(family_group, ada):
    duty = services.create_task(account=ada, family_group=family_group, title="Maintain plumbing", kind="responsibility")
    task = services.create_task(account=ada, family_group=family_group, title="Fix tap", responsibility=duty)
    assert task.responsibility == duty and list(duty.generated_tasks.all()) == [task]
    with pytest.raises(ValidationPlatformError):
        services.create_task(account=ada, family_group=family_group, title="X", responsibility=task)


@pytest.mark.django_db
def test_api_flow(family_group, ada, kofi):
    a = _client("ada", family_group)
    cat = a.get("/api/v1/tasks/categories/").json()[0]["id"]
    r = a.post(
        "/api/v1/tasks/",
        {"title": "Book venue", "assignee": "kofi", "priority": "high", "category_id": cat, "due_date": "2026-12-20"},
        format="json",
    )
    assert r.status_code == 201, r.content
    tid = r.json()["id"]
    k = _client("kofi", family_group)
    mine = k.get("/api/v1/tasks/?mine=1").json()
    assert [t["title"] for t in mine] == ["Book venue"] and mine[0]["can_manage"] is False
    assert k.post(f"/api/v1/tasks/{tid}/actions/", {"action": "accept"}, format="json").status_code == 200
    assert k.patch(f"/api/v1/tasks/{tid}/", {"title": "Mine"}, format="json").status_code == 403
    r = k.post(f"/api/v1/tasks/{tid}/actions/", {"action": "submit"}, format="json")
    assert r.json()["status"] == "completed"
    history = a.get(f"/api/v1/tasks/{tid}/history/").json()
    assert [h["action"] for h in history] == ["created", "accept", "submit"]


@pytest.mark.django_db
def test_the_task_list_comes_in_pages_overdue_first(family_group, ada):
    """Page numbers: ten at a time, overdue first, no repeats."""
    today = datetime.date.today()
    for i in range(12):
        services.create_task(account=ada, family_group=family_group, title=f"Task {i:02}", due_date=today + datetime.timedelta(days=i + 1))
    late = services.create_task(account=ada, family_group=family_group, title="Late one", due_date=today - datetime.timedelta(days=3))
    c = _client("ada", family_group)
    one = c.get("/api/v1/tasks/", {"page": 1}).json()
    two = c.get("/api/v1/tasks/", {"page": 2}).json()
    assert one["count"] == 13 and one["pages"] == 2 and len(one["results"]) == 10 and len(two["results"]) == 3
    assert one["results"][0]["id"] == str(late.id), "overdue first"
    assert not {t["id"] for t in one["results"]} & {t["id"] for t in two["results"]}
    assert isinstance(c.get("/api/v1/tasks/").json(), list), "no page asked: the old answer"


@pytest.mark.django_db
def test_an_assign_with_nobody_named_is_refused(family_group, ada, kofi):
    """an empty request no longer answers 200 having done nothing."""
    a = _client("ada", family_group)
    tid = a.post("/api/v1/tasks/", {"title": "Collect the chairs"}, format="json").json()["id"]
    assert a.post(f"/api/v1/tasks/{tid}/assign/", {}, format="json").status_code == 400
    r = a.post(f"/api/v1/tasks/{tid}/assign/", {"assignee": "kofi"}, format="json")
    assert r.status_code == 200, r.content
    assert a.post(f"/api/v1/tasks/{tid}/assign/", {"assignee": ""}, format="json").status_code == 200  # unassign


@pytest.mark.django_db
def test_a_description_is_kept_when_creating_and_can_be_changed(family_group, ada):
    a = _client("ada", family_group)
    made = a.post("/api/v1/tasks/", {"title": "Collect the chairs", "description": "Forty of them.\nAsk for Mr Mensah."}, format="json").json()
    path = f"/api/v1/tasks/{made['id']}/"
    assert a.get(path).json()["description"] == "Forty of them.\nAsk for Mr Mensah."
    assert a.patch(path, {"description": "Fifty."}, format="json").status_code == 200
    assert a.get(path).json()["description"] == "Fifty."
