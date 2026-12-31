"""A private answer stays private later (ADR 0005 C91): while private things wait for the phone's lock or the owner's
voice, earlier answers that drew on them aren't sent to the AI again, in the same chat or from past ones."""

from __future__ import annotations

import datetime
import importlib

import pytest
from django.apps import apps as registry
from django.utils import timezone

from apps.platform.assistant import jobs, multistep
from apps.platform.assistant import services as ai_services
from apps.platform.assistant.models import AssistantConversation, AssistantJob, AssistantMessage, AssistantTask
from apps.platform.assistant.providers.test import TestProvider
from apps.platform.assistant.tests.test_private_lock import (  # noqa: F401
    ASK, _lock_family, _session, _unlock_with_fingerprint, phones)
from apps.platform.authn.tests.test_familyai_link import _proof_on  # noqa: F401

pytestmark = pytest.mark.django_db

SECRET = "Savings hold GHS 48,200"
VOICE = {"needs_voice": {"name": "Ama"}}
LOCK = {"needs_unlock": True}


@pytest.fixture
def ask(phones, monkeypatch):  # noqa: F811
    _family, ai = phones
    monkeypatch.setattr(jobs, "enqueue", lambda job_id: None)

    def go(question, *script, chat=None, **sent):
        TestProvider.script = list(script)
        r = ai.call("POST", ASK, {"question": question, **({"conversation": chat} if chat else {}), **sent})
        assert r.status_code in (200, 201), r.content
        return r.json()

    return go


def _money_chat(ask, *more) -> str:
    """A chat whose last answer drew on money and says so."""
    chat = ask("What payments are due?", ("payments_due", {}), *more)["id"]
    _says(chat)
    return chat


def _says(chat, text=SECRET):
    last = AssistantMessage.objects.filter(conversation_id=chat, role="answer").order_by("-created_at").first()
    AssistantMessage.objects.filter(id=last.id).update(text=text, parts=[{"kind": "fact", "text": text, "sources": []}], sources=[])


def _sent() -> str:
    return str(TestProvider.sent[-1])


def _hold(phones, how) -> tuple[dict, dict]:  # noqa: F811
    """(what goes with the question, what comes back when it needs more)."""
    if how == "voice":
        return {"voice": "other"}, VOICE
    _lock_family(phones[0])
    return {}, LOCK


@pytest.mark.parametrize("how", ["voice", "lock"])
def test_a_past_private_chat_waits(phones, ask, how):  # noqa: F811
    _money_chat(ask)
    sent, needs = _hold(phones, how)
    assert ask("What did you say about the savings?", ("my_past_chats", {"words": "savings"}), **sent) == needs
    assert "48,200" not in _sent()


@pytest.mark.parametrize("how", ["voice", "lock"])
def test_an_earlier_private_answer_in_the_chat_is_left_out(phones, ask, how):  # noqa: F811
    chat = _money_chat(ask)
    sent, needs = _hold(phones, how)
    out = ask("What did you just say?", ("tasks", {"which": "open"}), chat=chat, **sent)
    assert "messages" in out and "48,200" not in _sent() and "held back" in _sent()
    # Needed after all: looking it up again asks for the lock or the voice.
    assert ask("What payments are due?", ("payments_due", {}), chat=chat, **sent) == needs


def test_after_the_lock_or_in_the_owners_voice_it_is_all_there(phones, ask):  # noqa: F811
    family, ai = phones
    chat = _money_chat(ask)
    ask("What did you just say?", chat=chat, voice="mine")
    assert "48,200" in _sent()
    _says(chat)
    _lock_family(family)
    _unlock_with_fingerprint(ai)
    out = ask("What did you say about the savings?", ("my_past_chats", {"words": "savings"}))
    assert "messages" in out and "48,200" in _sent()


def test_an_ordinary_chat_is_sent_as_before(phones, ask):  # noqa: F811
    chat = ask("Any tasks?", ("tasks", {"which": "open"}))["id"]
    _says(chat, "Fix the gate")
    sent, _ = _hold(phones, "voice")
    ask("What did you just say?", chat=chat, **sent)
    assert "Fix the gate" in _sent()
    _says(chat, "Fix the gate")
    out = ask("What did you say about the gate?", ("my_past_chats", {"words": "gate"}), **sent)
    assert "messages" in out and "Fix the gate" in _sent()


def test_an_answer_that_could_repeat_it_is_private_too(phones, ask):  # noqa: F811
    chat = _money_chat(ask)
    ask("Say that again", ("tasks", {"which": "open"}), chat=chat)
    other = ask("What did you say about the savings?", ("my_past_chats", {"words": "savings"}))["id"]
    for c in (chat, other):
        last = AssistantMessage.objects.filter(conversation_id=c, role="answer").order_by("-created_at").first()
        assert last.private, c


def test_an_answer_from_texts_is_private(phones, ask):  # noqa: F811
    today = timezone.localdate().isoformat()
    out = ask("What did Yaw send me?", texts_allowed=True, texts_range={"from": today, "to": today},
              texts=[{"from": "Yaw", "text": "See you at 5", "at": int(timezone.now().timestamp() * 1000)}])
    assert AssistantMessage.objects.get(conversation_id=out["id"], role="answer").private


def test_what_a_plan_read_is_left_out(phones, ask, family_group):  # noqa: F811
    chat = ask("Any tasks?", ("tasks", {"which": "open"}))["id"]
    m = AssistantMessage.objects.get(conversation_id=chat, role="answer")
    AssistantTask.objects.create(account=_session(phones[1]).account, family_group=family_group, goal="Tell me the balance",
                                 phone=True, conversation_id=chat, message=m, status=AssistantTask.Status.STOPPED, limit_usd=1,
                                 stop_reason=SECRET, steps=[{"text": "Look", "uses": "payments_due", "status": "failed", "private": True}])
    sent, _ = _hold(phones, "voice")
    ask("How did it go?", chat=chat, **sent)
    assert "48,200" not in _sent()


def test_a_plan_step_that_reads_money_is_marked(phones, ask, family_group, monkeypatch):  # noqa: F811
    from apps.platform.assistant import plan_check
    from apps.platform.assistant.tools import money

    monkeypatch.setattr(multistep, "enqueue", lambda task_id: None)
    monkeypatch.setattr(plan_check, "tools_for", lambda *a, **kw: [money.payments_due])
    chat = ask("Any tasks?", ("tasks", {"which": "open"}))["id"]
    task = AssistantTask.objects.create(
        account=_session(phones[1]).account, family_group=family_group, goal="Check payments", phone=True, conversation_id=chat,
        message=AssistantMessage.objects.get(conversation_id=chat, role="answer"), status=AssistantTask.Status.RUNNING, limit_usd=1,
        started_at=timezone.now(), steps=[{"text": "Look", "uses": "payments_due", "status": "pending", "result": "", "cards": []}])
    TestProvider.script = [("payments_due", {})]
    multistep._run_step(task)
    task.refresh_from_db()
    assert multistep.read_private(task)


@pytest.mark.parametrize("how", ["voice", "lock"])
def test_a_spoken_yes_to_background_work_waits(phones, ask, family_group, how):  # noqa: F811
    chat = _money_chat(ask)
    m = AssistantMessage.objects.get(conversation_id=chat, role="answer")
    job = AssistantJob.objects.create(account=_session(phones[1]).account, family_group=family_group, conversation_id=chat,
                                      message=m, question="Go through all payments", status=AssistantJob.Status.OFFERED)
    sent, needs = _hold(phones, how)
    assert ask("yes", chat=chat, **sent) == needs
    job.refresh_from_db()
    assert job.status == AssistantJob.Status.OFFERED
    if how == "voice":
        ask("yes", chat=chat, voice="mine")
        job.refresh_from_db()
        assert job.status == AssistantJob.Status.RUNNING


def _offered(phones, family_group, chat):  # noqa: F811
    return AssistantJob.objects.create(account=_session(phones[1]).account, family_group=family_group, conversation_id=chat,
                                       message=AssistantMessage.objects.get(conversation_id=chat, role="answer"),
                                       question="Go through all payments", status=AssistantJob.Status.OFFERED)


def _planned(phones, family_group, chat):  # noqa: F811
    return AssistantTask.objects.create(
        account=_session(phones[1]).account, family_group=family_group, goal="Check payments", phone=True, conversation_id=chat,
        message=AssistantMessage.objects.get(conversation_id=chat, role="answer"), limit_usd=1,
        steps=[{"text": "Look", "uses": "payments_due", "status": "pending", "result": "", "cards": []}])


@pytest.mark.parametrize(("kind", "make"), [("jobs", _offered), ("tasks", _planned)])
def test_starting_work_by_a_tap_waits_for_the_lock(phones, ask, family_group, monkeypatch, kind, make):  # noqa: F811
    monkeypatch.setattr(multistep, "enqueue", lambda task_id: None)
    from apps.platform.assistant import pending

    family, ai = phones
    pending.set_actions(account=_session(ai).account, family_group=family_group, enabled=True)
    row = make(phones, family_group, ask("Any tasks?", ("tasks", {"which": "open"}))["id"])
    before, url = row.status, f"/api/v1/assistant/{kind}/{row.id}/start/"
    _lock_family(family)
    r = ai.call("POST", url, {})
    assert r.status_code == 403 and r.json()["error"]["code"] == "familyai_locked"
    row.refresh_from_db()
    assert row.status == before
    _unlock_with_fingerprint(ai)
    r = ai.call("POST", url, {})
    assert r.status_code == 200 and r.json()["status"] == "running", r.content


@pytest.mark.parametrize(("voice", "now"), [("mine", True), ("other", False)])
def test_a_plan_asked_for_by_another_voice_waits_for_a_tap(phones, ask, family_group, voice, now):  # noqa: F811
    from apps.platform.assistant import pending

    account = _session(phones[1]).account
    pending.set_easy_mode(account=account, family_group=family_group, enabled=True)
    plan = ("plan_task", {"goal": "Rice", "steps": ["Look up my tasks", "Add a task to buy rice"], "uses": ["tasks", "prepare_task"]})
    [task] = ask("Plan the rice", plan, voice=voice)["messages"][-1]["tasks"]
    assert task["now"] is now and task["can_start"]


def test_a_background_answer_is_marked(phones, ask, family_group):  # noqa: F811
    chat = _money_chat(ask)
    offer = ask("Look into it", chat=chat)
    job = AssistantJob.objects.create(
        account=_session(phones[1]).account, family_group=family_group, conversation_id=chat, message_id=offer["messages"][-1]["id"],
        question="Look into it", status=AssistantJob.Status.RUNNING, limit_usd=1, started_at=timezone.now(),
        deadline=timezone.now() + datetime.timedelta(minutes=10))
    TestProvider.script = []
    jobs.run(job.id)
    last = AssistantMessage.objects.filter(conversation_id=chat, role="answer").order_by("-created_at").first()
    assert str(last.id) != offer["messages"][-1]["id"] and last.private


def test_answers_from_before_the_update_count_as_private(phones, family_group):  # noqa: F811
    c = AssistantConversation.objects.create(account=_session(phones[1]).account, family_group=family_group, title="Old",
                                             updated_at=timezone.now())
    a = ai_services.add_answer(c, [{"kind": "guess", "text": "Hello", "sources": []}], [], [], [], provider="", offer="")
    assert not a.private
    importlib.import_module("apps.platform.assistant.migrations.0023_message_private").mark_earlier(registry, None)
    a.refresh_from_db()
    assert a.private
