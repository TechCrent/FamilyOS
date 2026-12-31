"""Stage 7a: texts from the person's phone. Only the FamilyAI app may send them, codes never reach the AI, money
alerts may, and nothing of a text is kept as a source after the answer."""

from __future__ import annotations

import datetime
import time
from pathlib import Path

import pytest
from django.utils import timezone

from apps.platform.assistant import phone_texts
from apps.platform.assistant import services as ai
from apps.platform.assistant.models import AssistantMessage
from apps.platform.assistant.providers.test import TestProvider

from .test_actions import people  # noqa: F401 - the fixture

pytestmark = pytest.mark.django_db

NOW = int(time.time() * 1000)
MOMO = {"from": "MobileMoney", "at": NOW, "text": "Payment received for GHS 150.00 from KOFI MENSAH 0244000000. "
        "Current Balance: GHS 620.50. Transaction ID: 51234567890."}
OTP = {"from": "Ecobank", "at": NOW, "text": "Your OTP is 482913. Do not share it with anyone."}


@pytest.mark.parametrize("text", [
    "Your OTP is 482913. Do not share it.",
    "482913 is your verification code for Hubtel",
    "Use code 7731 to confirm your MoMo withdrawal",
    "Your new MoMo PIN is 1234",
    "Your password: 99887766",
    "G-Money: your one-time passcode is 552211",
    "Your WhatsApp code: 123-456",
    "Your verification code is 482 913",
    "Use 482913 to log in to your account",
    "Your login code is K7QF2M",
    "<#> 123-456 is your WhatsApp code",
    "K7QF-2M9X is your sign-in code",
    "Enter 4829 to continue",
    "OTP: 7F3K9Q",
    "482913 to sign in to Hubtel",
])
def test_codes_and_pins_are_secret(text):
    assert phone_texts.is_secret(text)


@pytest.mark.parametrize("text", [
    MOMO["text"],
    "Cash Out of GHS 200.00 to agent 0551234567 successful. Fee GHS 2.00. Balance GHS 410.50. Ref 8812345678.",
    "Telecel Cash: You have received GHS 75.00 from AMA. Your balance is GHS 90.00.",
    "Never share your PIN with anyone. MTN will never ask for it.",
    "Your ECG prepaid token purchase of GHS 100 was successful.",
    "QGH7TR55XY Confirmed. Ksh 1,500.00 sent to JANE 0712345678. New balance is Ksh 2,300.00.",
    "Payment of GHS 120.00 received. Transaction code: QGH7TR55. Balance GHS 90.00.",
    "Your order AB1234 is ready for pickup.",
    "Meet me at 12 30, use the 200 cedis to buy rice",
    "Use 0244123456 to reach me",
    "The code is ready, call me at 5",
])
def test_money_alerts_are_not_secret(text):
    assert not phone_texts.is_secret(text)


def test_the_phone_has_the_same_rules():
    """The phone drops codes first, so a rule changed in one place only would let them leave it."""
    app = Path(__file__).resolve().parents[5] / "apps" / "familyai"
    if not app.exists():
        pytest.skip("only the backend is here")
    kotlin = "modules/phone-actions/android/src/main/java/expo/modules/phoneactions/NotificationRules.kt"
    for name in ("lib/texts.ts", kotlin):
        text = (app / name).read_text(encoding="utf-8")
        for rule in (phone_texts._SECRET_WORDS, phone_texts._DIGITS, phone_texts._MIXED, phone_texts._OTHER_KINDS,
                     *phone_texts._SHAPES, phone_texts._PIN_SHARED.pattern):
            assert rule in text, (name, rule)


def _range(days=30):
    today = timezone.localdate()
    return {"from": (today - datetime.timedelta(days=days)).isoformat(), "to": today.isoformat()}


def test_only_the_familyai_app_can_send_texts(family_group, people):
    ama = people["ama"]
    ai.ask(account=ama, family_group=family_group, question="Did MoMo send me money today?", texts_allowed=True,
           texts=[MOMO], texts_range=_range())
    assert not [s for s in TestProvider.sent[-1]["sources"] if s.type == "PhoneText"]
    assert "my_texts" not in TestProvider.sent[-1]["tools"]


def test_texts_are_offered_only_with_the_switch_on(family_group, people):
    ama = people["ama"]
    ai.ask(account=ama, family_group=family_group, question="How much did I spend?", phone=True)
    assert "my_texts" not in TestProvider.sent[-1]["tools"]
    ai.ask(account=ama, family_group=family_group, question="How much did I spend?", phone=True, texts_allowed=True)
    assert "my_texts" in TestProvider.sent[-1]["tools"] and "my_texts" in TestProvider.sent[-1]["instructions"]


def test_the_ai_asks_for_dates_and_the_phone_sends_them(family_group, people, monkeypatch):
    ama = people["ama"]
    want = _range(400)  # more than three months: cut to the most the phone may send
    monkeypatch.setattr(TestProvider, "script", [("my_texts", {"from_date": want["from"], "to_date": want["to"]})])
    out = ai.ask(account=ama, family_group=family_group, question="How much digital money did I spend this month?",
                 phone=True, texts_allowed=True)
    assert out["needs_texts"]["to"] == want["to"]
    assert out["needs_texts"]["from"] == (timezone.localdate() - datetime.timedelta(days=phone_texts.MAX_DAYS)).isoformat()
    assert not AssistantMessage.objects.exists()  # nothing saved for the first pass

    out = ai.ask(account=ama, family_group=family_group, question="How much digital money did I spend this month?",
                 phone=True, texts_allowed=True, texts=[OTP, MOMO, {"from": "x", "at": "bad", "text": ""}],
                 texts_range=out["needs_texts"])
    assert "needs_texts" not in out
    sent = TestProvider.sent[-1]
    assert "P1" in sent["tool_outputs"][0][1] and "1 texts" in sent["tool_outputs"][0][1]
    texts = [s for s in sent["sources"] if s.type == "PhoneText"]
    assert [s.ref for s in texts] == ["P1"] and "KOFI MENSAH" in texts[0].text
    assert "482913" not in str(sent)  # codes never reach the AI
    answer = out["messages"][-1]
    assert answer["parts"][0]["kind"] == "phone" and answer["parts"][0]["sources"] == ["P1"]
    # Which text it was stays (sender and time), the text itself doesn't.
    stored = AssistantMessage.objects.filter(role="answer").get()
    assert stored.sources[0]["type"] == "PhoneText" and stored.sources[0]["title"].startswith("MobileMoney, ")
    assert "KOFI" not in str(stored.sources)
    assert answer["sources"][0]["available"] is True


def test_too_many_or_too_long_texts_are_cut(family_group, people):
    ama = people["ama"]
    many = [{"from": "Bank", "at": NOW, "text": "Debit alert " + "x" * 2000} for _ in range(900)]
    ai.ask(account=ama, family_group=family_group, question="What did my bank text me?", phone=True,
           texts_allowed=True, texts=many, texts_range=_range())
    texts = [s for s in TestProvider.sent[-1]["sources"] if s.type == "PhoneText"]
    assert len(texts) == phone_texts.MAX_TEXTS and all(len(s.text) < 500 for s in texts)
