"""Parity tests for the Claude adapter.

They pin what the adapter sends to Claude and how it handles each kind of reply, at the network level, through a fake
connection: nothing leaves the machine. Written against the hand-written adapter, then kept unchanged while the engine
moved to Pydantic AI, so they prove the move changed nothing anyone can see."""

import json
from decimal import Decimal

import httpx2
import pytest

from apps.platform.assistant.providers.anthropic import ANSWER_SCHEMA, AnthropicProvider
from apps.platform.assistant.providers.base import Limits, ProviderUnavailable, Source

GOOD = {"parts": [{"kind": "fact", "text": "The meeting is on Saturday.", "sources": ["S1"]}],
        "suggestions": [{"label": "Open Calendar", "area": "calendar"}]}


def _message(text=None, *, stop="end_turn", usage=None, content=None):
    return {
        "id": "msg_test", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
        "content": content if content is not None else [{"type": "text", "text": text if text is not None else json.dumps(GOOD)}],
        "stop_reason": stop, "stop_sequence": None,
        "usage": usage or {"input_tokens": 100, "output_tokens": 20,
                           "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0},
    }


class Fake:
    """A fake Claude: records each request and answers with the next canned reply."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append({"headers": dict(request.headers), "body": json.loads(request.content or b"{}")})
        reply = self.replies.pop(0) if self.replies else _message()
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, tuple):  # (status, error body)
            status, body = reply
            return httpx2.Response(status, json=body, headers={"x-should-retry": "false"})
        return httpx2.Response(200, json=reply)

    @property
    def body(self):
        return self.requests[-1]["body"]

    @property
    def headers(self):
        return self.requests[-1]["headers"]


@pytest.fixture(autouse=True)
def _model_requests_through_the_fake_only():
    """Real model calls are off for the test run (conftest.py). These tests send requests, but only into the fake
    connection, so they turn the switch back on for themselves."""
    from pydantic_ai.models import override_allow_model_requests

    with override_allow_model_requests(True):
        yield


def _provider(fake, **kw):
    return AnthropicProvider(api_key="sk-ant-test", transport=httpx2.MockTransport(fake), **kw)


SOURCES = [Source(ref="S1", type="Document", id="d1", title="Meeting note",
                  text="Family meeting <Saturday> & lunch after")]


def _answer(provider, *, sources=SOURCES, history=(), units=1500, budget="10"):
    return provider.answer(instructions="Be helpful.", question="When is the meeting?", sources=list(sources),
                           history=list(history), limits=Limits(max_units_out=units, max_cost_usd=Decimal(budget)))


def test_the_request_asks_for_the_right_model_fallback_thinking_and_answer_format():
    fake = Fake(_message())
    _answer(_provider(fake))
    body = fake.body
    assert body["model"] == "claude-opus-5-5"
    assert "server-side-fallback-2026-07-01" in fake.headers.get("anthropic-beta", "")
    assert body["fallbacks"] == "default"
    assert body["thinking"] == {"type": "adaptive"}
    assert body["system"] in ("Be helpful.", [{"type": "text", "text": "Be helpful."}])
    fmt = body["output_config"]["format"]
    assert fmt["type"] == "json_schema" and _meaning(fmt["schema"]) == _meaning(ANSWER_SCHEMA)
    assert "title" not in ANSWER_SCHEMA  # the shared schema is never changed in place


def _meaning(schema):
    """A schema with what doesn't change its meaning removed: titles, and "type" beside an enum of strings (Pydantic
    AI drops that one; the enum alone says the same)."""
    if isinstance(schema, list):
        return [_meaning(s) for s in schema]
    if not isinstance(schema, dict):
        return schema
    out = {k: _meaning(v) for k, v in schema.items() if k != "title"}
    if "enum" in out and out.get("type") == "string" and all(isinstance(v, str) for v in out["enum"]):
        out.pop("type")
    return out


@pytest.mark.parametrize("units,budget,expected", [
    (1500, "10", 9500),     # plenty left: the answer limit plus room for thinking
    (1500, "0.05", 2500),   # little left: never more output than the rest of the month could pay for
    (1500, "0.001", 1024),  # almost nothing left: a floor, so an answer can still be written
])
def test_max_tokens_never_exceeds_what_is_left_of_the_month(units, budget, expected):
    fake = Fake(_message())
    _answer(_provider(fake), units=units, budget=budget)
    assert fake.body["max_tokens"] == expected


def test_sources_are_escaped_and_earlier_turns_are_sent_in_order():
    fake = Fake(_message())
    _answer(_provider(fake), history=[("first q", "first a"), ("second q", "second a")])
    msgs = fake.body["messages"]

    def text(m):
        c = m["content"]
        return c if isinstance(c, str) else "".join(b.get("text", "") for b in c)

    assert [(m["role"], text(m)) for m in msgs[:4]] == [
        ("user", "first q"), ("assistant", "first a"), ("user", "second q"), ("assistant", "second a")]
    last = text(msgs[-1])
    assert msgs[-1]["role"] == "user"
    assert '<source ref="S1" type="Document">' in last
    assert "Family meeting &lt;Saturday&gt; &amp; lunch after" in last
    assert "<question>\nWhen is the meeting?\n</question>" in last


def test_no_sources_says_so():
    fake = Fake(_message())
    _answer(_provider(fake), sources=[])
    content = fake.body["messages"][-1]["content"]
    text = content if isinstance(content, str) else "".join(b.get("text", "") for b in content)
    assert "<no_sources/>" in text


def test_a_normal_answer_is_read_and_its_cost_counted_at_our_prices():
    fake = Fake(_message(usage={"input_tokens": 100, "output_tokens": 20,
                                "cache_read_input_tokens": 50, "cache_creation_input_tokens": 10}))
    a = _answer(_provider(fake))
    assert a.parts == GOOD["parts"] and a.suggestions == GOOD["suggestions"] and not a.declined
    assert (a.units_in, a.units_out) == (160, 20)
    # 100 plain x $4 + 10 cache-written x $5 + 50 cache-read x $0.40, + 20 out x $20, per million = $0.00087
    assert a.cost_usd == Decimal("0.0009")


def test_prices_from_settings_are_used_for_the_cost():
    fake = Fake(_message())
    a = _answer(_provider(fake, model="claude-haiku-5-5", price_in="0.10", price_out="0.50"))
    assert fake.body["model"] == "claude-haiku-5-5"
    assert a.cost_usd == Decimal("0.0000")  # (100 x 0.10 + 20 x 0.50) per million = $0.00002


def test_a_refusal_is_declined_and_still_counted():
    fake = Fake(_message(content=[], stop="refusal"))
    a = _answer(_provider(fake))
    assert a.declined and a.parts == []
    assert a.units_in == 100 and a.cost_usd > 0


def test_an_answer_that_runs_too_long_says_so_and_is_counted():
    fake = Fake(_message('{"parts": [{"kind": "fact", "text": "The meet', stop="max_tokens"))
    a = _answer(_provider(fake))
    assert a.parts == [{"kind": "guess", "text": "That answer ran too long. Try a narrower question.", "sources": []}]
    assert a.units_out == 20 and a.cost_usd > 0
    assert len(fake.requests) == 1  # never retried behind the person's back


def test_unreadable_output_is_counted_not_retried():
    fake = Fake(_message("this is not json"))
    a = _answer(_provider(fake))
    assert a.parts == [{"kind": "guess", "text": "The answer couldn't be read. Try again.", "sources": []}]
    assert a.cost_usd > 0
    assert len(fake.requests) == 1


@pytest.mark.parametrize("status,message", [
    (401, "The assistant's API key was refused."),
    (429, "The assistant is busy. Try again in a minute."),
    (500, "The assistant couldn't answer. Try again."),
    (400, "The assistant couldn't answer. Try again."),
])
def test_provider_errors_become_plain_messages(status, message):
    fake = Fake((status, {"type": "error", "error": {"type": "x", "message": "boom"}}))
    with pytest.raises(ProviderUnavailable) as e:
        _answer(_provider(fake))
    assert str(e.value) == message


def test_a_connection_failure_becomes_a_plain_message():
    fake = Fake(*[httpx2.ConnectError("down")] * 5)
    with pytest.raises(ProviderUnavailable) as e:
        _answer(_provider(fake))
    assert str(e.value) == "Couldn't reach the assistant. Try again."


@pytest.mark.parametrize("reply", [_message(), (500, {"type": "error", "error": {"type": "x", "message": "boom"}})])
def test_the_connection_is_closed_after_each_question_even_on_error(monkeypatch, reply):
    import anthropic

    closed = []
    real_close = anthropic.AsyncAnthropic.close

    async def spy(self):
        closed.append(True)
        await real_close(self)

    monkeypatch.setattr(anthropic.AsyncAnthropic, "close", spy)
    try:
        _answer(_provider(Fake(reply)))
    except ProviderUnavailable:
        pass
    assert closed == [True]


def test_tests_cannot_reach_outside_the_machine():
    import socket

    with pytest.raises(ConnectionRefusedError, match="outside this machine"):
        socket.create_connection(("1.1.1.1", 443), timeout=2)


def test_without_the_fake_a_real_model_call_is_refused():
    from pydantic_ai.models import override_allow_model_requests

    with override_allow_model_requests(False), pytest.raises(RuntimeError, match="ALLOW_MODEL_REQUESTS"):
        _answer(AnthropicProvider(api_key="sk-ant-test"))


def test_the_engine_sends_nothing_of_its_own():
    """Pydantic AI's first-run banner, and the daily version check it starts, are off: nothing but the question
    leaves the server."""
    import os

    import pydantic_ai
    from pydantic_ai import _version_check

    from apps.platform.assistant import agent  # noqa: F401  (switching them off happens on import)

    assert pydantic_ai.BANNER_ENABLED is False
    assert os.environ.get("PYDANTIC_AI_NO_VERSION_CHECK") == "1"
    assert _version_check.version_check_enabled() is False


def test_ready_needs_a_key():
    assert AnthropicProvider(api_key="").ready() == (False, "needs an API key")
    assert AnthropicProvider(api_key="sk-ant-x").ready() == (True, "")


def test_at_the_lookup_limit_it_answers_from_what_it_found(monkeypatch):
    """Reaching the per-question lookup limit doesn't throw the lookups away: one more call, without tools,
    answers from them, and both calls are counted."""
    from decimal import Decimal
    from types import SimpleNamespace

    from apps.platform.assistant import agent
    from apps.platform.assistant.providers import Limits, Source

    calls = []

    def fake_run(**kw):
        calls.append(kw)
        if len(calls) == 1:
            return agent.Reply(output=None, finish=None, units_in=1000, units_out=100, over_limit=True)
        return agent.Reply(output={"parts": [{"kind": "fact", "text": "Found it.", "sources": ["T1"]}], "suggestions": []},
                           finish="stop", units_in=500, units_out=50)

    monkeypatch.setattr(agent, "run", fake_run)
    deps = SimpleNamespace(refs=[Source(ref="T1", type="Task", id="x", title="Fix gate", text="Fix gate, due today")])
    p = AnthropicProvider(api_key="sk-ant-test", model="claude-haiku-5-5")
    a = p.answer(instructions="i", question="q", sources=[], history=[],
                 limits=Limits(max_units_out=1500, max_cost_usd=Decimal("1")), tools=[lambda ctx: ""], deps=deps)
    assert a.parts == [{"kind": "fact", "text": "Found it.", "sources": ["T1"]}]
    assert calls[1]["tools"] is None and 'ref="T1"' in calls[1]["prompt"]
    assert (a.units_in, a.units_out) == (1500, 150)
    assert a.cost_usd == Decimal("0.0002")  # Haiku 5.5: $0.00015 + $0.0001 (each call rounded to 4 places)


def test_haiku_is_sent_without_the_server_side_fallback():
    from apps.platform.assistant.providers.anthropic import FALLBACK_MODELS, MODEL_PRICES

    assert "claude-haiku-5-5" not in FALLBACK_MODELS and "claude-opus-5-5" in FALLBACK_MODELS
    p = AnthropicProvider(api_key="k", model="claude-sonnet-5-5")
    assert (p.price_in, p.price_out) == MODEL_PRICES["claude-sonnet-5-5"]


def test_cached_input_is_counted_at_cache_prices(monkeypatch):
    from decimal import Decimal

    from apps.platform.assistant import agent
    from apps.platform.assistant.providers import Limits

    monkeypatch.setattr(agent, "run", lambda **kw: agent.Reply(
        output={"parts": [], "suggestions": []}, finish="stop", units_in=1_000_000, units_out=0,
        cache_read=600_000, cache_write=200_000))
    a = AnthropicProvider(api_key="k", model="claude-opus-5-5").answer(
        instructions="i", question="q", sources=[], history=[], limits=Limits(max_units_out=1500, max_cost_usd=Decimal("10")))
    # 200k plain at $4/M = 0.80; 200k written at 1.25x = 1.00; 600k read at 0.05x = 0.12
    assert a.cost_usd == Decimal("1.9200")


def test_reachable_looks_the_model_up_without_asking_anything():
    seen = []

    def reply(status, body):
        def handler(request):
            seen.append((request.method, request.url.path))
            return httpx2.Response(status, json=body, headers={"x-should-retry": "false"})
        return AnthropicProvider(api_key="test-key", transport=httpx2.MockTransport(handler))

    model = {"id": "claude-opus-5-5", "type": "model", "display_name": "x", "created_at": "2026-01-01T00:00:00Z"}
    assert reply(200, model).reachable() == (True, "")
    assert seen == [("GET", "/v1/models/claude-opus-5-5")]
    error = {"type": "error", "error": {"type": "x", "message": "no"}}
    assert reply(401, error).reachable() == (False, "its API key was refused")
    assert reply(404, error).reachable()[0] is False
    assert reply(500, error).reachable() == (False, "Anthropic isn't answering")
