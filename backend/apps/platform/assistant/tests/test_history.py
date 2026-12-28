"""The history beside the chat: Chats, and Actions for what began as a request to do something."""

from __future__ import annotations

import pytest

from apps.platform.assistant import pending
from apps.platform.assistant import services as ai
from apps.platform.assistant.providers.test import TestProvider

from .test_actions import people  # noqa: F401 - the fixture

pytestmark = pytest.mark.django_db

ALARM = [("set_timer", {"minutes": 10})]


@pytest.fixture
def ask(family_group, people):
    ama = people["ama"]
    pending.set_actions(account=ama, family_group=family_group, enabled=True)
    return lambda q, **kw: ai.ask(account=ama, family_group=family_group, question=q, phone=True, **kw)


def test_what_began_as_an_action_is_an_action_and_a_chat_stays_a_chat(family_group, people, ask, monkeypatch):
    chat = ask("What's due this week?")
    monkeypatch.setattr(TestProvider, "script", ALARM)
    did = ask("Timer for 10 minutes")
    ask("Now set a timer for it", conversation_id=chat["id"])  # a chat that later gets an action
    monkeypatch.setattr(TestProvider, "script", [])
    ask("Thanks, what else is due?", conversation_id=did["id"])  # an action that goes on as talk

    listed = {c["id"]: c for c in ai.list_conversations(account=people["ama"], family_group=family_group)}
    assert listed[chat["id"]]["kind"] == "chat" and listed[chat["id"]]["outcome"] == ""
    assert listed[did["id"]]["kind"] == "action" and listed[did["id"]]["outcome"] == "Waiting for you"

    card = did["messages"][-1]["cards"][0]
    pending.cancel(account=people["ama"], family_group=family_group, action_id=card["id"])
    listed = {c["id"]: c for c in ai.list_conversations(account=people["ama"], family_group=family_group)}
    assert listed[did["id"]]["outcome"] == "Cancelled"


def test_the_history_is_only_your_own(family_group, people, ask):
    ask("What's due this week?")
    other = next(a for name, a in people.items() if name != "ama" and hasattr(a, "person"))
    assert ai.list_conversations(account=other, family_group=family_group) == []


def test_a_screen_opens_with_the_chat_last_asked_in_there(family_group, people, ask):
    money = ask("What's due this week?", context={"area": "finance", "screen": "finance"})
    home = ask("What needs me today?", context={"area": "home", "screen": "home"})

    def opens(screen, who="ama"):
        found = ai.last_conversation(account=people[who], family_group=family_group, screen=screen)
        return found and found["id"]

    assert opens("finance") == money["id"]
    assert opens("home") == home["id"]
    assert opens("tasks") == home["id"]  # nothing asked there yet: the latest chat
    ask("And next week?", conversation_id=home["id"], context={"screen": "finance"})
    assert opens("finance") == home["id"]  # the last question asked there decides


def test_the_chat_a_screen_opens_with_is_only_your_own(family_group, people, ask):
    ask("What's due this week?", context={"screen": "finance"})
    other = next(name for name, a in people.items() if name != "ama" and hasattr(a, "person"))
    assert ai.last_conversation(account=people[other], family_group=family_group, screen="finance") is None


@pytest.mark.parametrize("screen", ["Finance", "../x", "a" * 80, "<b>", 5, None])
def test_an_odd_screen_name_is_dropped(screen):
    assert ai.screen_of({"screen": screen}) == ""
