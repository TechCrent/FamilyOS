"""D09 Phase 2: assignment and accountability, structure, repetition,
reminders and projects (spec §6-§9, §11, §14; business rules 1-16)."""

import datetime

import pytest
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification
from apps.departments.tasks import services as ts
from apps.departments.tasks import work
from apps.departments.tasks.models import Task, TaskComment, TaskParticipant, TaskReminderLog

PASSWORD = "CorrectHorseBattery1!"
TODAY = timezone.localdate()
S = Task.Status


def _member(username, family_group):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1985, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _grant(account, family_group, *codes):
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    role = Role.objects.create(family_group=family_group, code=f"r-{account.username}", name="r", department="D09")
    for code in codes:
        role.permissions.add(Permission.objects.get_or_create(code=code, defaults={"name": code, "department": "D09"})[0])
    RoleAssignment.objects.create(account=account, family_group=family_group, role=role)


def _client(username, family_group):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(request=request, username=username, password=PASSWORD,
                                   device_fingerprint=f"{username}-d", family_group_id=str(family_group.id))
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


@pytest.fixture
def people(family_group):
    return {n: _member(n, family_group) for n in ("ama", "kofi", "esi", "yaw", "outsider_in_family")}


def _task(people, family_group, **kw):
    kw.setdefault("title", "Fix the gate")
    return ts.create_task(account=people["ama"], family_group=family_group, **kw)


def _notes(account):
    return list(Notification.objects.filter(recipient=account).values_list("title", flat=True))


# --- assignment and accountability --------------------------------------------------------


@pytest.mark.django_db
def test_declining_needs_a_reason_and_goes_back_to_whoever_assigned_it(family_group, people):
    ama, kofi = people["ama"], people["kofi"]
    task = _task(people, family_group, assignee=kofi)
    with pytest.raises(ValidationPlatformError):
        ts.perform_action(account=kofi, task=task, action="decline", reason="")
    ts.perform_action(account=kofi, task=task, action="decline", reason="I'm travelling that week")
    task.refresh_from_db()
    assert task.status == S.AWAITING_ASSIGNMENT and task.assignee is None
    assert any("declined" in t for t in _notes(ama))
    assert task.history.filter(action="decline", reason="I'm travelling that week").exists()


@pytest.mark.django_db
def test_handing_over_keeps_ownership_and_needs_acceptance(family_group, people):
    ama, kofi, esi = people["ama"], people["kofi"], people["esi"]
    task = _task(people, family_group, assignee=kofi)
    ts.perform_action(account=kofi, task=task, action="accept")
    with pytest.raises(PermissionDeniedError):
        work.handover(account=esi, task=task, to=esi, reason="mine now")
    work.handover(account=kofi, task=task, to=esi, reason="Esi lives closer")
    task.refresh_from_db()
    assert task.assignee == esi and task.status == S.ASSIGNED and task.owner_person == ama.person
    assert work.accountable_accounts(task) == [ama]
    assert task.history.filter(action="handed_over").exists()
    assert any("handed" in t for t in _notes(ama)) and any("handed a task to you" in t for t in _notes(esi))


@pytest.mark.django_db
def test_helpers_reviewers_and_verifiers(family_group, people):
    ama, kofi, esi, yaw = people["ama"], people["kofi"], people["esi"], people["yaw"]
    task = _task(people, family_group, assignee=kofi, requires_verification=True)
    with pytest.raises(ValidationPlatformError):  # the doer can't check their own work
        work.add_participant(account=ama, task=task, user=kofi, role="reviewer")
    with pytest.raises(PermissionDeniedError):  # only the owner/manager adds people
        work.add_participant(account=kofi, task=task, user=yaw, role="support")
    work.add_participant(account=ama, task=task, user=yaw, role="support")
    work.add_participant(account=ama, task=task, user=esi, role="reviewer")
    # A private personal task is now visible to the people involved...
    assert ts.can_view(account=yaw, task=task) and ts.can_view(account=esi, task=task)
    assert not ts.can_view(account=people["outsider_in_family"], task=task)
    ts.perform_action(account=kofi, task=task, action="accept")
    ts.perform_action(account=kofi, task=task, action="submit")
    assert any("Ready for review" in t for t in _notes(esi))
    with pytest.raises(PermissionDeniedError):  # a helper isn't a reviewer
        ts.perform_action(account=yaw, task=task, action="approve")
    ts.perform_action(account=esi, task=task, action="approve")
    task.refresh_from_db()
    assert task.status == S.COMPLETED and task.completed_by == esi


@pytest.mark.django_db
def test_declining_a_role_needs_a_reason(family_group, people):
    task = _task(people, family_group)
    p = work.add_participant(account=people["ama"], task=task, user=people["kofi"], role="support")
    with pytest.raises(ValidationPlatformError):
        work.respond(account=people["kofi"], task=task, participant=p, accept=False, reason="")
    with pytest.raises(PermissionDeniedError):
        work.respond(account=people["esi"], task=task, participant=p, accept=True)
    work.respond(account=people["kofi"], task=task, participant=p, accept=False, reason="No time")
    assert TaskParticipant.objects.get(id=p.id).response == "declined"


# --- structure ------------------------------------------------------------------------------


@pytest.mark.django_db
def test_parents_cant_finish_with_open_subtasks(family_group, people):
    ama = people["ama"]
    parent = _task(people, family_group, title="Renovate the house", assignee=ama)
    sub = work.create_subtask(account=ama, parent=parent, title="Get quotations", assignee=ama)
    assert sub.parent == parent and sub.owner_person == parent.owner_person
    with pytest.raises(ValidationPlatformError):
        ts.perform_action(account=ama, task=parent, action="submit")
    ts.perform_action(account=ama, task=sub, action="submit")
    ts.perform_action(account=ama, task=parent, action="submit")
    parent.refresh_from_db()
    assert parent.status == S.COMPLETED
    with pytest.raises(ValidationPlatformError):  # a closed task takes no new subtasks
        work.create_subtask(account=ama, parent=sub, title="Too late")


@pytest.mark.django_db
def test_checklists_are_ticked_by_the_people_doing_the_work(family_group, people):
    ama, kofi, yaw, esi = people["ama"], people["kofi"], people["yaw"], people["esi"]
    task = _task(people, family_group, assignee=kofi)
    work.add_participant(account=ama, task=task, user=yaw, role="support")
    item = work.checklist_add(account=kofi, task=task, text="Buy hinges")
    work.checklist_toggle(account=yaw, item=item, done=True)
    item.refresh_from_db()
    assert item.done_by == yaw
    with pytest.raises(PermissionDeniedError):
        work.checklist_toggle(account=esi, item=item, done=False)


@pytest.mark.django_db
def test_dependencies_block_progress_and_refuse_loops(family_group, people):
    ama = people["ama"]
    budget = _task(people, family_group, title="Approve budget", assignee=ama)
    buy = _task(people, family_group, title="Buy materials", assignee=ama)
    work.add_dependency(account=ama, task=buy, depends_on=budget)
    with pytest.raises(ValidationPlatformError) as err:
        ts.perform_action(account=ama, task=buy, action="start")
    assert "Approve budget" in str(err.value.message)
    with pytest.raises(ValidationPlatformError):
        work.add_dependency(account=ama, task=budget, depends_on=buy)  # loop
    with pytest.raises(ValidationPlatformError):
        work.add_dependency(account=ama, task=buy, depends_on=buy)
    ts.perform_action(account=ama, task=budget, action="submit")
    ts.perform_action(account=ama, task=buy, action="start")


# --- conversation -----------------------------------------------------------------------------


@pytest.mark.django_db
def test_comments_reach_everyone_involved_but_not_the_author(family_group, people):
    ama, kofi, esi = people["ama"], people["kofi"], people["esi"]
    task = _task(people, family_group, assignee=kofi)
    work.add_comment(account=kofi, task=task, body="Which hinges?", kind=TaskComment.Kind.QUESTION)
    assert any("Question" in t for t in _notes(ama)) and not any("Question" in t for t in _notes(kofi))
    with pytest.raises(PermissionDeniedError):
        work.add_comment(account=esi, task=task, body="nosy")


# --- repeating tasks --------------------------------------------------------------------------


@pytest.mark.django_db
def test_repeating_tasks_keep_missed_occurrences(family_group, people):
    ama, kofi = people["ama"], people["kofi"]
    first_due = TODAY - datetime.timedelta(days=15)
    task = _task(people, family_group, title="Water the plants", assignee=kofi, due_date=first_due)
    series = work.make_recurring(account=ama, task=task, frequency="weekly")
    made = work.generate_occurrences(today=TODAY)
    occurrences = list(series.occurrences.order_by("due_date"))
    assert made >= 2 and occurrences[0].id == task.id
    assert [o.due_date for o in occurrences[:3]] == [first_due, first_due + datetime.timedelta(weeks=1), first_due + datetime.timedelta(weeks=2)]
    task.refresh_from_db()
    assert task.status not in work.CLOSED  # missed, still there, still open (rule 7)
    assert all(o.assignee == kofi for o in occurrences)


@pytest.mark.django_db
def test_editing_a_series_changes_only_future_unstarted_occurrences(family_group, people):
    ama = people["ama"]
    task = _task(people, family_group, title="Sweep the yard", assignee=ama, due_date=TODAY)
    series = work.make_recurring(account=ama, task=task, frequency="daily")
    ts.perform_action(account=ama, task=task, action="submit")  # completing makes tomorrow's
    tomorrow = series.occurrences.get(due_date=TODAY + datetime.timedelta(days=1))
    work.update_series(account=ama, series=series, changes={"title": "Sweep the yard and porch"})
    tomorrow.refresh_from_db()
    task.refresh_from_db()
    assert tomorrow.title == "Sweep the yard and porch" and task.title == "Sweep the yard"
    work.stop_series(account=ama, series=series)
    assert work.ensure_next_occurrence(series, today=TODAY + datetime.timedelta(days=5)) is None


# --- reminders --------------------------------------------------------------------------------


@pytest.mark.django_db
def test_reminders_before_and_after_then_one_neutral_escalation(family_group, people):
    ama, kofi = people["ama"], people["kofi"]
    due = TODAY + datetime.timedelta(days=1)
    task = _task(people, family_group, title="Renew insurance", assignee=kofi, due_date=due)
    assert work.send_reminders(today=TODAY) == 1 and work.send_reminders(today=TODAY) == 0  # once only
    assert any("Due tomorrow" in t for t in _notes(kofi))
    work.send_reminders(today=due)
    for days in (1, 2, 3):
        work.send_reminders(today=due + datetime.timedelta(days=days))
    assert TaskReminderLog.objects.filter(task=task, kind="overdue").count() == 3
    work.send_reminders(today=due + datetime.timedelta(days=4))
    work.send_reminders(today=due + datetime.timedelta(days=9))
    escalations = Notification.objects.filter(recipient=ama, title__startswith="Still open")
    assert escalations.count() == 1
    text = (escalations.first().title + escalations.first().body).lower()
    assert "neglig" not in text and "fail" not in text and "late" not in text


@pytest.mark.django_db
def test_snoozed_tasks_stay_quiet(family_group, people):
    kofi = people["kofi"]
    task = _task(people, family_group, assignee=kofi, due_date=TODAY)
    work.snooze(account=kofi, task=task, until=TODAY + datetime.timedelta(days=2))
    assert work.send_reminders(today=TODAY) == 0
    with pytest.raises(PermissionDeniedError):
        work.snooze(account=people["esi"], task=task, until=TODAY + datetime.timedelta(days=2))


# --- projects and workload ---------------------------------------------------------------------


@pytest.mark.django_db
def test_project_members_see_project_tasks_and_progress(family_group, people):
    ama, kofi, esi = people["ama"], people["kofi"], people["esi"]
    project = work.create_project(account=ama, family_group=family_group, name="Reunion 2026", members=[kofi])
    t1 = _task(people, family_group, title="Book the venue", assignee=ama)
    t2 = _task(people, family_group, title="Send invitations", assignee=ama)
    for t in (t1, t2):
        work.add_to_project(account=ama, task=t, project=project)
    assert ts.can_view(account=kofi, task=t1) and not ts.can_view(account=esi, task=t1)
    assert work.can_see_project(kofi, project) and not work.can_see_project(esi, project)
    ts.perform_action(account=ama, task=t1, action="submit")
    summary = work.project_summary(project, kofi)
    assert summary["total"] == 2 and summary["done"] == 1 and summary["percent"] == 50
    with pytest.raises(PermissionDeniedError):
        work.create_project(account=kofi, family_group=family_group, name="Family thing", owner_type="family")


@pytest.mark.django_db
def test_workload_is_for_task_managers_only(family_group, people):
    ama, kofi = people["ama"], people["kofi"]
    _grant(ama, family_group, ts.PERM_MANAGE_COLLECTIVE)
    ts.create_task(account=ama, family_group=family_group, title="Clean the compound", owner_type="family", assignee=kofi)
    assert work.workload(account=ama, family_group=family_group) == [{"person": "Kofi", "username": "kofi", "open": 1, "overdue": 0, "critical": 0}]
    with pytest.raises(PermissionDeniedError):
        work.workload(account=kofi, family_group=family_group)


@pytest.mark.django_db
def test_api_flow(family_group, people):
    ama = _client("ama", family_group)
    kofi = _client("kofi", family_group)
    task = ama.post("/api/v1/tasks/", {"title": "Paint the fence", "assignee": "kofi", "due_date": str(TODAY)}, format="json").json()
    base = f"/api/v1/tasks/{task['id']}/"
    assert ama.post(base + "checklist/", {"text": "Buy paint"}, format="json").status_code == 201
    assert ama.post(base + "participants/", {"username": "esi", "role": "reviewer"}, format="json").status_code == 201
    assert kofi.post(base + "comments/", {"body": "Which colour?", "kind": "question"}, format="json").status_code == 201
    detail = kofi.get(base).json()
    assert detail["checklist"][0]["text"] == "Buy paint" and detail["comments"][0]["kind"] == "question"
    assert detail["accountable"] == ["ama"] and detail["participants"][0]["role"] == "reviewer"
    assert kofi.post(base + "actions/", {"action": "decline", "reason": "Away"}, format="json").json()["status"] == "awaiting_assignment"
    assert ama.patch(base, {"reminder_days": [99]}, format="json").status_code == 400
    assert ama.post(base + "repeat/", {"frequency": "weekly"}, format="json").status_code == 201
    assert ama.post("/api/v1/tasks/projects/", {"name": "Home", "members": ["kofi"]}, format="json").status_code == 201
    assert kofi.get("/api/v1/tasks/projects/").json()[0]["name"] == "Home"
    assert kofi.get("/api/v1/tasks/workload/").status_code == 403


# --- outsider-review regressions ---------------------------------------------


@pytest.mark.django_db
def test_titles_of_tasks_you_cant_see_never_leak_through_another_task(family_group, people):
    ama, kofi = people["ama"], people["kofi"]
    secret = _task(people, family_group, title="See the divorce lawyer")
    errand = _task(people, family_group, title="Collect documents", assignee=kofi)
    work.add_dependency(account=ama, task=errand, depends_on=secret)
    ts.perform_action(account=kofi, task=errand, action="accept")
    with pytest.raises(ValidationPlatformError) as err:
        ts.perform_action(account=kofi, task=errand, action="start")
    assert "lawyer" not in str(err.value.message) and "can't see" in str(err.value.message)
    detail = _client("kofi", family_group).get(f"/api/v1/tasks/{errand.id}/").json()
    assert "lawyer" not in str(detail)


@pytest.mark.django_db
def test_declining_a_role_also_ends_sight_of_the_task(family_group, people):
    task = _task(people, family_group, title="Private plan")
    p = work.add_participant(account=people["ama"], task=task, user=people["kofi"], role="watcher")
    assert ts.can_view(account=people["kofi"], task=task)
    work.respond(account=people["kofi"], task=task, participant=p, accept=False, reason="Not for me")
    assert not ts.can_view(account=people["kofi"], task=Task.objects.get(id=task.id))


@pytest.mark.django_db
def test_a_neglected_series_catches_up_gradually(family_group, people):
    ama = people["ama"]
    task = _task(people, family_group, title="Feed the dog", assignee=ama, due_date=TODAY - datetime.timedelta(days=30))
    series = work.make_recurring(account=ama, task=task, frequency="daily")
    assert work.generate_occurrences(today=TODAY) == work.CATCH_UP_PER_RUN
    assert series.occurrences.count() == work.CATCH_UP_PER_RUN + 1