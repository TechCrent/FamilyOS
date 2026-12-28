"""A plan is shown only when every step can be done, and a started one stops at the first step that can't (owner,
25 Dec 2026: "stop at a roadblock instead of finishing the whole plan either way"). Longer plans get limits to match."""

import datetime
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.platform.assistant import allowance, multistep, pending, plan_check
from apps.platform.assistant import services as ai
from apps.platform.assistant.models import AssistantTask, PendingAction, PersonalAssistantSetting
from apps.platform.assistant.providers.test import TestProvider

from .test_actions import people  # noqa: F401 - the fixture
from .test_tasks import _quiet  # noqa: F401 - the fixture: steps move on only when a test says so


def _ask(account, family_group, steps, *, question="do this for me", **more):
    """`steps`: (words, what it uses)."""
    TestProvider.scripts = [[("plan_task", {"goal": "Sort it out", "steps": [s for s, _ in steps], "uses": [u for _, u in steps]})]]
    out = ai.ask(account=account, family_group=family_group, question=question, **more)
    return out["messages"][-1]["tasks"], TestProvider.sent[-1]["tool_outputs"][0][1]


def _started(account, family_group, steps, session=None):
    [shown], _ = _ask(account, family_group, steps)
    multistep.start(account=account, family_group=family_group, task_id=shown["id"], session=session)
    return AssistantTask.objects.get(id=shown["id"])


def _go(task):
    multistep.advance(task.id)
    task.refresh_from_db()
    return task


LOOK, ADD, TELL = ("Look up my tasks", "tasks"), ("Add a task", "prepare_task"), ("Tell Kofi", "prepare_message")


@pytest.mark.django_db
@pytest.mark.parametrize(("uses", "why"), [
    ("none", "there is no way to do that here"),
    ("send_email", "there is no way to do that here"),
    ("prepare_reminder", "reminders are turned off"),
    ("set_alarm", "only be done from the phone"),
    ("use_app", "asked for by itself"),
    ("my_texts", "asked about by themselves"),
    ("take_me_to", "available in a plan"),
    ("prepare_change", "by its name"),
])
def test_a_plan_with_a_step_that_cant_be_done_is_never_shown(family_group, people, uses, why):
    tasks, told = _ask(people["ama"], family_group, [LOOK, ("Do the other thing", uses), TELL])
    assert tasks == [] and not AssistantTask.objects.exists()
    assert "Step 2 (Do the other thing)" in told and why in told
    assert "Step 1" not in told and "Step 3" not in told
    assert len(TestProvider.sent) == 1  # the question only: finding out cost nothing more


@pytest.mark.django_db
def test_what_can_be_done_is_judged_as_things_are_now(family_group, people):
    ama = people["ama"]
    remind = [LOOK, ("Remind me on Friday", "prepare_reminder")]
    assert _ask(ama, family_group, remind)[0] == []
    PersonalAssistantSetting.objects.filter(account=ama, family_group=family_group).update(reminders_enabled=True)
    assert len(_ask(ama, family_group, remind)[0]) == 1
    # The phone's own actions: only in the app on the phone.
    alarm = [LOOK, ("Set an alarm", "set_alarm")]
    assert _ask(ama, family_group, alarm)[0] == []
    assert len(_ask(ama, family_group, alarm, phone=True)[0]) == 1
    # A change from the app's pages, by its name, and a step that only writes something.
    assert len(_ask(ama, family_group, [("Add the household", "add_household"), ("Sum it up", "answer")])[0]) == 1


@pytest.mark.django_db
def test_every_step_that_passes_the_check_is_offered_its_tool_when_it_runs(family_group, people):
    PersonalAssistantSetting.objects.filter(account=people["ama"], family_group=family_group).update(reminders_enabled=True)
    task = _started(people["ama"], family_group, [("Remind me on Friday", "prepare_reminder"), TELL])
    at = (timezone.localtime() + datetime.timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
    TestProvider.scripts = [[("prepare_reminder", {"about": "the gate", "at": at})]]
    assert _go(task).status == "waiting"
    offered = set(TestProvider.sent[-1]["tools"])
    assert {"prepare_reminder", "step_cant_be_done", "step_not_needed"} <= offered
    assert not offered & {"plan_task", "take_me_to", "my_texts", "use_app"}
    assert "Planned with: prepare_reminder" in TestProvider.sent[-1]["question"]


@pytest.mark.django_db
def test_each_step_must_say_what_it_uses(family_group, people):
    TestProvider.scripts = [[("plan_task", {"goal": "x", "steps": ["One", "Two", "Three"], "uses": ["tasks", "answer"]})]]
    out = ai.ask(account=people["ama"], family_group=family_group, question="do this")
    assert out["messages"][-1]["tasks"] == [] and "one entry in uses for each step" in TestProvider.sent[-1]["tool_outputs"][0][1]


@pytest.mark.django_db
def test_a_step_that_cant_be_done_stops_the_plan_there(family_group, people):
    task = _started(people["ama"], family_group, [LOOK, ADD, TELL, TELL])
    before = len(TestProvider.sent)
    TestProvider.scripts = [[("tasks", {"which": "open"})],
                            [("prepare_task", {"title": "Half of it"}), ("step_cant_be_done", {"why": "Two people are called Ama. Say which one."})]]
    task = _go(task)
    assert task.status == "stopped" and [s["status"] for s in task.steps] == ["done", "failed", "skipped", "skipped"]
    assert task.stop_reason == "Step 2 couldn't be done: Two people are called Ama. Say which one. Step 1 had run and stays done."
    assert len(TestProvider.sent) == before + 2  # nothing was spent on steps 3 and 4
    assert task.cost_usd == Decimal("0.02")  # the step that failed is counted too
    assert list(PendingAction.objects.filter(task=task).values_list("status", flat=True)) == ["cancelled"]
    _go(task)
    assert len(TestProvider.sent) == before + 2
    # Asked to go on, the AI knows where it stopped and why.
    TestProvider.scripts = []
    ai.ask(account=people["ama"], family_group=family_group, question="Ama Mensah, go on", conversation_id=task.conversation_id)
    assert "1 of 4 steps done. Step 2 couldn't be done: Two people" in TestProvider.sent[-1]["history"][-1][1]


@pytest.mark.django_db
def test_a_change_that_wasnt_prepared_is_not_taken_for_done(family_group, people):
    """The AI only said something, and made no card: before, the plan called that done and went on."""
    task = _started(people["ama"], family_group, [ADD, TELL])
    TestProvider.scripts = [[("search_records", {"words": "nothing like this"})]]
    task = _go(task)
    assert task.status == "stopped" and task.stop_reason.startswith("Step 1 couldn't be done: I couldn't find anything")
    assert [s["status"] for s in task.steps] == ["failed", "skipped"]


@pytest.mark.django_db
def test_a_step_with_nothing_to_do_goes_on(family_group, people):
    task = _started(people["ama"], family_group, [ADD, TELL])
    TestProvider.scripts = [[("step_not_needed", {"why": "Nothing is overdue."})], [("prepare_message", {"to": "Kofi", "text": "All fine"})]]
    task = _go(task)
    assert task.status == "waiting" and task.current == 1
    assert task.steps[0]["status"] == "done" and task.steps[0]["result"] == "Nothing is overdue."


@pytest.mark.django_db
def test_a_long_plan_gets_time_and_spending_to_match(family_group, people):
    ama = people["ama"]
    [shown], _ = _ask(ama, family_group, [LOOK] * 25)
    assert len(shown["steps"]) == 25 and shown["limit_usd"] == "1.25"
    multistep.start(account=ama, family_group=family_group, task_id=shown["id"])
    task = AssistantTask.objects.get(id=shown["id"])
    assert task.deadline - task.started_at == datetime.timedelta(minutes=125)
    TestProvider.scripts, TestProvider.script = [], [("tasks", {"which": "open"})]
    task = _go(task)
    assert task.status == "done" and all(s["status"] == "done" for s in task.steps)
    short = _started(ama, family_group, [LOOK, LOOK])
    assert short.limit_usd == Decimal("0.50") and short.deadline - short.started_at == datetime.timedelta(minutes=30)


@pytest.mark.django_db
def test_waiting_for_the_person_doesnt_use_up_the_plans_time(family_group, people):
    ama = people["ama"]
    task = _started(ama, family_group, [ADD, LOOK])
    TestProvider.scripts = [[("prepare_task", {"title": "Fix the gate"})]]
    task = _go(task)
    pa = PendingAction.objects.get(task=task)
    assert pa.expires_at > timezone.now() + datetime.timedelta(minutes=25)
    # It has waited 25 minutes, and the plan's own time ran out meanwhile.
    ago = timezone.now() - datetime.timedelta(minutes=25)
    task.steps[0]["asked_at"], task.deadline = ago.isoformat(), timezone.now() - datetime.timedelta(minutes=5)
    task.save()
    assert _go(task).status == "waiting"
    pending.confirm(account=ama, family_group=family_group, action_id=pa.id, shown_fingerprint=pa.fingerprint)
    TestProvider.scripts = [[("tasks", {"which": "open"})]]
    assert _go(task).status == "done"


@pytest.mark.django_db
def test_no_plan_when_the_usage_left_wouldnt_cover_it(family_group, people, monkeypatch):
    monkeypatch.setattr(allowance, "left_for", lambda *a: Decimal("0.07"))
    monkeypatch.setattr(allowance, "each_question", lambda *a: Decimal("0.03"))
    tasks, told = _ask(people["ama"], family_group, [LOOK, ADD, TELL])
    assert tasks == [] and "needs 3 steps" in told and "room for about 2" in told
    assert len(_ask(people["ama"], family_group, [LOOK, ADD])[0]) == 1


@pytest.mark.django_db
def test_signing_out_stops_a_running_plan(family_group, people):
    from apps.platform.authn.models import AuthSession

    ama = people["ama"]
    session = AuthSession.objects.create(account=ama, family_group=family_group, token_hash="x" * 64, surface="family",
                                         expires_at=timezone.now() + datetime.timedelta(hours=1))
    task = _started(ama, family_group, [ADD, LOOK], session=session)
    assert task.session_id == session.id and plan_check.usable(session)
    TestProvider.scripts = [[("prepare_task", {"title": "Fix the gate"})]]
    assert _go(task).status == "waiting" and "open_page" in TestProvider.sent[-1]["tools"]
    AuthSession.objects.filter(id=session.id).update(is_active=False, revoked_at=timezone.now())
    calls = len(TestProvider.sent)
    task = _go(task)
    assert task.status == "stopped" and task.stop_reason.startswith("You signed out") and len(TestProvider.sent) == calls
    assert PendingAction.objects.get(task=task).status == "cancelled"


@pytest.mark.django_db
def test_a_step_searches_online_with_the_persons_own_words(family_group, people):
    """Never with the AI's wording of the goal, which could carry something from a record out (web.py)."""
    [shown], _ = _ask(people["ama"], family_group, [LOOK, TELL], question="what does a gate cost?")
    assert multistep._asked(AssistantTask.objects.get(id=shown["id"])) == "what does a gate cost?"
