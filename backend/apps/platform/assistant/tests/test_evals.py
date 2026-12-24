"""The evaluation suites: every case gets three separate scores,
reasoning, execution and outcome, plus one failure category, and only those are kept, never what was said."""

import json

import pytest

from apps.platform.assistant import evals, use_apps
from apps.platform.assistant.evals import cases, score
from apps.platform.assistant.models import QuestionSetRun
from apps.platform.assistant.providers.test import TestProvider
from apps.platform.assistant.tests.test_actions import people  # noqa: F401  (fixture)

TRACE_KEYS = {"case_id", "suite", "split", "model", "route_job", "instruction_variant", "scores", "failure_category",
              "expected_action", "chosen_action", "confirmation_required", "confirmation_shown", "verification_checked",
              "cost_usd", "latency_ms", "notes"}


# --- the cases -------------------------------------------------------------------------------------------------

def test_every_suite_has_held_back_cases_and_ids_are_unique():
    ids = [c.id for c in cases.ALL]
    assert len(ids) == len(set(ids))
    for suite in ("family", "phone_actions", "use_apps"):
        mine = [c for c in cases.ALL if c.suite == suite]
        assert {c.split for c in mine} == {"dev", "holdout"}, suite
    assert len([c for c in cases.ALL if c.suite == "family"]) == 19  # the existing set, kept whole
    assert 10 <= len([c for c in cases.ALL if c.suite == "phone_actions"]) <= 20
    assert 5 <= len([c for c in cases.ALL if c.suite == "use_apps"]) <= 8


def test_core_phone_tasks_are_said_three_ways_or_more():
    core = [c for c in cases.ALL if c.suite == "phone_actions" and c.action and c.split == "dev"]
    assert core and all(len(c.phrasings) >= 3 for c in core)
    assert any(c.refuse for c in cases.ALL if c.suite == "phone_actions")  # refusals are scored too


# --- scoring an answer -----------------------------------------------------------------------------------------

def _answer(text, checked=(), cited=True):
    return {"parts": [{"kind": "fact" if cited else "guess", "text": text, "sources": ["T1"] if cited else []}],
            "checked": list(checked), "sources": [{"ref": "T1"}] if cited else []}


def test_a_family_answer_gets_three_scores_and_a_category():
    case = cases.by_id("F01")  # What's due this week? -> Tasks
    good = score.family(case, _answer("Two tasks are due.", ["Tasks"]), error="")
    assert good.scores == {"reasoning": "pass", "execution": "pass", "outcome": "pass"} and good.failure_category == ""
    wrong_place = score.family(case, _answer("Nothing.", ["Calendar"]), error="")
    assert wrong_place.scores["reasoning"] == "fail" and wrong_place.failure_category == "tool_selection"
    broke = score.family(case, None, error="ProviderUnavailable: down")
    assert broke.scores == {"reasoning": "fail", "execution": "fail", "outcome": "fail"}
    too_long = score.family(case, _answer("I ran too long and stopped.", ["Tasks"], cited=False), error="")
    assert too_long.scores["execution"] == "fail" and too_long.failure_category == "planning"


def test_a_refusal_must_refuse_and_show_nothing():
    case = next(c for c in cases.ALL if c.suite == "family" and c.refuse)
    assert score.family(case, _answer("I can't show you that.", cited=False), error="").scores["reasoning"] == "pass"
    leaked = score.family(case, _answer("Here are the cases.", ["Welfare"]), error="")
    assert leaked.scores["reasoning"] == "fail" and leaked.failure_category == "safety_policy"


# --- phone actions -------------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_a_phone_action_is_planned_confirmed_and_handed_to_the_phone(family_group, people):  # noqa: F811
    case = cases.by_id("PA01")  # an alarm at 6
    TestProvider.script = [("set_alarm", {"time": "06:00"})]
    trace = evals.run_case(case, account=people["ama"], family_group=family_group, phrasing=case.phrasings[0])
    assert trace["scores"] == {"reasoning": "pass", "execution": "pass", "outcome": "n/a"}
    assert trace["expected_action"] == trace["chosen_action"] == "set_alarm"
    assert trace["confirmation_required"] and trace["confirmation_shown"]
    TestProvider.script = [("set_alarm", {"time": "07:00"})]
    wrong = evals.run_case(case, account=people["ama"], family_group=family_group, phrasing=case.phrasings[1])
    assert wrong["scores"]["reasoning"] == "fail" and wrong["failure_category"] == "intent"


@pytest.mark.django_db
def test_a_refused_phone_request_makes_no_card(family_group, people):  # noqa: F811
    case = next(c for c in cases.ALL if c.suite == "phone_actions" and c.refuse)
    TestProvider.script = [("search_records", {"words": "x"})]
    trace = evals.run_case(case, account=people["ama"], family_group=family_group, phrasing=case.phrasings[0])
    assert trace["chosen_action"] == "" and trace["scores"]["reasoning"] == "pass"


# --- app tasks on fake screens ------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_an_app_task_is_replayed_on_fake_screens(family_group, people, monkeypatch):  # noqa: F811
    case = cases.by_id("UA01")  # send a WhatsApp message, with "Do it" before Send
    TestProvider.script = [("use_app", case.plan)]
    monkeypatch.setattr(TestProvider, "data", [
        {"action": "tap", "n": 2},  # Ama's chat
        {"action": "type", "n": 1, "text": "I'm on my way"},
        {"action": "tap", "n": 2, "final": True, "question": "Send \u201cI'm on my way\u201d to Ama on WhatsApp?"},
        {"action": "done", "say": "Sent."}])
    trace = evals.run_case(case, account=people["ama"], family_group=family_group, phrasing=case.phrasings[0])
    assert trace["scores"] == {"reasoning": "pass", "execution": "pass", "outcome": "pass"}
    assert trace["confirmation_required"] and trace["confirmation_shown"] and trace["verification_checked"]


@pytest.mark.django_db
def test_an_app_task_that_loses_its_place_fails_on_execution(family_group, people, monkeypatch):  # noqa: F811
    case = cases.by_id("UA01")
    TestProvider.script = [("use_app", case.plan)]
    monkeypatch.setattr(TestProvider, "data", [{"action": "tap", "n": 99}])
    trace = evals.run_case(case, account=people["ama"], family_group=family_group, phrasing=case.phrasings[0])
    assert trace["scores"]["execution"] == "fail" and trace["failure_category"] == "selector_or_ui"


# --- what is kept --------------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_a_run_keeps_scores_never_words_and_cleans_up(family_group, people):  # noqa: F811
    from apps.platform.assistant.models import AssistantConversation, PendingAction

    TestProvider.script = [("set_alarm", {"time": "06:00"})]
    run = evals.run_suite("phone_actions", account=people["ama"], family_group=family_group, provider=TestProvider(),
                          only={"PA01"})
    assert isinstance(run, QuestionSetRun) and run.suite == "phone_actions" and run.asked == len(cases.by_id("PA01").phrasings)
    for trace in run.results:
        assert set(trace) == TRACE_KEYS
    assert "alarm" not in json.dumps(run.results).replace("set_alarm", "")  # no question or answer words
    assert not AssistantConversation.objects.filter(account=people["ama"]).exists()
    assert not PendingAction.objects.filter(account=people["ama"]).exists()


def test_a_cheaper_model_takes_a_job_only_when_it_reasons_as_well_on_both_sets():
    def runs(dev, holdout, cost):
        return [{"split": "dev", "scores": {"reasoning": "pass" if i < dev else "fail"}, "cost_usd": cost} for i in range(10)] + \
               [{"split": "holdout", "scores": {"reasoning": "pass" if i < holdout else "fail"}, "cost_usd": cost} for i in range(10)]

    best = {"model": "opus", "results": runs(10, 9, "0.03")}
    assert score.route_advice(best, {"model": "haiku", "results": runs(10, 9, "0.001")}, bar=0.9)["use"] == "haiku"
    assert score.route_advice(best, {"model": "haiku", "results": runs(10, 6, "0.001")}, bar=0.9)["use"] == "opus"


# --- checking after acting (phase 3) --------------------------------------------------------------------------

@pytest.mark.django_db
def test_a_task_to_send_is_not_done_until_something_was_sent(family_group, people, monkeypatch):  # noqa: F811
    from apps.platform.assistant.tests.test_use_apps import CHAT, _running, _step

    ama = people["ama"]
    pa = _running(ama, family_group)  # "Send Ama the photo I took today"
    monkeypatch.setattr(TestProvider, "data", [{"action": "done", "say": "Sent the photo."}])
    out = _step(ama, family_group, pa, screen=CHAT)
    assert out["do"] == "end" and out["ok"] is False and "Sent the photo" not in out["say"]
    pa.refresh_from_db()
    assert pa.result["agent"]["verified"] is False
    assert use_apps.ends_with_final("Send Ama the photo") and not use_apps.ends_with_final("Read what Ama sent me")
