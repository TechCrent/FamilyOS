"""Stage 7b: the person's call history. Only the FamilyAI app with "Read my calls" on may send calls, the AI says
which calls it needs and the phone sends only those, and nothing but who and when is kept."""

from __future__ import annotations

import datetime
import time

import pytest
from django.utils import timezone

from apps.platform.assistant import phone_calls
from apps.platform.assistant import services as ai
from apps.platform.assistant.models import AssistantMessage
from apps.platform.assistant.providers.test import TestProvider

from .test_actions import people  # noqa: F401 - the fixture

pytestmark = pytest.mark.django_db

NOW = int(time.time() * 1000)
KOFI = {"name": "Kofi Mensah", "number": "+233244000000", "kind": "incoming", "at": NOW, "seconds": 95}
MISSED = {"name": "", "number": "0551234567", "kind": "missed", "at": NOW - 60000, "seconds": 0}


def _yesterday():
    d = (timezone.localdate() - datetime.timedelta(days=1)).isoformat()
    return {"from": d, "to": timezone.localdate().isoformat(), "who": "", "kind": "any"}


def test_calls_are_offered_only_in_familyai_with_the_switch_on(family_group, people):
    ama = people["ama"]
    ai.ask(account=ama, family_group=family_group, question="Who called me yesterday?", calls_allowed=True,
           calls=[KOFI], calls_query=_yesterday())
    sent = TestProvider.sent[-1]
    assert "my_calls" not in sent["tools"] and not [s for s in sent["sources"] if s.type == "PhoneCall"]
    ai.ask(account=ama, family_group=family_group, question="Who called me yesterday?", phone=True)
    assert "my_calls" not in TestProvider.sent[-1]["tools"]
    ai.ask(account=ama, family_group=family_group, question="Who called me yesterday?", phone=True, calls_allowed=True)
    assert "my_calls" in TestProvider.sent[-1]["tools"]


def test_the_ai_says_which_calls_and_the_phone_sends_only_those(family_group, people, monkeypatch):
    ama = people["ama"]
    q = _yesterday()
    monkeypatch.setattr(TestProvider, "script", [("my_calls", {"from_date": q["from"], "to_date": q["to"],
                                                                "who": "Kofi", "kind": "nonsense"})])
    out = ai.ask(account=ama, family_group=family_group, question="Call the person I spoke to yesterday",
                 phone=True, calls_allowed=True)
    assert out == {"needs_calls": {**q, "who": "Kofi", "kind": "any"}}
    assert not AssistantMessage.objects.exists()

    out = ai.ask(account=ama, family_group=family_group, question="Call the person I spoke to yesterday",
                 phone=True, calls_allowed=True, calls=[KOFI, MISSED], calls_query=out["needs_calls"])
    sent = TestProvider.sent[-1]
    assert "2 any calls with Kofi" in sent["tool_outputs"][0][1]
    calls = [s for s in sent["sources"] if s.type == "PhoneCall"]
    assert [s.ref for s in calls] == ["C1", "C2"]
    assert "Kofi Mensah (+233244000000)" in calls[0].text and "1 min 35 s" in calls[0].text
    assert calls[1].text.startswith("Missed call, 0551234567")
    answer = out["messages"][-1]
    assert answer["parts"][0]["kind"] == "phone"
    stored = AssistantMessage.objects.filter(role="answer").get()
    assert stored.sources[0]["type"] == "PhoneCall" and stored.sources[0]["title"].startswith("Kofi Mensah, incoming, ")
    assert "+233244000000" not in str(stored.sources)  # who and when, not the number, once there's a name


def test_texts_and_calls_can_be_asked_for_together(family_group, people, monkeypatch):
    ama = people["ama"]
    q = _yesterday()
    monkeypatch.setattr(TestProvider, "script", [("my_texts", {"from_date": q["from"], "to_date": q["to"]}),
                                                 ("my_calls", {"from_date": q["from"], "to_date": q["to"]})])
    out = ai.ask(account=ama, family_group=family_group, question="Did Kofi call or text me?", phone=True,
                 texts_allowed=True, calls_allowed=True)
    assert set(out) == {"needs_texts", "needs_calls"}


def test_at_most_fifty_calls(family_group, people):
    ama = people["ama"]
    ai.ask(account=ama, family_group=family_group, question="Who called me?", phone=True, calls_allowed=True,
           calls=[KOFI] * 200, calls_query=_yesterday())
    assert len([s for s in TestProvider.sent[-1]["sources"] if s.type == "PhoneCall"]) == phone_calls.MAX_CALLS
