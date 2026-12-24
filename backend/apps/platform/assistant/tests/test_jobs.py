"""Background mode and the calculator (stage 9; ADR 0005 C69, C70)."""

import datetime
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.platform.assistant import agent as agent_mod
from apps.platform.assistant import allowance, jobs, pending
from apps.platform.assistant import services as ai
from apps.platform.assistant.models import AssistantJob, PendingAction, PersonalAssistantSetting
from apps.platform.assistant.providers import Limits
from apps.platform.assistant.providers.engine import EngineProvider
from apps.platform.assistant.providers.test import TestProvider
from apps.platform.assistant.tools.calculate import work_out
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

from .test_actions import people  # noqa: F401 - the fixture

pytestmark = pytest.mark.django_db
S = AssistantJob.Status
LONG = "Go through every fund and work out what each person still owes"


@pytest.fixture(autouse=True)
def held(monkeypatch):
    """Jobs wait until a test runs them."""
    queued = []
    monkeypatch.setattr(jobs, "enqueue", lambda job_id: queued.append(job_id))
    return queued


def _offered(who, family_group, question=LONG, conversation=None):
    TestProvider.script = [("offer_background", {"minutes": 4})]
    c = ai.ask(account=who, family_group=family_group, question=question, conversation_id=conversation, phone=True)
    TestProvider.script = []
    return c, c["messages"][-1]["job"]


def _start(who, family_group, job, capture):
    with capture(execute=True):
        return jobs.start(account=who, family_group=family_group, job_id=job["id"])


def test_it_offers_first_and_runs_only_once_chosen(family_group, people, held, django_capture_on_commit_callbacks):  # noqa: F811
    ama = people["ama"]
    c, job = _offered(ama, family_group)
    assert job["status"] == "offered" and job["minutes"] == 4 and job["question"] == LONG and not held
    assert jobs.current(account=ama, family_group=family_group) is None
    assert _start(ama, family_group, job, django_capture_on_commit_callbacks)["status"] == "running" and len(held) == 1
    assert jobs.current(account=ama, family_group=family_group)["id"] == job["id"]

    TestProvider.script = [("calculate", {"expression": "sum(120, 80.5) * 2"})]
    jobs.run(job["id"])
    asked = TestProvider.sent[-1]
    assert "offer_background" not in asked["tools"] and "plan_task" not in asked["tools"] and "calculate" in asked["tools"]
    assert "401" in asked["tool_outputs"][0][1] and LONG in asked["question"]
    done = ai.get_conversation(account=ama, family_group=family_group, conversation_id=c["id"])
    assert [m["role"] for m in done["messages"]] == ["question", "answer", "answer"]
    assert done["messages"][1]["job"]["status"] == "done"
    jobs.run(job["id"])  # handed on twice: runs once
    assert AssistantJob.objects.get().cost_usd == TestProvider.cost_per_question
    assert len(ai.get_conversation(account=ama, family_group=family_group, conversation_id=c["id"])["messages"]) == 3

    # A follow-up knows the answer as well as the offer.
    ai.ask(account=ama, family_group=family_group, question="Why that much?", conversation_id=c["id"], phone=True)
    assert len(TestProvider.sent[-1]["history"]) == 1


def test_the_notification_goes_only_if_the_app_has_not_shown_it(family_group, people, django_capture_on_commit_callbacks):  # noqa: F811
    ama = people["ama"]
    _, job = _offered(ama, family_group)
    _start(ama, family_group, job, django_capture_on_commit_callbacks)
    jobs.run(job["id"])
    note = Notification.objects.get(source_object_type="AssistantJob")
    assert note.recipient == ama and note.scheduled_for > timezone.now() and LONG not in note.locked_preview
    assert jobs.current(account=ama, family_group=family_group)["status"] == "done"
    jobs.seen(account=ama, family_group=family_group, job_id=job["id"])
    note.refresh_from_db()
    assert note.status == Notification.Status.DISMISSED and jobs.current(account=ama, family_group=family_group) is None


def test_cancel_ends_it_and_keeps_nothing(family_group, people, django_capture_on_commit_callbacks):  # noqa: F811
    ama = people["ama"]
    c, job = _offered(ama, family_group)
    _start(ama, family_group, job, django_capture_on_commit_callbacks)
    TestProvider.script = [("prepare_task", {"title": "Check the funds"})]
    TestProvider.during = lambda: jobs.cancel(account=ama, family_group=family_group, job_id=job["id"])
    try:
        jobs.run(job["id"])
    finally:
        TestProvider.during = None
    assert AssistantJob.objects.get().status == S.CANCELLED and not PendingAction.objects.exists()
    assert len(ai.get_conversation(account=ama, family_group=family_group, conversation_id=c["id"])["messages"]) == 2
    assert not Notification.objects.filter(source_object_type="AssistantJob").exists()


def test_changes_come_back_as_cards_in_easy_mode_too(family_group, people, django_capture_on_commit_callbacks):  # noqa: F811
    ama = people["ama"]
    pending.set_easy_mode(account=ama, family_group=family_group, enabled=True)
    c, job = _offered(ama, family_group)
    _start(ama, family_group, job, django_capture_on_commit_callbacks)
    TestProvider.script = [("prepare_task", {"title": "Check the funds"})]
    jobs.run(job["id"])
    card = ai.get_conversation(account=ama, family_group=family_group, conversation_id=c["id"])["messages"][-1]["cards"][0]
    assert card["status"] == "waiting" and not card.get("now")
    assert card["expires_at"] > timezone.now() + datetime.timedelta(hours=23)


def test_one_at_a_time_and_only_your_own(family_group, people, django_capture_on_commit_callbacks):  # noqa: F811
    ama, kofi = people["ama"], people["kofi"]
    _, first = _offered(ama, family_group)
    _, second = _offered(ama, family_group, question="Compare every property's costs over five years")
    _start(ama, family_group, first, django_capture_on_commit_callbacks)
    with pytest.raises(ValidationPlatformError):
        jobs.start(account=ama, family_group=family_group, job_id=second["id"])
    for do in (jobs.get, jobs.start, jobs.cancel, jobs.seen):
        with pytest.raises(PermissionDeniedError):
            do(account=kofi, family_group=family_group, job_id=first["id"])
    assert jobs.current(account=kofi, family_group=family_group) is None
    AssistantJob.objects.filter(id=second["id"]).update(created_at=timezone.now() - datetime.timedelta(hours=1))
    jobs.cancel(account=ama, family_group=family_group, job_id=first["id"])
    with pytest.raises(ValidationPlatformError):  # an old offer must be asked for again
        jobs.start(account=ama, family_group=family_group, job_id=second["id"])


@pytest.mark.parametrize("said,status", [
    ("yes", S.RUNNING), ("Move it to the background", S.RUNNING), ("I'll wait here", S.RUNNING), ("no", S.CANCELLED),
    ("please don't", S.CANCELLED), ("don't move it to the background", S.CANCELLED), ("What does that mean?", S.OFFERED),
    ("Show me my tasks for tomorrow", S.OFFERED)])
def test_the_offer_can_be_answered_in_words(family_group, people, said, status):  # noqa: F811
    c, _ = _offered(people["ama"], family_group)
    before = len(TestProvider.sent)
    ai.ask(account=people["ama"], family_group=family_group, question=said, conversation_id=c["id"], phone=True)
    assert AssistantJob.objects.get().status == status
    assert (len(TestProvider.sent) == before) == (status != S.OFFERED)  # answered here, or an ordinary question


def test_a_yes_to_something_else_starts_nothing(family_group, people):  # noqa: F811
    c, _ = _offered(people["ama"], family_group)
    ai.ask(account=people["ama"], family_group=family_group, question="Show me my tasks", conversation_id=c["id"], phone=True)
    ai.ask(account=people["ama"], family_group=family_group, question="yes", conversation_id=c["id"], phone=True)
    assert AssistantJob.objects.get().status == S.OFFERED


def test_turning_off_or_blocking_ends_it(family_group, people, django_capture_on_commit_callbacks):  # noqa: F811
    ama = people["ama"]
    _, job = _offered(ama, family_group)
    _start(ama, family_group, job, django_capture_on_commit_callbacks)
    jobs.stop_all(account=ama, family_group=family_group)
    assert AssistantJob.objects.get().status == S.CANCELLED
    _, job = _offered(ama, family_group)
    _start(ama, family_group, job, django_capture_on_commit_callbacks)
    PersonalAssistantSetting.objects.filter(account=ama).update(blocked=True)
    before = len(TestProvider.sent)
    jobs.run(job["id"])
    assert len(TestProvider.sent) == before and AssistantJob.objects.get(id=job["id"]).status == S.STOPPED


def test_its_cost_is_set_first_inside_their_own_share(family_group, people, settings, django_capture_on_commit_callbacks):  # noqa: F811
    ama = people["ama"]
    settings.ASSISTANT_JOB_LIMIT_USD = "0.40"
    _, job = _offered(ama, family_group)
    _start(ama, family_group, job, django_capture_on_commit_callbacks)
    assert AssistantJob.objects.get().limit_usd == Decimal("0.40")
    row = PersonalAssistantSetting.objects.get(account=ama)
    row.monthly_limit_usd = Decimal("0.05")
    row.save()
    assert jobs.limit_usd(ama, family_group) == allowance.left_for(ama, family_group) < Decimal("0.05")


def test_one_left_behind_is_handed_on_then_ended(family_group, people, held, django_capture_on_commit_callbacks):  # noqa: F811
    ama = people["ama"]
    _, job = _offered(ama, family_group)
    _start(ama, family_group, job, django_capture_on_commit_callbacks)
    now = timezone.now()
    AssistantJob.objects.update(started_at=now - datetime.timedelta(minutes=1))
    jobs.sweep()
    assert len(held) == 2
    AssistantJob.objects.update(taken=True, deadline=now - datetime.timedelta(minutes=3))
    jobs.sweep()
    row = AssistantJob.objects.get()
    assert row.status == S.STOPPED and row.reason


def test_only_familyai_offers_it(family_group, people):  # noqa: F811
    ai.ask(account=people["ama"], family_group=family_group, question="What's due this week?")
    assert "offer_background" not in TestProvider.sent[-1]["tools"]


# --- its limits, with the real loop ---------------------------------------------------------------------------------

def _loop(limits):
    """The real agent loop with a pretend model that always wants another lookup."""
    from types import SimpleNamespace

    from pydantic_ai.messages import ModelResponse, ToolCallPart
    from pydantic_ai.models.function import DeltaToolCall, FunctionModel

    calls = []

    async def more(messages, info):
        calls.append(1)
        yield {0: DeltaToolCall(name="look", json_args="{}", tool_call_id=f"c{len(calls)}")}

    def look(ctx) -> str:
        """Look."""
        return "nothing yet"

    def whole(messages, info):
        return ModelResponse(parts=[ToolCallPart("look", {})])

    provider = EngineProvider()
    provider.price_in = provider.price_out = Decimal("1")
    reply = agent_mod.run(model=FunctionModel(whole, stream_function=more), settings={}, instructions="", prompt="Go",
                          history=[], tools=[look], deps=SimpleNamespace(progress=None), rounds=limits.rounds,
                          lookups=limits.lookups, enough=provider._enough(limits))
    return len(calls), reply


@pytest.mark.django_db(transaction=False)
def test_the_loop_stops_at_its_rounds_its_time_and_its_cost():
    far = timezone.now() + datetime.timedelta(minutes=15)
    n, reply = _loop(Limits(max_units_out=1000, max_cost_usd=Decimal(9), rounds=12, lookups=60, until=far))
    assert n == 12 and reply.over_limit
    n, reply = _loop(Limits(max_units_out=1000, max_cost_usd=Decimal(9), rounds=12, lookups=60,
                            until=timezone.now() - datetime.timedelta(seconds=1)))
    assert n <= 1 and reply.over_limit
    n, reply = _loop(Limits(max_units_out=1000, max_cost_usd=Decimal("0.0002"), rounds=12, lookups=60, until=far))
    assert 1 <= n < 12 and reply.over_limit


# --- the calculator -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("sum_,result", [
    ("3 × 4", "12"), ("0.1 + 0.2", "0.3"), ("(1200.50 - 200.25) / 2", "500.125"), ("2^10", "1024"), ("-5 + 2", "-3"),
    ("sum(1, 2, 3.5)", "6.5"), ("avg(2, 4)", "3"), ("round(10 / 3, 2)", "3.33"), ("1000 * 1.05 ** 3", "1157.625"),
    ("17 % 5", "2"), ("sqrt(144)", "12"), ("max(1, 9, 3) - min(4, 2)", "7"), ("count(5, 5, 5)", "3")])
def test_it_works_sums_out_exactly(sum_, result):
    assert work_out(sum_) == Decimal(result)


@pytest.mark.parametrize("bad", ["", "1 / 0", "9 ** 9 ** 9", "__import__('os')", "open('x')", "a + 1", "'a' * 9", "[1]",
                                 "round(1, 99999)", "sum()", "(1).real", "1 if 1 else 2", "1" * 3000, "(" * 500, "True + 1",
                                 "sum(*[1])", "0 ** 0 / 0"])
def test_anything_else_is_refused(bad):
    with pytest.raises(ValueError):
        work_out(bad)


