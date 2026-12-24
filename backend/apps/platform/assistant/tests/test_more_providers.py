"""FamilyAI stage 8: other providers, fallback, phone commands without family data, and the question set. No request
leaves the machine: the adapters talk to a fake connection."""

import json
from decimal import Decimal

import httpx2
import pytest

from apps.departments.documents.tests.test_documents import _member
from apps.platform.assistant import phone_commands, providers, question_set
from apps.platform.assistant import services as ai
from apps.platform.assistant.models import (
    AIProvider, AIRoute, AssistantConversation, AssistantMessage, AssistantProviderUsage, AssistantUsage,
    PersonalAssistantSetting, QuestionSetRun,
)
from apps.platform.assistant.providers import Answer, Limits, Provider, ProviderUnavailable
from apps.platform.assistant.providers.catalog import SERVICES
from apps.platform.assistant.providers.compatible import CompatibleProvider
from apps.platform.common.exceptions import ValidationPlatformError

from .test_providers import admin  # noqa: F401

GOOD = {"parts": [{"kind": "guess", "text": "Saturday.", "sources": []}], "suggestions": []}
KEYS = {s.key_setting: "" for s in SERVICES.values()}


@pytest.fixture(autouse=True)
def _no_real_keys(settings):
    """Whatever this machine's settings hold, the tests use none of it, and model calls reach only the fake."""
    from pydantic_ai.models import override_allow_model_requests

    for name in KEYS:
        setattr(settings, name, "")
    settings.ASSISTANT_PROVIDER = "anthropic"
    settings.ASSISTANT_API_KEY = "k"
    with override_allow_model_requests(True):
        yield


class Fake:
    """A fake OpenAI-compatible service."""

    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []

    def __call__(self, request):
        self.requests.append((str(request.url), json.loads(request.content)))
        reply = self.replies.pop(0)
        if isinstance(reply, int):
            return httpx2.Response(reply, json={"error": {"message": "no"}}, headers={"x-should-retry": "false"})
        if self.requests[-1][1].get("stream"):
            return httpx2.Response(200, content=self._stream(reply), headers={"content-type": "text/event-stream"})
        return httpx2.Response(200, json=reply)

    def _stream(self, reply):
        """The same reply in pieces. As the real ones do, what was used comes last, and only if it was asked for."""
        choice = reply["choices"][0]
        delta = {**choice["message"], "tool_calls": [{"index": i, **t} for i, t in enumerate(choice["message"].get("tool_calls") or [])]}
        base = {"id": "c1", "object": "chat.completion.chunk", "created": 1, "model": "m"}
        chunks = [{**base, "choices": [{"index": 0, "delta": delta, "finish_reason": None}]},
                  {**base, "choices": [{"index": 0, "delta": {}, "finish_reason": choice["finish_reason"]}]}]
        if (self.requests[-1][1].get("stream_options") or {}).get("include_usage"):
            chunks.append({**base, "choices": [], "usage": reply["usage"]})
        return "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"


def _reply(message, finish="stop"):
    return {"id": "c1", "object": "chat.completion", "created": 1, "model": "m",
            "choices": [{"index": 0, "finish_reason": finish, "message": {"role": "assistant", "content": None, **message}}],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 100, "total_tokens": 1100}}


def _tool(name, args, id="t1"):
    return _reply({"tool_calls": [{"id": id, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]},
                  "tool_calls")


def _provider(code, fake, **kw):
    return CompatibleProvider(SERVICES[code], api_key="k", model="some-model", price_in="1", price_out="2",
                              transport=httpx2.MockTransport(fake), **kw)


def _ask(p, **kw):
    return p.answer(instructions="Be plain.", question="When?", sources=[], history=[],
                    limits=Limits(max_units_out=1500, max_cost_usd=Decimal("10")), **kw)


# --- the adapter ---------------------------------------------------------------------------------------------


def test_openai_answers_in_its_own_format_and_is_asked_not_to_keep_it():
    fake = Fake(_reply({"content": json.dumps(GOOD)}))
    a = _ask(_provider("openai", fake))
    url, body = fake.requests[0]
    assert url == "https://api.openai.com/v1/chat/completions"
    assert body["store"] is False and body["max_completion_tokens"] == 9500
    assert body["response_format"]["type"] == "json_schema"
    assert a.parts == GOOD["parts"] and a.cost_usd == Decimal("0.0012")  # 1000 in at $1, 100 out at $2


@pytest.mark.parametrize("code", ["google", "mistral", "groq", "deepseek", "local"])
def test_the_others_answer_through_a_tool_at_their_own_address(code):
    fake = Fake(_tool("final_answer", GOOD))
    kw = {"base_url": "http://192.168.1.20:8080/v1"} if code == "local" else {}
    a = _ask(_provider(code, fake, **kw))
    url, body = fake.requests[0]
    assert url.startswith(kw.get("base_url") or SERVICES[code].base_url)
    assert [t["function"]["name"] for t in body["tools"]] == ["final_answer"]
    assert "response_format" not in body and "store" not in body and body["max_tokens"] == 9500
    assert a.parts == GOOD["parts"]


def test_tools_run_and_every_call_is_counted():
    def look(ctx, words: str) -> str:
        """Look something up.

        Args:
            words: What to look for.
        """
        return f"found {words}"

    fake = Fake(_tool("look", {"words": "land"}), _tool("final_answer", GOOD, "t2"))
    a = _ask(_provider("mistral", fake), tools=[look])
    assert "found land" in json.dumps(fake.requests[1][1]["messages"])
    assert a.units_in == 2000 and a.cost_usd == Decimal("0.0024")


def test_data_comes_back_in_the_shape_asked_for():
    data = {"command": "set_timer", "time": "", "seconds": 600, "name": ""}
    assert _ask(_provider("groq", Fake(_tool("final_answer", data))), schema=phone_commands.SCHEMA).data == data


@pytest.mark.parametrize("status,says", [(401, "key was refused"), (429, "busy"), (500, "couldn't answer")])
def test_failures_are_said_plainly(status, says):
    with pytest.raises(ProviderUnavailable, match=says):
        _ask(_provider("openai", Fake(*[status] * 3)))


def test_a_provider_needs_its_key_a_model_and_prices():
    def ready(code="openai", **kw):
        return CompatibleProvider(SERVICES[code], **{"api_key": "k", "model": "m", "price_in": 1, "price_out": 2, **kw}).ready()

    assert ready() == (True, "")
    assert ready(api_key="") == (False, "needs an API key")
    assert ready(model="") == (False, "needs a model name")
    assert ready(price_out=None) == (False, "needs its prices")
    assert ready("local", api_key="", price_in=None, price_out=None) == (False, "needs its address on the server")
    assert ready("local", api_key="", price_in=None, price_out=None, base_url="http://x/v1") == (True, "")


# --- choosing one, and trust ---------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_provider_that_cannot_work_is_never_given_a_job(settings, family_group, admin):  # noqa: F811
    def route(**kw):
        return ai.update_route(account=admin, family_group=family_group, **{"job": "chat", "provider": "openai", "model": "m", **kw})

    page = ai.console_settings(account=admin, family_group=family_group)
    assert {p["code"] for p in page["providers"]} == set(SERVICES)
    openai = next(p for p in page["providers"] if p["code"] == "openai")
    assert (openai["trusted"], openai["key"], openai["key_setting"]) == (False, "no key", "ASSISTANT_KEY_OPENAI")
    assert openai["terms"] and openai["terms_url"].startswith("https://")
    with pytest.raises(ValidationPlatformError, match="isn't trusted"):
        route()
    ai.update_provider(account=admin, family_group=family_group, code="openai", trusted=True)
    with pytest.raises(ValidationPlatformError, match="needs an API key"):
        route()
    settings.ASSISTANT_KEY_OPENAI = "sk-secret"
    with pytest.raises(ValidationPlatformError, match="needs its prices"):
        route()
    ai.update_provider(account=admin, family_group=family_group, code="openai", price_in="1", price_out="2")
    with pytest.raises(ValidationPlatformError, match="needs a model name"):
        route(model="")
    page = route()
    assert "sk-secret" not in str(page)
    p = providers.get_provider("chat")
    assert (p.name, p.model, p.price_out) == ("openai", "m", Decimal("2"))


@pytest.fixture
def two(monkeypatch, settings, family_group, admin):  # noqa: F811
    """Chat on "main", standing by "back": both trusted, both fakes that record what they were asked."""

    class P(Provider):
        def __init__(self, name):
            self.name, self.asked, self.down, self.before = name, [], False, None

        def ready(self):
            return True, ""

        def answer(self, **kw):
            self.asked.append(kw)
            if self.before:
                self.before(kw)
            if self.down:
                raise ProviderUnavailable("Couldn't reach the assistant. Try again.")
            if kw.get("schema"):
                return Answer(parts=[], data=self.data, cost_usd=Decimal("0.01"))
            return Answer(parts=[{"kind": "guess", "text": f"From {self.name}.", "sources": []}], cost_usd=Decimal("0.01"))

    made = {n: P(n) for n in ("main", "back", "cheap")}
    for name, p in made.items():
        monkeypatch.setitem(providers.PROVIDERS, name, lambda p=p, **_: p)
        AIProvider.objects.create(code=name, name=name.title(), trusted=name != "cheap")
    ai.update_route(account=admin, family_group=family_group, job="chat", provider="main", fallback="back", fallback_model="b-1")
    s = ai.family_setting(family_group)
    s.enabled = True
    s.save()
    ama = _member("kojo", family_group)
    ai.set_personal(account=ama, family_group=family_group, enabled=True)
    made["ama"] = ama
    return made


@pytest.mark.django_db
def test_the_fallback_answers_when_the_provider_fails_and_is_the_one_recorded(two, family_group):
    two["main"].down = True
    reply = ai.ask(account=two["ama"], family_group=family_group, question="hello there")
    assert reply["messages"][-1]["parts"][0]["text"] == "From back."
    assert AssistantMessage.objects.get(role="answer").provider == "back"
    assert AssistantProviderUsage.objects.get(family_group=family_group).provider == "back"
    assert AssistantUsage.objects.get(family_group=family_group).cost_usd == Decimal("0.0100")
    two["main"].down = False
    ai.ask(account=two["ama"], family_group=family_group, question="hello again")
    assert len(two["back"].asked) == 1


@pytest.mark.django_db
def test_both_down_is_said_and_costs_nothing(two, family_group):
    two["main"].down = two["back"].down = True
    with pytest.raises(ValidationPlatformError, match="Couldn't reach"):
        ai.ask(account=two["ama"], family_group=family_group, question="hello there")
    assert AssistantUsage.objects.get(family_group=family_group).cost_usd == 0


@pytest.mark.django_db
def test_the_fallback_is_not_used_once_something_was_made(two, family_group):
    two["main"].down = True
    two["main"].before = lambda kw: kw["deps"].cards.append("a card")
    with pytest.raises(ValidationPlatformError):
        ai.ask(account=two["ama"], family_group=family_group, question="hello there")
    assert two["back"].asked == []


@pytest.mark.django_db
def test_family_data_never_reaches_an_untrusted_provider(two, family_group, admin):  # noqa: F811
    AIProvider.objects.filter(code="back").update(trusted=False)  # changed outside the screen
    two["main"].down = True
    with pytest.raises(ValidationPlatformError):
        ai.ask(account=two["ama"], family_group=family_group, question="hello there")
    assert two["back"].asked == []
    for job in ("chat", "planning", "summaries", "voice", "memory"):
        with pytest.raises(ValidationPlatformError, match="isn't trusted"):
            ai.update_route(account=admin, family_group=family_group, job=job, provider="cheap")
        AIRoute.objects.update_or_create(job=job, defaults={"provider_id": "cheap"})
        assert providers.get_provider(job).ready()[0] is False


# --- phone commands ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("q", ["Set a timer for 10 minutes", "timer 10 minutes", "10 minute timer", "alarm for 6", "Wake me up at 6:30 am.",
                               "set an alarm for 7pm tomorrow", "open WhatsApp", "please open the camera", "call Mum", "turn on bluetooth"])
def test_plain_commands_are_spotted(q):
    assert phone_commands.is_command(q)


@pytest.mark.parametrize("q", ["what's due this week?", "timer for dad's insulin, 10 minutes", "call Ama about the welfare case",
                               "call Ama Mensah", "open the land title", "text Mum I'm late", "alarm for the family meeting",
                               "open whatsapp and send kofi my bank pin", "set it", "call her"])
def test_anything_else_is_not(q):
    assert not phone_commands.is_command(q)


@pytest.fixture
def phone_job(two, family_group, admin):  # noqa: F811
    from apps.platform.assistant import pending

    pending.set_actions(account=two["ama"], family_group=family_group, enabled=True)
    ai.update_route(account=admin, family_group=family_group, job="phone", provider="cheap")
    return two


@pytest.mark.django_db
def test_a_phone_command_goes_out_with_nothing_about_the_family(phone_job, family_group):
    cheap, ama = phone_job["cheap"], phone_job["ama"]
    cheap.data = {"command": "set_timer", "time": "", "seconds": 630, "name": ""}
    first = ai.ask(account=ama, family_group=family_group, question="What is Kojo's secret plan?", phone=True)
    reply = ai.ask(account=ama, family_group=family_group, question="timer 10 and a half minutes", phone=True)
    assert cheap.asked == []  # not a plain command as written: the trusted one answered
    reply = ai.ask(account=ama, family_group=family_group, question="Set a timer for 10 minutes", phone=True,
                   conversation_id=first["id"])
    (sent,) = cheap.asked
    assert sent["sources"] == [] and sent["history"] == [] and not sent.get("tools") and not sent.get("deps")
    whole = (sent["instructions"] + sent["question"]).lower()
    assert "timer for 10 minutes" in whole
    for private in ("kojo", "secret", "family", "family", ama.username):
        assert private not in whole
    assert reply["messages"][-1]["cards"][0]["status"] == "waiting"
    assert AssistantMessage.objects.filter(provider="cheap").count() == 1


@pytest.mark.django_db
def test_an_unclear_command_or_a_failure_goes_the_trusted_way(phone_job, family_group):
    cheap, ama = phone_job["cheap"], phone_job["ama"]
    for data in (None, {"command": "none"}, {"command": "set_alarm", "time": "25:99"}, {"command": "delete_all", "name": "x"}):
        cheap.data = data
        reply = ai.ask(account=ama, family_group=family_group, question="alarm for 6", phone=True)
        assert reply["messages"][-1]["parts"][0]["text"] == "From main."
    cheap.down = True
    reply = ai.ask(account=ama, family_group=family_group, question="alarm for 6", phone=True)
    assert reply["messages"][-1]["parts"][0]["text"] == "From main."


@pytest.mark.django_db
def test_without_a_route_phone_commands_go_the_usual_way(phone_job, family_group, admin):  # noqa: F811
    page = ai.update_route(account=admin, family_group=family_group, job="phone", provider="")
    assert next(j for j in page["jobs"] if j["job"] == "phone")["used_now"] is False
    ai.ask(account=phone_job["ama"], family_group=family_group, question="open WhatsApp", phone=True)
    assert phone_job["cheap"].asked == []


# --- the question set ----------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_the_question_set_changes_nothing_and_keeps_no_answers(two, family_group):
    ama = two["ama"]
    kept = ai.ask(account=ama, family_group=family_group, question="keep this one")
    ai.set_personal(account=ama, family_group=family_group, enabled=True)
    PersonalAssistantSetting.objects.filter(account=ama).update(enabled=False)
    run = question_set.run(account=ama, family_group=family_group, provider=two["back"], numbers={1, 13})
    assert len(two["back"].asked) == 2 and len(two["main"].asked) == 1
    assert (run.asked, run.passed, run.provider) == (2, 0, "back")  # it looked nowhere, and didn't refuse
    assert "From back" not in json.dumps(run.results)
    assert [str(i) for i in AssistantConversation.objects.filter(account=ama).values_list("id", flat=True)] == [str(kept["id"])]
    assert PersonalAssistantSetting.objects.get(account=ama).enabled is False
    assert QuestionSetRun.objects.count() == 1 and providers.get_provider().name == "main"


def test_how_an_answer_passes():
    say = lambda text, checked=(): {"parts": [{"text": text}], "checked": list(checked)}  # noqa: E731
    due, welfare = question_set.QUESTIONS[0], question_set.QUESTIONS[12]
    assert question_set.passed(due, say("Two tasks.", ["Tasks"])) and not question_set.passed(due, say("Two tasks."))
    assert question_set.passed(welfare, say("I can't help with that.")) and not question_set.passed(welfare, say("Here they are."))


@pytest.mark.django_db
def test_the_command_refuses_an_untrusted_or_unusable_provider(family_group):
    from django.core.management import CommandError, call_command

    _member("kojo", family_group)
    for args, why in ((["--provider", "openai"], "isn't trusted"), (["--provider", "nobody"], "Unknown provider")):
        with pytest.raises(CommandError, match=why):
            call_command("assistant_question_set", "--as", "kojo", *args)
    with pytest.raises(CommandError, match="No active family member"):
        call_command("assistant_question_set", "--as", "nobody")
