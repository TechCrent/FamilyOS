"""Buttons that can't be undone wait for "Do it" whatever the phone's language, and without a name too (ADR 0005 C24, C93)."""

import re
from pathlib import Path

import pytest

from apps.platform.assistant import pending, use_apps
from apps.platform.assistant.providers.test import TestProvider
from apps.platform.assistant.tests.test_actions import people  # noqa: F401  (fixture)
from apps.platform.assistant.tests.test_phone_actions import _card, _confirm
from apps.platform.assistant.tests.test_use_apps import _step

pytestmark = pytest.mark.django_db


def _screen(*labels, role="button", **more):
    return {"package": "com.whatsapp", "elements": [{"n": i, "role": role, "label": label, **more} for i, label in enumerate(labels, 1)]}


@pytest.fixture
def tap(family_group, people, monkeypatch):  # noqa: F811
    ama = people["ama"]

    def go(screen, goal="Find the latest chapter", timed=False, **decision):
        pa, _ = _card(ama, family_group, "use_apps", app="whatsapp", goal=goal, steps=["Do it"])
        _confirm(ama, family_group, pa)
        monkeypatch.setattr(TestProvider, "data", [{"action": "tap", "n": 1, **decision}])
        return _step(ama, family_group, pa, screen=screen, many=True, timed=timed)

    return go


@pytest.mark.parametrize("label", ["Send", "Reply", "Donate", "Top up", "Log out", "Check-out", "Payer", "ENVOYER", "Répondre",
                                   "S\u2019abonner", "Enviar", "Cerrar sesión", "Löschen", "Bestätigen", "Condividi", "Tuma",
                                   "Lipa sasa", "Aika"])
def test_a_final_button_asks_in_any_of_the_languages(tap, label):
    assert tap(_screen(label))["do"] == "confirm"


@pytest.mark.parametrize("label", ["Search", "Next", "Sender", "Postcards", "Payton", "Rechercher", "Buscar", "Suivant", "7"])
def test_an_ordinary_button_doesnt(tap, label):
    assert tap(_screen(label))["do"] == "tap"


@pytest.mark.parametrize(("goal", "label", "role", "do"), [
    ("Send Esi a message", "", "button", "confirm"),
    ("Send Esi a message", "➤", "image button", "confirm"),  # nothing the AI could read
    ("Message Esi hi", "", "button", "confirm"),
    ("Envoyer un message à Esi", "", "button", "confirm"),
    ("Send Esi a message", "Attach", "button", "tap"),
    ("Send Esi a message", "=", "button", "tap"),  # a keypad's key
    ("Send Esi a message", "", "list", "tap"),
    ("Find highlife songs", "", "button", "tap"),
])
def test_a_button_without_a_name_asks_in_a_task_that_sends(tap, goal, label, role, do):
    out = tap(_screen(label, role=role), goal=goal)
    assert out["do"] == do
    if do == "confirm" and not label:
        assert out["question"] == "Tap a button without a name in WhatsApp?"


def test_an_empty_message_box_is_not_a_button(tap):
    assert tap(_screen("", role="text field", editable=True), goal="Send Esi a message")["do"] == "tap"


@pytest.mark.parametrize(("goal", "labels", "then"), [
    ("Send Esi a message", ("Attach", "Photos", "", "Done"), ["Photos"]),
    ("Find songs", ("Search", "Photos", "Payer"), ["Photos"]),
])
def test_several_taps_stop_before_a_final_one(tap, goal, labels, then):
    out = tap(_screen(*labels), goal=goal, then=list(range(2, len(labels) + 1)))
    assert [t["label"] for t in out["then"]] == then


@pytest.mark.parametrize(("label", "seconds"), [("Envoyer", 8), ("Tuma", 8), ("Envoyer et payer", None), ("Supprimer", None)])
def test_easy_mode_counts_down_for_a_send_button_in_any_of_them(tap, family_group, people, label, seconds):  # noqa: F811
    pending.set_easy_mode(account=people["ama"], family_group=family_group, enabled=True)
    out = tap(_screen(label), goal="Send Esi a message", timed=True, final=True, question="Send “hi” to Esi?")
    assert out["do"] == "confirm" and out.get("seconds") == seconds


def test_the_phone_has_the_same_words():
    """The phone checks each tap itself, so a word missing there is a gap there."""
    app = Path(__file__).resolve().parents[5] / "apps" / "familyai"
    if not app.exists():
        pytest.skip("only the backend is here")
    kotlin = "modules/phone-actions/android/src/main/java/expo/modules/phoneactions/FinalRules.kt"
    for name, start, end in (("lib/routes.ts", "const FINAL_WORDS = [", "];"), (kotlin, "FINAL_WORDS = listOf(", "\n  )")):
        text = (app / name).read_text(encoding="utf-8")
        listed = text.split(start, 1)[1].split(end, 1)[0]
        assert tuple(re.findall(r'"([^"]*)"', listed)) == use_apps.FINAL_WORDS, name
