"""Work inside another app (ADR 0005 C74, C75): a screen that moves during the last question, a message that goes by
itself in Easy mode, and how it went as an answer in the chat."""

import pytest

from apps.platform.assistant import pending
from apps.platform.assistant import services as ai
from apps.platform.assistant.models import PendingAction
from apps.platform.assistant.providers.test import TestProvider
from apps.platform.assistant.tests.test_actions import people  # noqa: F401  (fixture)
from apps.platform.assistant.tests.test_phone_actions import _card, _confirm
from apps.platform.assistant.tests.test_use_apps import _running, _step
from apps.platform.common.exceptions import ValidationPlatformError

pytestmark = pytest.mark.django_db

SEND = {"action": "tap", "n": 2, "final": True, "question": "Send “hi” to Esi?"}
ASKED = {"package": "com.whatsapp", "elements": [{"n": 1, "role": "text", "label": "Esi"},
                                                 {"n": 2, "role": "button", "label": "Send"}]}
MOVED = {"package": "com.whatsapp", "elements": [{"n": 1, "role": "text", "label": "Esi"},
                                                 {"n": 7, "role": "button", "label": "Send"},
                                                 {"n": 8, "role": "button", "label": "Delete for everyone"}]}


def test_a_screen_that_moved_is_looked_at_again_and_not_asked_twice(family_group, people, monkeypatch):  # noqa: F811
    ama = people["ama"]
    pa = _running(ama, family_group)
    monkeypatch.setattr(TestProvider, "data", [SEND, {**SEND, "n": 7}])
    _step(ama, family_group, pa, screen=ASKED)
    assert _step(ama, family_group, pa, screen=MOVED, answer="yes") == {"do": "tap", "n": 7, "label": "Send", "final": True}
    assert "already agreed" in TestProvider.sent[-1]["question"] and "to Esi?" in TestProvider.sent[-1]["question"]
    # That yes is used up: the next final step asks again.
    monkeypatch.setattr(TestProvider, "data", [{"action": "tap", "n": 7, "final": True}])
    assert _step(ama, family_group, pa, screen=MOVED)["do"] == "confirm"


def test_a_yes_for_one_button_is_never_used_for_another(family_group, people, monkeypatch):  # noqa: F811
    ama = people["ama"]
    pa = _running(ama, family_group)
    monkeypatch.setattr(TestProvider, "data", [SEND, {"action": "tap", "n": 8, "final": True}])
    _step(ama, family_group, pa, screen=ASKED)
    assert _step(ama, family_group, pa, screen=MOVED, answer="yes")["do"] == "confirm"


OTHER_CHAT = {"package": "com.whatsapp", "elements": [{"n": 1, "role": "text", "label": "Work Group"},
                                                      {"n": 4, "role": "text", "label": "Esi: see you there"},
                                                      {"n": 7, "role": "button", "label": "Send"}]}


@pytest.mark.parametrize(("screen", "tap"), [
    (OTHER_CHAT, {"question": "Send “hi” to Work Group?"}),
    (OTHER_CHAT, {"question": SEND["question"]}),  # the AI repeats the old question in another chat
    (OTHER_CHAT, {}),  # or says nothing about it
    (MOVED, {"question": "Send “bye” to Esi?"}),
    (MOVED, {}),
])
def test_a_yes_for_one_chat_is_never_used_for_another(family_group, people, monkeypatch, screen, tap):  # noqa: F811
    ama = people["ama"]
    pa = _running(ama, family_group)
    monkeypatch.setattr(TestProvider, "data", [SEND, {"action": "tap", "n": 7, "final": True, **tap}])
    _step(ama, family_group, pa, screen=ASKED)
    assert _step(ama, family_group, pa, screen=screen, answer="yes")["do"] == "confirm"


@pytest.mark.parametrize(("between", "do"), [
    ([{"action": "wait"}], "tap"),
    ([{"action": "back"}, {"action": "scroll", "n": 1}], "tap"),
    ([{"action": "wait"}] * 3, "confirm"),  # too long ago
    ([{"action": "type", "n": 3, "text": "bye"}], "confirm"),  # something else would be sent
])
def test_a_yes_lasts_a_step_or_two_and_not_past_typing(family_group, people, monkeypatch, between, do):  # noqa: F811
    ama = people["ama"]
    pa = _running(ama, family_group)
    screen = {**MOVED, "elements": [*MOVED["elements"], {"n": 3, "role": "field", "label": "Message", "editable": True}]}
    monkeypatch.setattr(TestProvider, "data", [SEND, *between, {**SEND, "n": 7}])
    _step(ama, family_group, pa, screen=ASKED)
    _step(ama, family_group, pa, screen=screen, answer="yes")
    for _ in between[1:]:
        _step(ama, family_group, pa, screen=screen)
    assert _step(ama, family_group, pa, screen=screen)["do"] == do


@pytest.mark.parametrize(("first", "then"), [
    ("Send it now?", "Send it now?"),  # names nothing on the screen
    ("Send it on WhatsApp?", "Send it on WhatsApp?"),  # only the app, which is in every chat
    ("Send “👍” to Esi?", "Send “👎” to Esi?"),
    (f"Send “{'hi ' * 80}” to Esi?", f"Send “{'hi ' * 80}” to Kofi?"),  # cut before the name
])
def test_a_question_that_cant_show_it_is_the_same_is_asked_again(family_group, people, monkeypatch, first, then):  # noqa: F811
    ama = people["ama"]
    pa = _running(ama, family_group)
    monkeypatch.setattr(TestProvider, "data", [{**SEND, "question": first}, {**SEND, "n": 7, "question": then}])
    more = [{"n": 20, "role": "text", "label": "WhatsApp"}, {"n": 21, "role": "text", "label": "hi"}]
    _step(ama, family_group, pa, screen={**ASKED, "elements": [*ASKED["elements"], *more]})
    assert _step(ama, family_group, pa, screen={**MOVED, "elements": [*MOVED["elements"], *more]}, answer="yes")["do"] == "confirm"


@pytest.mark.parametrize(("goal", "n", "question", "easy", "timed", "seconds"), [
    ("Send Esi a message saying hi", 2, "Send “hi” to Esi?", True, True, 8),
    ("Send Esi a message saying hi", 1, "Send “hi” to Esi?", True, True, 8),  # a send arrow without a name
    ("Send Esi a message saying hi", 2, "Send “hi” to Esi?", False, True, None),  # not in Easy mode
    ("Send Esi a message saying hi", 2, "Send “hi” to Esi?", True, False, None),  # an older app can't count
    ("Find highlife songs", 2, "Send “hi” to Esi?", True, True, None),  # the task wasn't about sending
    ("Send Esi a message saying hi", 2, "Send GHS 50 to Esi?", True, True, None),
    ("Send Esi a message saying hi", 3, "Delete the chat with Esi?", True, True, None),
    ("Send Esi a message saying hi", 4, "Send it to Esi?", True, True, None),  # the button also pays
])
def test_easy_mode_counts_down_only_for_a_message(family_group, people, monkeypatch, goal, n, question, easy, timed, seconds):  # noqa: F811
    ama = people["ama"]
    pending.set_easy_mode(account=ama, family_group=family_group, enabled=easy)
    screen = {"package": "com.whatsapp", "elements": [
        {"n": i, "role": "button", "label": label}
        for i, label in ((1, ""), (2, "Send"), (3, "Delete"), (4, "Send and pay"))]}
    monkeypatch.setattr(TestProvider, "data", [{"action": "tap", "n": n, "final": True, "question": question}])
    pa, _ = _card(ama, family_group, "use_apps", app="whatsapp", goal=goal, steps=["Open Esi's chat", "Do it"])
    _confirm(ama, family_group, pa)
    out = _step(ama, family_group, pa, screen=screen, timed=timed)
    assert out["do"] == "confirm" and out.get("seconds") == seconds
    # "waited" counts only where a countdown was shown.
    after = _step(ama, family_group, pa, screen=screen, answer="waited", timed=timed)
    assert after["do"] == ("tap" if seconds else "end")


def test_how_it_went_is_an_answer_in_the_chat_unless_they_stopped_it(family_group, people):  # noqa: F811
    ama = people["ama"]
    for by_person in (False, True):
        c = ai.ask(account=ama, family_group=family_group, question="Is there a new chapter?", phone=True)
        pa = _running(ama, family_group)
        PendingAction.objects.filter(id=pa.id).update(conversation=c["id"])
        done = pending.phone_result(account=ama, family_group=family_group, action_id=pa.id, ok=not by_person,
                                    note="Chapter 2,486 came out today.", by_person=by_person)
        assert done["conversation"] == c["id"]
        after = ai.get_conversation(account=ama, family_group=family_group, conversation_id=c["id"])["messages"]
        assert len(after) == (2 if by_person else 3)
        assert (after[-1]["text"] == "Chapter 2,486 came out today.") is not by_person
    with pytest.raises(ValidationPlatformError):  # reported once
        pending.phone_result(account=ama, family_group=family_group, action_id=pa.id, ok=True, note="Again")


def test_an_ad_that_opens_the_play_store_is_explained(family_group, people, monkeypatch):  # noqa: F811
    ama = people["ama"]
    pa = _running(ama, family_group)
    monkeypatch.setattr(TestProvider, "data", [{"action": "wait"}])
    _step(ama, family_group, pa)
    said = _step(ama, family_group, pa, screen={"package": "com.android.vending", "elements": []})["say"]
    assert "Play Store" in said and "try again" in said
