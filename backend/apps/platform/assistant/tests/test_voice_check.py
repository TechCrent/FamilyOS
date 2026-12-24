"""Another voice asking FamilyAI something private gets "Shall I answer, Ama?" first (ADR 0005 C81)."""

from __future__ import annotations

import pytest

from apps.platform.assistant.providers.test import TestProvider
from apps.platform.assistant.tests.test_private_lock import ASK, phones  # noqa: F401
from apps.platform.authn.tests.test_familyai_link import _proof_on  # noqa: F401


@pytest.mark.django_db
def test_another_voice_asking_about_money_is_asked_back_first(phones):
    _family, ai = phones
    TestProvider.script = [("payments_due", {})]
    r = ai.call("POST", ASK, {"question": "What payments are due?", "voice": "other"})
    assert r.status_code in (200, 201), r.content
    assert r.json() == {"needs_voice": {"name": "Ama"}}
    assert "<row" not in TestProvider.sent[-1]["tool_outputs"][0]


@pytest.mark.django_db
def test_the_owners_voice_or_no_check_answers_as_usual(phones):
    _family, ai = phones
    for voice in ("mine", "unknown", ""):
        TestProvider.script = [("payments_due", {})]
        r = ai.call("POST", ASK, {"question": "What payments are due?", "voice": voice})
        assert r.status_code in (200, 201) and "needs_voice" not in r.json(), voice


@pytest.mark.django_db
def test_another_voice_still_gets_ordinary_answers(phones):
    _family, ai = phones
    TestProvider.script = [("tasks", {"which": "open"})]
    r = ai.call("POST", ASK, {"question": "Any tasks?", "voice": "other"})
    assert r.status_code in (200, 201) and "needs_voice" not in r.json()


@pytest.mark.django_db
def test_texts_sent_for_another_voice_are_not_used(phones):
    from django.utils import timezone

    _family, ai = phones
    today = timezone.localdate().isoformat()
    r = ai.call("POST", ASK, {"question": "What did MoMo send me?", "voice": "other", "texts_allowed": True,
                              "texts": [{"from": "MobileMoney", "text": "You received GHS 50",
                                         "at": int(timezone.now().timestamp() * 1000)}],
                              "texts_range": {"from": today, "to": today}})
    assert r.json() == {"needs_voice": {"name": "Ama"}}
    assert not TestProvider.sent


@pytest.mark.django_db
def test_only_the_familyai_app_can_send_a_voice_check(family_group, phones):
    family, _ai = phones
    TestProvider.script = [("payments_due", {})]
    r = family.call("POST", ASK, {"question": "What payments are due?", "voice": "other"})
    assert r.status_code in (200, 201) and "needs_voice" not in r.json()
