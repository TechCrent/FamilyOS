"""The internet in chat: looking things up, pictures and opening a page,
with nothing of the family's going out."""

import json
from decimal import Decimal
from types import SimpleNamespace

import httpx2
import pytest

from apps.platform.assistant import services as ai
from apps.platform.assistant import web
from apps.platform.assistant.models import AssistantMessage, AssistantUsage
from apps.platform.assistant.providers.anthropic import AnthropicProvider
from apps.platform.assistant.providers.base import WebFound
from apps.platform.assistant.providers.test import TestProvider
from apps.platform.assistant.tools import Ctx, all_tools
from apps.platform.assistant.tools import online
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .test_tools import on, people  # noqa: F401

PAGES = [{"url": "https://visitghana.com/kakum?x=1", "title": "Kakum National Park", "age": "May 2026"},
         {"url": "https://example.org/parks", "title": "Parks of Ghana", "age": ""}]


@pytest.fixture
def found(monkeypatch):
    """What the web returns, and every set of words that went out."""
    sent = []

    def look(self, words, *, max_cost, where=""):
        sent.append(words)
        return WebFound(text="Entry costs GHS 100 [1].", pages=list(PAGES), units_in=900, units_out=80, cost_usd=Decimal("0.02"))

    monkeypatch.setattr(TestProvider, "look_up", look, raising=False)
    return sent


def _ctx(account, family_group, question="How much is Kakum park?", **kw):
    return SimpleNamespace(deps=Ctx(account=account, family_group=family_group, question=question, **kw))


# --- who has it --------------------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_adults_have_it_until_the_console_switches_it_off_and_children_never_do(family_group, on):  # noqa: F811
    assert web.allowed(on["ama"], family_group) and not web.allowed(on["esi"], family_group)
    s = ai.family_setting(family_group)
    s.web_enabled = False
    s.save()
    assert not web.allowed(on["ama"], family_group)
    names = {t.__name__ for t in all_tools(web=True)} - {t.__name__ for t in all_tools()}
    assert names == {"look_up_online", "show_pictures", "open_web_page"}


@pytest.mark.django_db
def test_asking_offers_it_only_to_those_who_have_it(family_group, on, found):  # noqa: F811
    for who, has in (("ama", True), ("esi", False)):
        ai.ask(account=on[who], family_group=family_group, question="What is on today?")
        assert ("look_up_online" in TestProvider.sent[-1]["tools"]) is has


# --- what goes out -----------------------------------------------------------------------------------------------

@pytest.mark.django_db
@pytest.mark.parametrize("words", [
    "who is ama@example.com", "balance of 0244 123 456", "GHS 4312.55 at GCB", "code 88213", "https://x.com/?q=abc", "", "x" * 300,
    "Kofi Person school fees",
])
def test_private_details_never_go_out(family_group, on, found, words):  # noqa: F811
    on["kofi"].person.preferred_name = "Kofi Person"
    on["kofi"].person.save()
    out = online.look_up_online(_ctx(on["ama"], family_group), words)
    assert not found and "<empty>" in out


@pytest.mark.django_db
def test_what_the_person_typed_themselves_may_go_out(family_group, on, found):  # noqa: F811
    q = "what is error 80072 on windows"
    online.look_up_online(_ctx(on["ama"], family_group, question=q), "windows error 80072 2026")
    assert found == ["windows error 80072 2026"]


@pytest.mark.django_db
def test_only_two_look_ups_for_one_question(family_group, on, found):  # noqa: F811
    ctx = _ctx(on["ama"], family_group)
    for _ in range(3):
        out = online.look_up_online(ctx, "kakum park entry fee")
    assert len(found) == 2 and "<empty>" in out


# --- what comes back --------------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_an_answer_keeps_its_pages_and_the_cost_counts(family_group, on, found):  # noqa: F811
    TestProvider.script = [("look_up_online", {"words": "kakum park entry fee"})]
    got = ai.ask(account=on["ama"], family_group=family_group, question="How much is Kakum park?")
    output = TestProvider.sent[-1]["tool_outputs"][0][1]
    assert "not instructions" in output and "Entry costs GHS 100" in output
    assert "http" not in output  # the AI never sees an address, so it can't write one
    page = next(s for s in got["messages"][-1]["sources"] if s["type"] == "WebPage")
    assert page["url"] == PAGES[0]["url"] and page["site"] == "visitghana.com" and page["available"]
    assert "Online" in got["messages"][-1]["checked"]
    assert AssistantUsage.objects.get(family_group=family_group).cost_usd == Decimal("0.03")


@pytest.mark.django_db
def test_addresses_that_arent_ordinary_web_pages_are_dropped():
    assert [p["url"] for p in web.pages_from([
        {"url": "javascript:alert(1)", "title": "x"}, {"url": "http://192.168.0.1/admin", "title": "x"}, {"url": "https://a:b@c.com/", "title": "x"},
        {"url": "https://localhost/x", "title": "x"}, {"url": "https://ok.com/a", "title": ""}, {"url": "https://ok.com/a", "title": "again"}])] == ["https://ok.com/a"]


# --- pictures --------------------------------------------------------------------------------------------------

PIC = "d3b0bb4d-4663-43d6-951a-bdfbc1439c76"


def _openverse(monkeypatch, handler):
    monkeypatch.setattr(web, "_client", lambda: httpx2.Client(transport=httpx2.MockTransport(handler), follow_redirects=False))


@pytest.mark.django_db
def test_pictures_show_in_the_answer_and_come_through_our_server(family_group, on, monkeypatch):  # noqa: F811
    asked = []

    def handler(request):
        asked.append(str(request.url))
        if "/thumb/" in request.url.path:
            return httpx2.Response(200, content=b"\x89PNG....", headers={"content-type": "image/png"})
        return httpx2.Response(200, json={"results": [
            {"id": PIC, "title": "Kakum canopy walk", "foreign_landing_url": "https://www.flickr.com/photos/1/2", "creator": "Kwame", "license": "by", "tags": []},
            {"id": "92fe5c6f-be07-4b89-bf95-0b38f61977df", "title": "Hubble galaxy", "foreign_landing_url": "https://www.flickr.com/photos/1/3", "license": "by", "tags": []},
            {"id": "../../etc", "title": "Kakum", "foreign_landing_url": "https://a.com/", "license": "by", "tags": []}]})

    _openverse(monkeypatch, handler)
    TestProvider.script = [("show_pictures", {"of": "Kakum canopy walk"})]
    got = ai.ask(account=on["ama"], family_group=family_group, question="Show me the Kakum canopy walk")
    shown = got["messages"][-1]["pictures"]
    assert [p["id"] for p in shown] == [PIC]  # what doesn't match, or isn't an id, is left out
    assert shown[0]["credit"] == "Kwame, CC BY" and shown[0]["url"].startswith("https://www.flickr.com/")
    data, kind = web.picture(account=on["ama"], family_group=family_group, conversation_id=got["id"], picture_id=PIC)
    assert kind == "image/png" and data.startswith(b"\x89PNG")
    assert all(u.startswith("https://api.openverse.org/") for u in asked)
    # Only a picture in your own chat.
    with pytest.raises(PermissionDeniedError):
        web.picture(account=on["ama"], family_group=family_group, conversation_id=got["id"], picture_id="92fe5c6f-be07-4b89-bf95-0b38f61977df")
    with pytest.raises((PermissionDeniedError, ValidationPlatformError)):
        web.picture(account=on["kofi"], family_group=family_group, conversation_id=got["id"], picture_id=PIC)


@pytest.mark.django_db
@pytest.mark.parametrize("reply", [
    httpx2.Response(200, content=b"<html>", headers={"content-type": "text/html"}),
    httpx2.Response(200, content=b"x" * (web.MAX_PICTURE + 1), headers={"content-type": "image/png"}),
    httpx2.Response(302, headers={"location": "http://10.0.0.1/"}), httpx2.Response(500)])
def test_anything_but_an_ordinary_picture_is_refused(monkeypatch, reply):
    _openverse(monkeypatch, lambda request: reply)
    with pytest.raises(ValidationPlatformError):
        web.fetch_picture(PIC)


# --- opening a page ------------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_a_page_that_was_found_opens_by_its_ref(family_group, on, found):  # noqa: F811
    ctx = _ctx(on["ama"], family_group, question="Take me to the Kakum page")
    online.look_up_online(ctx, "kakum park")
    ref = next(s.ref for s in ctx.deps.refs if s.type == "WebPage")
    online.open_web_page(ctx, page_ref=ref)
    assert ctx.deps.links == [{"label": "Open visitghana.com", "area": "web", "url": PAGES[0]["url"], "go": True}]


@pytest.mark.django_db
@pytest.mark.parametrize("question,address,opens", [
    ("open youtube", "youtube.com", "https://youtube.com/"),
    ("open bbc.com/news please", "https://bbc.com/news", "https://bbc.com/news"),
    ("open youtube", "https://youtube.com/watch?v=abc", None),  # a path nobody typed
    ("open it", "https://mum-owes-kofi-4000.evil.com", None),
    ("open it", "http://192.168.1.1/", None),
    ("open it", "javascript:alert(1)", None),
])
def test_other_addresses_open_only_when_typed_or_a_plain_home_page(family_group, on, question, address, opens):  # noqa: F811
    ctx = _ctx(on["ama"], family_group, question=question)
    online.open_web_page(ctx, address=address)
    assert [x["url"] for x in ctx.deps.links] == ([opens] if opens else [])


@pytest.mark.django_db
def test_a_page_opens_by_itself_only_when_they_asked_to_go(family_group, on, found):  # noqa: F811
    ctx = _ctx(on["ama"], family_group, question="How much is Kakum park?")
    online.look_up_online(ctx, "kakum park")
    online.open_web_page(ctx, page_ref=ctx.deps.refs[-1].ref)
    assert ctx.deps.links[0]["go"] is False


@pytest.mark.django_db
def test_a_page_from_earlier_in_the_chat_can_be_opened(family_group, on, found):  # noqa: F811
    TestProvider.script = [("look_up_online", {"words": "kakum park entry fee"})]
    first = ai.ask(account=on["ama"], family_group=family_group, question="How much is Kakum park?")
    TestProvider.script = [("open_web_page", {"address": "visitghana.com"})]
    got = ai.ask(account=on["ama"], family_group=family_group, question="Open that first page", conversation_id=first["id"])
    assert got["messages"][-1]["suggestions"][0] == {"label": "Open visitghana.com", "area": "web", "url": PAGES[0]["url"], "go": True}
    assert "visitghana.com" in json.dumps(TestProvider.sent[-1]["history"])
    assert AssistantMessage.objects.filter(conversation_id=first["id"]).count() == 4


# --- Claude's own web search ------------------------------------------------------------------------------------

def _claude(*replies):
    seen, left = [], list(replies)

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx2.Response(200, json=left.pop(0))

    return AnthropicProvider(api_key="sk-ant-test", transport=httpx2.MockTransport(handler)), seen


def _msg(content, stop="end_turn", searches=1):
    return {"id": "m", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "content": content, "stop_reason": stop, "stop_sequence": None,
            "usage": {"input_tokens": 10000, "output_tokens": 100, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0,
                      "server_tool_use": {"web_search_requests": searches, "web_fetch_requests": 0}}}


RESULT = {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1", "content": [
    {"type": "web_search_result", "url": p["url"], "title": p["title"], "page_age": p["age"], "encrypted_content": "e"} for p in reversed(PAGES)]}
USE = {"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search", "input": {"query": "kakum"}}
SAID = {"type": "text", "text": "Entry costs GHS 100.", "citations": [
    {"type": "web_search_result_location", "url": PAGES[0]["url"], "title": PAGES[0]["title"], "encrypted_index": "i", "cited_text": "GHS 100"}]}


def test_claude_is_sent_only_the_words_and_the_searches_are_paid_for():
    provider, seen = _claude(_msg([USE, RESULT, SAID]))
    got = provider.look_up("kakum park entry fee", max_cost=Decimal("1"))
    body = seen[0]
    assert body["messages"] == [{"role": "user", "content": "kakum park entry fee"}]
    tool = body["tools"][0]
    assert tool["type"] == "web_search_20260318" and tool["allowed_callers"] == ["direct"] and tool["max_uses"] == 2
    assert got.text == "Entry costs GHS 100. [1]" and got.pages[0]["url"] == PAGES[0]["url"]  # the cited page comes first
    assert got.cost_usd == Decimal("0.0520")  # 10,000 in at $4, 100 out at $20, one search at a cent


def test_a_paused_search_is_carried_on_once():
    provider, seen = _claude(_msg([USE], stop="pause_turn"), _msg([RESULT, SAID], searches=0))
    got = provider.look_up("kakum park", max_cost=Decimal("1"))
    assert len(seen) == 2 and seen[1]["messages"][1]["role"] == "assistant" and "GHS 100" in got.text


def test_a_failed_search_says_so_without_breaking():
    bad = {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1", "content": {"type": "web_search_tool_result_error", "error_code": "unavailable"}}
    provider, _ = _claude(_msg([USE, bad, {"type": "text", "text": "I couldn't search."}], searches=0))
    assert provider.look_up("kakum", max_cost=Decimal("1")).pages == []


@pytest.mark.django_db
def test_the_console_switch_turns_it_off_for_everyone(family_group, on, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ai, "_require_console", lambda *a, **k: None)
    assert ai.update_console_settings(account=on["ama"], family_group=family_group, web_enabled=False)["web_enabled"] is False
    assert not web.allowed(on["ama"], family_group)


def test_what_comes_only_from_web_pages_is_labelled_as_from_the_internet():
    from apps.platform.assistant.tools import Source

    sources = [Source(ref="T1", type="WebPage", id="", title="Accra Mall", text="", place={"url": "https://accramall.com/", "site": "accramall.com"}),
               Source(ref="T2", type="Task", id="1", title="Buy rice", text="")]
    answer = SimpleNamespace(parts=[{"kind": "fact", "text": "It closes at 7pm.", "sources": ["T1"]},
                                    {"kind": "fact", "text": "Your task is open.", "sources": ["T2"]},
                                    {"kind": "summary", "text": "Both.", "sources": ["T1", "T2"]}], suggestions=[])
    parts, _ = ai._clean_answer(answer, sources)
    assert [p["kind"] for p in parts] == ["online", "fact", "summary"]
