"""Stage 7a, part 2: other apps' notifications. Only the FamilyAI app may send them, only with the switch on, codes
never reach the AI, and nothing a notification said is kept after the answer."""

from __future__ import annotations

import time

import pytest

from apps.platform.assistant import phone_notifications
from apps.platform.assistant import services as ai
from apps.platform.assistant.models import AssistantMessage
from apps.platform.assistant.providers.test import TestProvider

from .test_actions import people  # noqa: F401 - the fixture

pytestmark = pytest.mark.django_db

NOW = int(time.time() * 1000)
CHAT = {"app": "WhatsApp", "who": "Mum", "at": NOW, "text": "Bring the blue cooler on Saturday"}
CODE = {"app": "Telegram", "who": "Telegram", "at": NOW, "text": "Login code: 48291. Do not give it to anyone."}
SPLIT = {"app": "Bank", "who": "Your verification code", "at": NOW, "text": "739104"}
ASK = "Did Mum say anything on WhatsApp?"


def test_only_the_familyai_app_with_the_switch_on(family_group, people):
    ama = people["ama"]
    q = {"app": "", "who": "", "hours": 24}
    for extra in ({"notifications_allowed": True}, {"phone": True}):
        ai.ask(account=ama, family_group=family_group, question=ASK, notifications=[CHAT], notifications_query=q, **extra)
        sent = TestProvider.sent[-1]
        assert "my_notifications" not in sent["tools"] and "my_notifications" not in sent["instructions"]
        assert "blue cooler" not in str(sent)
    ai.ask(account=ama, family_group=family_group, question=ASK, phone=True, notifications_allowed=True)
    assert "my_notifications" in TestProvider.sent[-1]["tools"]


def test_the_ai_asks_and_the_phone_sends_the_matching_ones(family_group, people, monkeypatch):
    ama = people["ama"]
    monkeypatch.setattr(TestProvider, "script", [("my_notifications", {"app": "WhatsApp", "who": "Mum", "hours": 900})])
    out = ai.ask(account=ama, family_group=family_group, question=ASK, phone=True, notifications_allowed=True)
    assert out == {"needs_notifications": {"app": "WhatsApp", "who": "Mum", "hours": 24, "chosen": True}}
    assert not AssistantMessage.objects.exists()

    out = ai.ask(account=ama, family_group=family_group, question=ASK, phone=True, notifications_allowed=True,
                 notifications=[CODE, SPLIT, CHAT, "junk", {"app": "x", "at": "bad"}],
                 notifications_query=out["needs_notifications"])
    sent = TestProvider.sent[-1]
    found = [s for s in sent["sources"] if s.type == "PhoneNotification"]
    assert [s.ref for s in found] == ["N1"] and "blue cooler" in found[0].text
    assert "48291" not in str(sent) and "739104" not in str(sent)
    answer = out["messages"][-1]
    assert answer["parts"][0]["kind"] == "phone" and answer["parts"][0]["sources"] == ["N1"]
    stored = AssistantMessage.objects.get(role="answer")
    assert stored.sources[0]["title"].startswith("WhatsApp, Mum, ")
    assert "cooler" not in str(stored.sources)


def test_an_app_the_person_did_not_choose_is_said_plainly(family_group, people, monkeypatch):
    monkeypatch.setattr(TestProvider, "script", [("my_notifications", {"app": "Instagram"})])
    ai.ask(account=people["ama"], family_group=family_group, question="Anything new on Instagram?", phone=True,
           notifications_allowed=True, notifications=[],
           notifications_query={"app": "Instagram", "who": "", "hours": 24, "chosen": False})
    assert "isn't one of the apps" in TestProvider.sent[-1]["tool_outputs"][0][1]


def test_too_many_or_too_long_are_cut():
    many = [{**CHAT, "text": "x" * 3000} for _ in range(900)]
    out = phone_notifications.sources_from(many)
    assert len(out) == phone_notifications.MAX_NOTIFICATIONS and all(len(s.text) < 600 for s in out)


def test_over_the_api_only_the_familyai_surface_counts(family_group, people, monkeypatch):
    from rest_framework.test import APIClient

    seen = {}
    monkeypatch.setattr(ai, "ask", lambda **kw: seen.update(kw) or {"needs_notifications": {}})
    c = APIClient()
    c.force_authenticate(people["ama"])
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    r = c.post("/api/v1/assistant/ask/", {"question": ASK, "notifications_allowed": True, "notifications": [CHAT],
                                          "notifications_query": {"app": ""}}, format="json")
    assert r.status_code in (200, 401, 403)
    assert seen.get("phone", False) is False
