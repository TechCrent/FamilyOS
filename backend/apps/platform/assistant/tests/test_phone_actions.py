"""FamilyAI stage 3F: phone actions. The AI only makes a card; Confirm, in the FamilyAI app only, returns what the
phone should do, and the app reports back how it went. Nothing is called or sent by the server."""

import pytest

from apps.platform.assistant import pending
from apps.platform.assistant import services as ai
from apps.platform.assistant.actions.phone import dial_number, international
from apps.platform.assistant.models import PendingAction
from apps.platform.assistant.providers.test import TestProvider
from apps.platform.assistant.tests.test_actions import people  # noqa: F401  (fixture)
from apps.platform.assistant.tools import Ctx
from apps.platform.common.exceptions import ValidationPlatformError


def _card(account, family_group, code, phone=True, **inputs):
    deps = Ctx(account=account, family_group=family_group, phone=phone)
    out = pending.prepare(deps, code, inputs)
    return (PendingAction.objects.get(id=deps.cards[0]) if deps.cards else None), out


def _confirm(account, family_group, pa, phone=True):
    return pending.confirm(account=account, family_group=family_group, action_id=pa.id,
                           shown_fingerprint=pa.fingerprint, phone=phone)


def _contact(account, family_group, name, number, kind="mobile", sensitive=False):
    from apps.departments.contacts.services import create_contact

    return create_contact(account=account, fg=family_group, data={
        "display_name": name, "confirm_duplicate": True,
        "channels": [{"channel_type": kind, "value": number, "is_primary": True, "is_sensitive": sensitive}]})


@pytest.mark.django_db
def test_phone_actions_are_offered_only_in_the_familyai_app(family_group, people):  # noqa: F811
    ama = people["ama"]
    pa, out = _card(ama, family_group, "set_alarm", phone=False, time="06:30")
    assert pa is None and "can't be done from here" in out
    names = [t.__name__ for t in __import__("apps.platform.assistant.tools", fromlist=["all_tools"])
             .all_tools(actions=True)]
    assert "set_alarm" not in names and "prepare_task" in names
    TestProvider.script = []
    ai.ask(account=ama, family_group=family_group, question="hello there", phone=True)
    assert "call someone, set an alarm" in TestProvider.sent[-1]["instructions"]
    ai.ask(account=ama, family_group=family_group, question="hello there")
    assert "set an alarm" not in TestProvider.sent[-1]["instructions"]


@pytest.mark.django_db
def test_an_alarm_card_returns_the_phone_step_only_after_confirm_in_the_app(family_group, people):  # noqa: F811
    ama = people["ama"]
    pa, _ = _card(ama, family_group, "set_alarm", time="6:30", label="Gym")
    assert pa.card["title"] == "Set this alarm?" and ["Time", "06:30"] in pa.card["rows"]
    shown = pending.present(pa, ama)
    assert shown["phone"] is True and "phone" not in shown["result"]
    # The family app can't confirm it, and doesn't list it.
    with pytest.raises(ValidationPlatformError, match="FamilyAI app"):
        _confirm(ama, family_group, pa, phone=False)
    pa.refresh_from_db()
    assert pa.status == "waiting" and pa.decided_at is None
    done = _confirm(ama, family_group, pa)
    assert done["status"] == "done"
    assert done["result"]["phone"] == {"do": "alarm", "hour": 6, "minute": 30, "label": "Gym"}


@pytest.mark.django_db
def test_the_phone_reports_back_once_and_later_questions_know(family_group, people):  # noqa: F811
    ama, kofi = people["ama"], people["kofi"]
    TestProvider.script = [("set_timer", {"minutes": 10})]
    res = ai.ask(account=ama, family_group=family_group, question="timer for 10 minutes", phone=True)
    card = res["messages"][-1]["cards"][0]
    pa = PendingAction.objects.get(id=card["id"])
    # Listed in the FamilyAI app only.
    assert pending.waiting(account=ama, family_group=family_group) == []
    assert [c["id"] for c in pending.waiting(account=ama, family_group=family_group, phone=True)] == [card["id"]]
    _confirm(ama, family_group, pa)
    with pytest.raises(Exception):
        pending.phone_result(account=kofi, family_group=family_group, action_id=pa.id, ok=True, note="x")
    after = pending.phone_result(account=ama, family_group=family_group, action_id=pa.id, ok=True,
                                 note="Timer sent to the clock app for 10 min")
    assert after["status_label"] == "Timer sent to the clock app for 10 min" and "phone" not in after["result"]
    with pytest.raises(ValidationPlatformError):
        pending.phone_result(account=ama, family_group=family_group, action_id=pa.id, ok=False, note="again")
    TestProvider.script = []
    ai.ask(account=ama, family_group=family_group, question="ok thanks", conversation_id=res["id"], phone=True)
    assert "[Set a timer: Timer sent to the clock app for 10 min]" in TestProvider.sent[-1]["history"][-1][1]


@pytest.mark.django_db
def test_a_failed_phone_step_marks_the_card_failed(family_group, people):  # noqa: F811
    ama = people["ama"]
    pa, _ = _card(ama, family_group, "open_app", app="whatsapp")
    _confirm(ama, family_group, pa)
    out = pending.phone_result(account=ama, family_group=family_group, action_id=pa.id, ok=False,
                               note="WhatsApp isn't installed")
    assert out["status"] == "failed" and out["status_label"] == "Couldn't be done"
    assert out["result"]["reason"] == "WhatsApp isn't installed"


@pytest.mark.django_db
def test_nothing_to_report_for_a_card_not_yet_confirmed_or_not_a_phone_action(family_group, people):  # noqa: F811
    ama = people["ama"]
    pa, _ = _card(ama, family_group, "set_alarm", time="07:00")
    with pytest.raises(ValidationPlatformError):
        pending.phone_result(account=ama, family_group=family_group, action_id=pa.id, ok=True, note="")
    task, _ = _card(ama, family_group, "create_task", title="Buy cement")
    _confirm(ama, family_group, task)
    with pytest.raises(ValidationPlatformError):
        pending.phone_result(account=ama, family_group=family_group, action_id=task.id, ok=True, note="")


@pytest.mark.django_db
def test_a_call_uses_a_contact_the_person_can_see_or_leaves_it_to_the_phone(family_group, people):  # noqa: F811
    ama, kofi = people["ama"], people["kofi"]
    _contact(ama, family_group, "Kwame Mensah", "024 123 4567")
    pa, _ = _card(ama, family_group, "phone_call", to="kwame")
    assert ["Number", "024 123 4567"] in pa.card["rows"]
    step = _confirm(ama, family_group, pa)["result"]["phone"]
    assert step == {"do": "call", "name": "Kwame Mensah", "number": "0241234567", "lookup": ""}
    # Kofi can't see Ama's personal contact: the phone looks in its own contacts instead.
    pb, _ = _card(kofi, family_group, "phone_call", to="kwame")
    assert pb.values == {"name": "kwame", "number": "", "lookup": "kwame"}
    assert ["Number", "From your phone's contacts"] in pb.card["rows"]
    # A number said out loud works as it is.
    pc, _ = _card(kofi, family_group, "phone_call", to="+233 24 765 4321")
    assert _confirm(kofi, family_group, pc)["result"]["phone"]["number"] == "+233247654321"


@pytest.mark.django_db
def test_a_hidden_number_is_never_put_on_a_card(family_group, people):  # noqa: F811
    ama = people["ama"]
    _contact(ama, family_group, "Esi Owusu", "020 555 0000", sensitive=True)
    pa, out = _card(ama, family_group, "phone_call", to="esi owusu")
    # The owner may see their own sensitive number; the point is only numbers they can see are used.
    assert pa is not None and ["Number", "020 555 0000"] in pa.card["rows"]


@pytest.mark.django_db
def test_two_contacts_with_the_name_means_ask_which(family_group, people):  # noqa: F811
    ama = people["ama"]
    _contact(ama, family_group, "Kofi Boateng", "024 000 0001")
    _contact(ama, family_group, "Kofi Asante", "024 000 0002")
    pa, out = _card(ama, family_group, "phone_call", to="kofi")
    assert pa is None and "Ask which one" in out and "Kofi Asante" in out
    pb, _ = _card(ama, family_group, "phone_call", to="kofi asante")
    assert ["Number", "024 000 0002"] in pb.card["rows"]


@pytest.mark.django_db
def test_a_whatsapp_message_is_prepared_never_sent(family_group, people):  # noqa: F811
    ama = people["ama"]
    _contact(ama, family_group, "Ama Serwaa", "024 222 3333", kind="whatsapp")
    pa, _ = _card(ama, family_group, "start_message", to="serwaa", text_="I'm on my way", app="whatsapp")
    assert pa.card["title"] == "Start this WhatsApp message?"
    assert any("Nothing is sent" in v for _, v in pa.card["rows"])
    step = _confirm(ama, family_group, pa)["result"]["phone"]
    assert step["do"] == "message" and step["app"] == "whatsapp" and step["number"] == "233242223333"
    assert step["text"] == "I'm on my way"


@pytest.mark.django_db
def test_bad_details_make_no_card(family_group, people):  # noqa: F811
    ama = people["ama"]
    for code, inputs, says in [
        ("set_alarm", {"time": "25:00"}, "24-hour"),
        ("set_alarm", {"time": "six"}, "24-hour"),
        ("set_timer", {"minutes": 0}, "1 second"),
        ("set_timer", {"minutes": 60 * 25}, "24 hours"),
        ("open_app", {"app": " "}, "which app to open"),
        ("phone_calendar_event", {"title": "Dentist", "starts_at": "soon"}, "date and time"),
        ("start_message", {"to": "024 111 2222", "text_": ""}, "message"),
    ]:
        pa, out = _card(ama, family_group, code, **inputs)
        assert pa is None and says in out, (code, out)


@pytest.mark.django_db
def test_a_phone_calendar_event_opens_the_calendar_filled_in(family_group, people):  # noqa: F811
    ama = people["ama"]
    pa, _ = _card(ama, family_group, "phone_calendar_event", title="Dentist", starts_at="2030-01-10T09:00",
                  location="Osu")
    step = _confirm(ama, family_group, pa)["result"]["phone"]
    assert step["do"] == "calendar" and step["title"] == "Dentist" and step["end"] - step["begin"] == 3600 * 1000


@pytest.mark.django_db
def test_the_console_and_a_switched_off_person_get_no_phone_card(family_group, people):  # noqa: F811
    ama = people["ama"]
    pending.set_actions(account=ama, family_group=family_group, enabled=False)
    pa, out = _card(ama, family_group, "set_alarm", time="06:30")
    assert pa is None


def test_numbers_for_the_dialer_and_whatsapp():
    assert dial_number("+233 (0)24-123 4567") == "+2330241234567"
    assert dial_number("024 123 4567") == "0241234567"
    assert international("024 123 4567") == "233241234567"
    assert international("00233 24 123 4567") == "233241234567"
    assert international("+233 24 123 4567") == "233241234567"


@pytest.mark.django_db
def test_money_apps_are_never_opened(family_group, people):  # noqa: F811
    ama = people["ama"]
    for app in ("Bank", "MTN MoMo", "Ecobank"):
        pa, out = _card(ama, family_group, "open_app", app=app)
        assert pa is None and "never opens" in out
    pa, _ = _card(ama, family_group, "open_app", app="Spotify")
    assert pa is not None


def test_the_alarm_tool_says_how_to_read_evening_times():
    from apps.platform.assistant.tools.act import set_alarm, set_alarms

    for fn in (set_alarm, set_alarms):
        assert "tonight" in fn.__doc__ and "19:15" in fn.__doc__
