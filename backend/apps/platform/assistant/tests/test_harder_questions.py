"""What the harder real questions of 26 Dec 2026 got wrong: birthdays, moved events, corrected cards, and money a person
can't look into."""

import datetime
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.platform.assistant import pending
from apps.platform.assistant import services as ai
from apps.platform.assistant.models import PendingAction
from apps.platform.assistant.providers.test import TestProvider
from apps.platform.assistant.tests.test_actions import people  # noqa: F401
from apps.platform.assistant.tests.test_pages import _session
from apps.platform.assistant.tools import Ctx, act, calendar, counts

pytestmark = pytest.mark.django_db


def _ctx(account, family_group, **kw):
    return SimpleNamespace(deps=Ctx(account=account, family_group=family_group,
                                    session=_session(account, family_group, "family"), **kw))


def _born(account, days_ahead):
    day = timezone.localdate() + datetime.timedelta(days=days_ahead)
    account.person.date_of_birth = day.replace(year=1984)
    account.person.save()
    return day


def test_birthdays_come_soonest_first_without_a_year_or_an_age(family_group, people):  # noqa: F811
    _born(people["ama"], 20)
    day = _born(people["kofi"], 1)
    said = calendar.birthdays(_ctx(people["ama"], family_group))
    assert said.index("Kofi") < said.index("Ama") and f"{day:%d %b} (tomorrow)" in said and "1984" not in said
    only = calendar.birthdays(_ctx(people["ama"], family_group), name="Coffee")
    assert "Kofi" in only and "Ama" not in only.replace("AMA", "")


def test_a_birthday_someone_keeps_off_the_calendar_is_not_told(family_group, people):  # noqa: F811
    _born(people["kofi"], 1)
    people["kofi"].person.profile_privacy = {"birthday_calendar": "off"}
    people["kofi"].person.save()
    assert "Kofi" not in calendar.birthdays(_ctx(people["ama"], family_group))


@pytest.mark.parametrize("script", [("open_page", {"page": "calendars"}), ("birthdays", {})])
def test_an_answer_about_birthdays_is_not_hidden_from_the_person_who_asked(family_group, people, script):  # noqa: F811
    _born(people["kofi"], 1)
    TestProvider.script = [script]
    res = ai.ask(account=people["ama"], family_group=family_group, question="whose birthday is next?",
                 session=_session(people["ama"], family_group, "family"))
    assert "Hidden" not in res["messages"][-1]["text"]


def _event(account, family_group):
    from apps.departments.calendars import services as cal

    c = cal.create_calendar(account=account, family_group=family_group, name="Ama", category="personal")
    start = (timezone.now() + datetime.timedelta(days=3)).replace(hour=10, minute=0, second=0, microsecond=0)
    return cal.create_event(account=account, calendar=c, title="Family call", starts_at=start,
                            ends_at=start + datetime.timedelta(minutes=90))


def test_moving_an_event_keeps_how_long_it_lasts(family_group, people):  # noqa: F811
    ama = people["ama"]
    e = _event(ama, family_group)
    ctx = _ctx(ama, family_group)
    act.prepare_change(ctx, "change_event", [f"starts_at={e.starts_at:%Y-%m-%d}T20:00"], "Family call")
    pa = PendingAction.objects.get(id=ctx.deps.cards[0])
    sent = pa.values["sent"]
    assert datetime.datetime.fromisoformat(sent["ends_at"]) - datetime.datetime.fromisoformat(
        sent["starts_at"]) == datetime.timedelta(minutes=90)
    assert "Ends" in dict(pa.card["rows"])
    ctx = _ctx(ama, family_group)
    act.prepare_change(ctx, "change_event", ["location=Tema"], "Family call")
    assert "ends_at" not in PendingAction.objects.get(id=ctx.deps.cards[0]).values["sent"]


def _ask(account, family_group, question, script, conversation=None):
    TestProvider.script = script
    return ai.ask(account=account, family_group=family_group, question=question, conversation_id=conversation)


def _cards(res):
    return [c for m in res["messages"] for c in m.get("cards") or []]


def test_a_corrected_card_takes_the_earlier_ones_place(family_group, people):  # noqa: F811
    ama = people["ama"]
    res = _ask(ama, family_group, "task for Kofi to buy cement and one to fix the gate", [
        ("prepare_task", {"title": "Buy cement", "assignee": "Kofi"}), ("prepare_task", {"title": "Fix the gate"})])
    res = _ask(ama, family_group, "give the cement one to me", [
        ("replace_earlier_card", {"words": "Buy cement Kofi"}), ("prepare_task", {"title": "Buy cement"})], res["id"])
    cement, gate, new = _cards(res)
    assert (cement["status"], cement["status_label"]) == ("cancelled", "Replaced")
    assert gate["status"] == new["status"] == "waiting"
    with pytest.raises(Exception):
        pending.confirm(account=ama, family_group=family_group, action_id=cement["id"], shown_fingerprint=cement["fingerprint"])


def test_the_earlier_card_stays_when_no_new_one_could_be_made(family_group, people):  # noqa: F811
    ama = people["ama"]
    res = _ask(ama, family_group, "task to buy cement", [("prepare_task", {"title": "Buy cement"})])
    res = _ask(ama, family_group, "give it to Zebedee", [
        ("replace_earlier_card", {"words": "Buy cement"}), ("prepare_task", {"title": "Buy cement", "assignee": "Zebedee"})], res["id"])
    assert [c["status"] for c in _cards(res)] == ["waiting"]


def test_which_earlier_card_must_be_clear_and_it_must_be_in_this_chat(family_group, people):  # noqa: F811
    ama, kofi = people["ama"], people["kofi"]
    res = _ask(ama, family_group, "two tasks", [("prepare_task", {"title": "Buy cement"}), ("prepare_task", {"title": "Buy sand"})])
    ctx = _ctx(ama, family_group, conversation=res["id"])
    assert "isn't clear which" in act.replace_earlier_card(ctx, "buy") and not ctx.deps.replaced
    for other in (_ctx(ama, family_group), _ctx(kofi, family_group, conversation=res["id"])):
        assert "nothing to take back" in act.replace_earlier_card(other, "Buy cement")


def test_someone_who_cannot_see_a_fund_is_not_told_nobody_is_behind(family_group, people):  # noqa: F811
    said = counts.count_records(_ctx(people["kofi"], family_group), "contributions_behind")
    assert "can't look into any fund" in said and "Nobody is behind" not in said


@pytest.mark.parametrize("titles", [["Choir"], ["Choir", "Youth meeting"]])
def test_events_added_in_easy_mode_can_be_undone(family_group, people, titles):  # noqa: F811
    from apps.departments.calendars import services as cal
    from apps.departments.calendars.models import Event

    ama = people["ama"]
    pending.set_easy_mode(account=ama, family_group=family_group, enabled=True)
    cal.create_calendar(account=ama, family_group=family_group, name="Ama", category="personal")
    day = timezone.localdate() + datetime.timedelta(days=3)
    ctx = _ctx(ama, family_group, phone=True)
    if len(titles) == 1:
        act.prepare_event(ctx, titles[0], f"{day}T18:00")
    else:
        act.prepare_events(ctx, [f"title={t} | starts_at={day}T18:00" for t in titles])
    pa = PendingAction.objects.get(id=ctx.deps.cards[0])
    pending.confirm(account=ama, family_group=family_group, action_id=pa.id, shown_fingerprint=pa.fingerprint)
    pending.undo(account=ama, family_group=family_group, action_id=pa.id)
    assert [Event.objects.get(title=t).status for t in titles] == ["cancelled"] * len(titles)
