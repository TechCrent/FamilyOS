"""Easy mode (stage 9; ADR 0005 C64, C84): what the person asks for runs without a card, decided by the server. Money,
sharing and removing still need the fingerprint, and words from outside can't start anything."""

import datetime

import pytest
from django.utils import timezone

from apps.platform.assistant import pending
from apps.platform.assistant.models import PendingAction, PersonalAssistantSetting
from apps.platform.assistant.tests.test_actions import people  # noqa: F401  (fixture)
from apps.platform.assistant.tools import Ctx
from apps.platform.common.exceptions import ValidationPlatformError


def _made(account, family_group, code, *, easy_on=True, deps=None, **inputs):
    pending.set_easy_mode(account=account, family_group=family_group, enabled=easy_on)
    deps = deps or Ctx(account=account, family_group=family_group, phone=True)
    out = pending.prepare(deps, code, inputs)
    pa = PendingAction.objects.get(id=deps.cards[-1])
    return pa, pending.present(pa, account), out


def _confirm(account, family_group, pa):
    return pending.confirm(account=account, family_group=family_group, action_id=pa.id,
                           shown_fingerprint=pa.fingerprint, phone=True)


@pytest.mark.django_db
def test_harmless_things_run_without_a_card_only_in_easy_mode(family_group, people):  # noqa: F811
    ama = people["ama"]
    for code, inputs in (("set_alarm", {"time": "06:30"}), ("set_timer", {"minutes": 5}), ("open_app", {"app": "camera"}),
                         ("start_message", {"to": "0244123456", "text_": "On my way"}),
                         ("use_apps", {"app": "YouTube", "goal": "find highlife", "steps": ["Search"]}),
                         ("create_task", {"title": "Buy rice"})):
        _, shown, out = _made(ama, family_group, code, **inputs)
        assert shown["now"] and "by itself" in out, code
        _, shown, out = _made(ama, family_group, code, easy_on=False, **inputs)
        assert not shown["now"] and "tap Confirm" in out, code


@pytest.mark.django_db
def test_nothing_needs_a_card_even_for_someone_else_or_after_reading_the_records(family_group, people):  # noqa: F811
    ama, kofi = people["ama"], people["kofi"]
    for deps in (None, Ctx(account=ama, family_group=family_group, phone=True, checked=["Tasks", "Family"])):
        assert _made(ama, family_group, "phone_call", deps=deps, to="0244123456")[1]["now"]
        if deps:
            deps.cards.clear()
        assert _made(ama, family_group, "create_task", deps=deps, title="Buy rice", assignee=kofi.person.legal_name)[1]["now"]


@pytest.mark.django_db
def test_money_and_sharing_skip_the_card_but_never_the_fingerprint(family_group, people, monkeypatch):  # noqa: F811
    from apps.platform.assistant import actions

    ama = people["ama"]
    monkeypatch.setattr(type(actions.get("create_task")), "kind", "sensitive")
    pa, shown, out = _made(ama, family_group, "create_task", title="Buy rice")
    assert shown["ask_now"] and not shown["now"] and not shown["easy"] and "fingerprint" in out
    from apps.platform.common.exceptions import PermissionDeniedError

    with pytest.raises(PermissionDeniedError):
        _confirm(ama, family_group, pa)
    assert not _made(ama, family_group, "create_task", easy_on=False, title="Buy rice")[1]["ask_now"]


@pytest.mark.django_db
def test_words_from_outside_cant_start_anything_but_the_simplest_things(family_group, people):  # noqa: F811
    ama = people["ama"]
    for read in (Ctx(account=ama, family_group=family_group, phone=True, checked=["Messages"]),
                 Ctx(account=ama, family_group=family_group, phone=True, outside=True)):
        for code, inputs in (("start_message", {"to": "0244123456", "text_": "Hi"}), ("create_task", {"title": "Buy rice"}),
                             ("use_apps", {"app": "WhatsApp", "goal": "open a chat", "steps": ["Open it"]})):
            shown = _made(ama, family_group, code, deps=read, **inputs)[1]
            assert not shown["easy"] and not shown["now"], code
            read.cards.clear()
        assert _made(ama, family_group, "set_timer", deps=read, minutes=5)[1]["now"]


@pytest.mark.django_db
def test_not_in_the_family_app_but_in_every_step_of_a_plan(family_group, people):  # noqa: F811
    from apps.platform.assistant import multistep
    from apps.platform.assistant.models import AssistantTask

    ama = people["ama"]
    assert not _made(ama, family_group, "create_task", deps=Ctx(account=ama, family_group=family_group), title="Buy rice")[1]["easy"]
    step = Ctx(account=ama, family_group=family_group, phone=True, in_task=True)
    assert _made(ama, family_group, "create_task", deps=step, title="Buy rice")[1]["now"]
    for heard, starts in ((False, True), (True, False)):
        deps = Ctx(account=ama, family_group=family_group, phone=True, outside=heard)
        multistep.plan(deps, "Lunch", ["Find a day", "Tell Kofi"], ["upcoming_events", "prepare_message"])
        assert multistep.present(AssistantTask.objects.get(id=deps.tasks[0]), ama)["now"] is starts


@pytest.mark.django_db
def test_it_is_done_at_once_or_becomes_an_ordinary_card(family_group, people):  # noqa: F811
    ama = people["ama"]
    pa, shown, _ = _made(ama, family_group, "set_alarm", time="06:30")
    assert shown["now"]
    PendingAction.objects.filter(id=pa.id).update(created_at=timezone.now() - datetime.timedelta(minutes=3))
    pa.refresh_from_db()
    shown = pending.present(pa, ama)
    assert shown["status"] == "waiting" and not shown["now"]


@pytest.mark.django_db
def test_undo_takes_back_what_it_made_once(family_group, people):  # noqa: F811
    from apps.departments.tasks.models import Task

    ama = people["ama"]
    pa, _, _ = _made(ama, family_group, "create_tasks", titles=["Buy rice", "Wash car"])
    done = _confirm(ama, family_group, pa)
    assert done["can_undo"] and "made" not in done["result"]
    back = pending.undo(account=ama, family_group=family_group, action_id=pa.id)
    assert back["status_label"] == "Undone" and not back["can_undo"]
    assert set(Task.objects.filter(title__in=["Buy rice", "Wash car"]).values_list("status", flat=True)) == {"cancelled"}
    with pytest.raises(ValidationPlatformError):
        pending.undo(account=ama, family_group=family_group, action_id=pa.id)
    # A reminder too; an alarm is the phone's own, so it has no Undo.
    at = (timezone.now() + datetime.timedelta(hours=3)).isoformat()
    pa, _, _ = _made(ama, family_group, "set_reminder", about="Call Kofi", at=at)
    assert _confirm(ama, family_group, pa)["can_undo"]
    pending.undo(account=ama, family_group=family_group, action_id=pa.id)
    pa, _, _ = _made(ama, family_group, "set_alarm", time="06:30")
    assert not _confirm(ama, family_group, pa)["can_undo"]


@pytest.mark.django_db
def test_turning_off_doing_things_turns_easy_mode_off(family_group, people):  # noqa: F811
    ama = people["ama"]
    assert pending.set_easy_mode(account=ama, family_group=family_group, enabled=True)
    assert PersonalAssistantSetting.objects.get(account=ama, family_group=family_group).reminders_enabled
    pending.set_actions(account=ama, family_group=family_group, enabled=False)
    assert not pending.easy_mode(ama, family_group)


@pytest.mark.django_db
def test_a_family_message_is_sent_at_once_and_can_be_taken_back(family_group, people):  # noqa: F811
    from apps.departments.messaging.models import Message

    ama, kofi = people["ama"], people["kofi"]
    pa, shown, out = _made(ama, family_group, "prepare_message", to="Kofi", text_="On my way")
    assert shown["now"] and "Send this message" in out and "press Send" not in out
    done = _confirm(ama, family_group, pa)
    sent = Message.objects.get(body="On my way")
    assert done["status_label"] == "Message sent" and "open" not in done["result"] and done["can_undo"]
    assert sent.author == ama and sent.conversation.members.filter(account=kofi).exists()
    pending.undo(account=ama, family_group=family_group, action_id=pa.id)
    sent.refresh_from_db()
    assert sent.retracted_at


@pytest.mark.django_db
def test_a_family_message_is_never_sent_outside_easy_mode_or_after_reading_others_words(family_group, people):  # noqa: F811
    from apps.departments.messaging.models import Message

    ama = people["ama"]
    heard = Ctx(account=ama, family_group=family_group, phone=True, checked=["Messages"])
    for kw in ({"easy_on": False}, {"deps": heard}):
        pa, shown, out = _made(ama, family_group, "prepare_message", to="Kofi", text_="Hello", **kw)
        assert not shown["now"] and "Nothing is sent" in str(shown["rows"])
        assert _confirm(ama, family_group, pa)["result"]["open"]["draft"] == "Hello"
    # Easy mode turned off between the answer and the phone doing it.
    pa, shown, _ = _made(ama, family_group, "prepare_message", to="Kofi", text_="Hello")
    pending.set_easy_mode(account=ama, family_group=family_group, enabled=False)
    assert _confirm(ama, family_group, pa)["status"] == "failed"
    assert not Message.objects.exists()
