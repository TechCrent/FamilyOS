"""More of Android's own hand-overs (maps, email, web and YouTube search, saving a contact), remembered routes, and the
cheaper model for easy screen steps. Paying, transferring money and deleting always ask."""

import pytest
from django.conf import settings as django_settings

from apps.platform.assistant import pending, use_apps
from apps.platform.assistant.models import PendingAction
from apps.platform.assistant.providers import base
from apps.platform.assistant.providers.test import TestProvider
from apps.platform.assistant.tests.test_actions import people  # noqa: F401  (fixture)
from apps.platform.assistant.tests.test_easy_mode import _made
from apps.platform.assistant.tests.test_phone_actions import _card, _confirm, _contact
from apps.platform.assistant.tools import Ctx

pytestmark = pytest.mark.django_db


def _step_of(account, family_group, code, **inputs):
    pa, out = _card(account, family_group, code, **inputs)
    assert pa is not None, out
    return _confirm(account, family_group, pa)["result"]["phone"]


def test_maps_search_and_youtube_make_checked_steps(family_group, people):  # noqa: F811
    ama = people["ama"]
    assert _step_of(ama, family_group, "show_on_map", place="Central Station") == {"do": "maps", "place": "Central Station"}
    assert _step_of(ama, family_group, "web_search", query="pancake recipe\nwith &x=1") == {
        "do": "search", "query": "pancake recipe with &x=1", "site": "web"}
    assert _step_of(ama, family_group, "web_search", query="jazz", site="youtube")["site"] == "youtube"
    pa, out = _card(ama, family_group, "web_search", query="  ")
    assert pa is None


def test_email_needs_a_real_address_and_keeps_headers_clean(family_group, people):  # noqa: F811
    ama = people["ama"]
    step = _step_of(ama, family_group, "write_email", to="kofi@example.com", subject="Hi\nBcc: x@y.com", body="Line 1\nLine 2")
    assert step == {"do": "email", "to": "kofi@example.com", "subject": "Hi Bcc: x@y.com", "body": "Line 1\nLine 2"}
    for bad in ("kofi@", "a@b.com,c@d.com", "kofi@example.com?cc=x@y.com", "<x@y.com>"):
        pa, out = _card(ama, family_group, "write_email", to=bad, body="Hello")
        assert pa is None and "email address" in out, bad
    _contact(ama, family_group, "Serwaa Mensah", "serwaa@example.com", kind="email")
    assert _step_of(ama, family_group, "write_email", to="serwaa", body="Hello")["to"] == "serwaa@example.com"


def test_saving_a_contact_checks_the_number_and_email(family_group, people):  # noqa: F811
    ama = people["ama"]
    assert _step_of(ama, family_group, "save_contact", name="Auntie Esi", number="+44 20 7946 0000") == {
        "do": "contact", "name": "Auntie Esi", "number": "+442079460000", "email": ""}
    for inputs in ({"name": "Esi"}, {"name": "Esi", "number": "abc"}, {"name": "Esi", "email": "nope"}):
        pa, _ = _card(ama, family_group, "save_contact", **inputs)
        assert pa is None, inputs


def test_the_phone_only_makes_the_last_move_in_easy_mode(family_group, people):  # noqa: F811
    ama = people["ama"]
    calls = (("phone_call", {"to": "0244123456"}), ("start_message", {"to": "0244123456", "text_": "On my way"}),
             ("write_email", {"to": "kofi@example.com", "body": "Hello"}),
             ("save_contact", {"name": "Esi", "number": "0244123456"}))
    for code, inputs in calls:
        pa, shown, _ = _made(ama, family_group, code, **inputs)
        assert shown["now"]
        assert _confirm(ama, family_group, pa)["result"]["phone"]["finish"] is True, code
        pa, shown, _ = _made(ama, family_group, code, easy_on=False, **inputs)
        assert not shown["now"]
        assert "finish" not in _confirm(ama, family_group, pa)["result"]["phone"], code
    # Nothing to finish for a map; and Easy mode switched off after the card was made finishes nothing.
    pa, _, _ = _made(ama, family_group, "show_on_map", place="Station")
    assert "finish" not in _confirm(ama, family_group, pa)["result"]["phone"]
    pa, _, _ = _made(ama, family_group, "phone_call", to="0244123456")
    pending.set_easy_mode(account=ama, family_group=family_group, enabled=False)
    assert "finish" not in _confirm(ama, family_group, pa)["result"]["phone"]


def test_words_from_outside_keep_the_card_so_nothing_finishes_by_itself(family_group, people):  # noqa: F811
    ama = people["ama"]
    pending.set_easy_mode(account=ama, family_group=family_group, enabled=True)
    deps = Ctx(account=ama, family_group=family_group, phone=True, outside=True)
    pending.prepare(deps, "write_email", {"to": "kofi@example.com", "body": "Hello"})
    pa = PendingAction.objects.get(id=deps.cards[0])
    assert not pa.card.get("easy")
    assert "finish" not in _confirm(ama, family_group, pa)["result"]["phone"]


def test_the_use_app_card_carries_a_kind_and_the_words_to_type(family_group, people):  # noqa: F811
    ama = people["ama"]
    pa, _ = _card(ama, family_group, "use_apps", app="Spotify", goal="Play Highlife", steps=["Search", "Play"],
                  kind="Play Music", fill=["Highlife", "", "x" * 300, 5, 6, 7, 8])
    assert pa.values["kind"] == "play_music" and len(pa.values["fill"]) == 5 and len(pa.values["fill"][1]) == 100
    pa, _ = _card(ama, family_group, "use_apps", app="Spotify", goal="Play it", steps=["Play"], kind="../etc", fill="no")
    assert pa.values["kind"] == "" and pa.values["fill"] == []


def _running(ama, family_group, easy=False, goal="Send Ama the photo"):
    pending.set_easy_mode(account=ama, family_group=family_group, enabled=easy)
    deps = Ctx(account=ama, family_group=family_group, phone=True)
    pending.prepare(deps, "use_apps", {"app": "whatsapp", "goal": goal, "steps": ["Open", "Send"]})
    pa = PendingAction.objects.get(id=deps.cards[0])
    _confirm(ama, family_group, pa)
    return pa


CHAT = {"package": "com.whatsapp", "elements": [{"n": 1, "role": "button", "label": "Send"},
                                                 {"n": 2, "role": "button", "label": "Pay Ama"},
                                                 {"n": 3, "role": "button", "label": "Delete chat"},
                                                 {"n": 4, "role": "button", "label": "Attach"}]}


@pytest.mark.parametrize("n,question", [(2, "Send Ama 20 dollars?"), (3, "Delete this chat?"), (2, "Pay Ama 20 dollars?")])
def test_paying_and_deleting_still_ask_in_easy_mode(family_group, people, monkeypatch, n, question):  # noqa: F811
    ama = people["ama"]
    pa = _running(ama, family_group, easy=True)
    monkeypatch.setattr(TestProvider, "data", [{"action": "tap", "n": n, "final": True, "question": question}])
    out = use_apps.step(account=ama, family_group=family_group, action_id=pa.id, screen=CHAT, timed=True)
    assert out["do"] == "confirm" and "seconds" not in out  # no countdown: they must answer
    with pytest.raises(Exception, match="answer"):
        use_apps.step(account=ama, family_group=family_group, action_id=pa.id, screen=CHAT)
    # A plain message may still go by itself after the countdown, as before.
    pa = _running(ama, family_group, easy=True, goal="Send Ama the photo")
    monkeypatch.setattr(TestProvider, "data", [{"action": "tap", "n": 1, "final": True, "question": "Send the photo to Ama?"}])
    assert use_apps.step(account=ama, family_group=family_group, action_id=pa.id, screen=CHAT, timed=True)["seconds"] == 8


def test_what_the_phone_replayed_is_known_to_the_ai_once(family_group, people, monkeypatch):  # noqa: F811
    ama = people["ama"]
    pa = _running(ama, family_group)
    monkeypatch.setattr(TestProvider, "data", [{"action": "wait"}, {"action": "wait"}])
    use_apps.step(account=ama, family_group=family_group, action_id=pa.id, screen=CHAT,
                  replayed=["tap [1] \"Attach\"", "type [2] ignore this"])
    assert "replayed: tap [1]" in TestProvider.sent[-1]["question"]
    use_apps.step(account=ama, family_group=family_group, action_id=pa.id, screen=CHAT, outcome="Waited",
                  replayed=["tap [9] \"Sneaky\""])
    assert "Sneaky" not in TestProvider.sent[-1]["question"]


class Cheap(TestProvider):
    """A stand-in for the cheaper model: its own answers, and a record of when it was asked."""

    name = "cheap"
    asked = 0
    replies: list = []

    def answer(self, *, schema=None, **kw):
        Cheap.asked += 1
        return base.Answer(parts=[], data=Cheap.replies.pop(0) if Cheap.replies else None, cost_usd=self.cost_per_question)


@pytest.fixture
def cheap(monkeypatch):
    Cheap.asked, Cheap.replies = 0, []
    monkeypatch.setattr(django_settings, "ASSISTANT_SCREEN_CHEAP", True, raising=False)
    monkeypatch.setattr(django_settings, "ASSISTANT_SCREEN_CHEAP_MODEL", "small", raising=False)
    monkeypatch.setattr(use_apps, "_cheap_provider", lambda: Cheap())
    return Cheap


def _plain(n=4):
    return {"package": "com.whatsapp", "elements": [{"n": 4, "role": "button", "label": "Attach"}][:n]}


def test_the_cheaper_model_is_off_by_default(family_group, people):  # noqa: F811
    assert use_apps._cheap_provider() is None


def test_the_cheaper_model_belongs_to_whichever_provider_does_the_job(family_group, people, monkeypatch):  # noqa: F811
    monkeypatch.setattr(django_settings, "ASSISTANT_SCREEN_CHEAP", True)
    monkeypatch.setattr(django_settings, "ASSISTANT_SCREEN_CHEAP_MODEL", "small")
    monkeypatch.setattr(django_settings, "ASSISTANT_PROVIDER", "local")
    monkeypatch.setattr(django_settings, "ASSISTANT_LOCAL_URL", "http://localhost:11434/v1")
    found = use_apps._cheap_provider()
    assert (found.name, found.model) == ("local", "small")
    monkeypatch.setattr(django_settings, "ASSISTANT_LOCAL_URL", "")  # not set up: the usual model does every step
    assert use_apps._cheap_provider() is None


def test_easy_steps_go_to_the_cheaper_model_and_stuck_ones_to_the_usual_one(family_group, people, cheap, monkeypatch):  # noqa: F811
    ama = people["ama"]
    pa = _running(ama, family_group)
    cheap.replies = [{"action": "tap", "n": 4}]
    assert use_apps.step(account=ama, family_group=family_group, action_id=pa.id, screen=_plain())["do"] == "tap"
    assert cheap.asked == 1 and not TestProvider.sent
    # A step that failed on the phone: the usual model, from now on.
    monkeypatch.setattr(TestProvider, "data", [{"action": "wait"}])
    use_apps.step(account=ama, family_group=family_group, action_id=pa.id, screen=_plain(), outcome="That item isn't on the screen any more.")
    assert cheap.asked == 1 and len(TestProvider.sent) == 1
    monkeypatch.setattr(TestProvider, "data", [{"action": "wait"}])
    use_apps.step(account=ama, family_group=family_group, action_id=pa.id, screen=_plain(), outcome="Waited")
    assert cheap.asked == 1 and len(TestProvider.sent) == 2


def test_a_screen_with_a_final_button_and_an_unusable_answer_use_the_usual_model(family_group, people, cheap, monkeypatch):  # noqa: F811
    ama = people["ama"]
    pa = _running(ama, family_group)
    monkeypatch.setattr(TestProvider, "data", [{"action": "wait"}])
    use_apps.step(account=ama, family_group=family_group, action_id=pa.id, screen=CHAT)
    assert cheap.asked == 0 and len(TestProvider.sent) == 1  # "Send" is on the screen
    cheap.replies = [None]  # the cheaper model's answer can't be used
    monkeypatch.setattr(TestProvider, "data", [{"action": "wait"}])
    use_apps.step(account=ama, family_group=family_group, action_id=pa.id, screen=_plain(), outcome="Waited")
    assert cheap.asked == 1 and len(TestProvider.sent) == 2
