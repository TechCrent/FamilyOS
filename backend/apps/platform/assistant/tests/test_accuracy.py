"""Batch 6a: a more accurate assistant: names as people say them, totals and cuts, counts that leak nothing, and the
asking person's own time zone."""

import datetime
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.platform.assistant import actions, matching, zone
from apps.platform.assistant import services as ai
from apps.platform.assistant.providers.test import TestProvider
from apps.platform.assistant.tools import Ctx, by_name

from .test_tools import on, people  # noqa: F401  (fixtures)


def _ctx(account, family_group):
    return SimpleNamespace(deps=Ctx(account=account, family_group=family_group))


def _zone(account, name):
    from apps.platform.notifications.services import get_or_create_preferences

    prefs = get_or_create_preferences(account=account)
    prefs.timezone = name
    prefs.save(update_fields=["timezone"])


# --- names -------------------------------------------------------------------------------------------------------

def test_spellings_from_voice_and_nicknames_sound_the_same():
    assert matching.fold("Coffee") == matching.fold("Kofi")
    assert matching.fold("Amma") == matching.fold("Ama") == "ama"
    assert matching.fit("Coffee", ["Kofi Boateng"]) >= 2
    assert matching.fit("Boateng Kofi", ["Kofi Boateng"]) == 3  # either word order
    assert matching.fit("Owus", ["Amma Owusu"]) == 1  # the start of a name
    assert matching.fit("Am", ["Amanda Smith"]) == 0 and matching.fit("Ama", ["Amanda Smith"]) == 0
    assert matching.fit("Bill", ["William Asare"]) >= 2


def test_two_that_fit_equally_are_both_returned_and_a_better_fit_wins():
    chosen, close = matching.best("Kofi", [("a", ["Kofi Boateng"]), ("b", ["Kofi Darko"]), ("c", ["Yaw Asante"])])
    assert sorted(chosen) == ["a", "b"] and close == []
    chosen, close = matching.best("Ama", [("ama", ["Ama Mensah"]), ("amma", ["Amma Owusu"])])
    assert chosen == ["ama"] and close == ["amma"]  # same spelling wins; the other is only a hint
    assert matching.best("Zebedee", [("a", ["Kofi Boateng"])]) == ([], [])


@pytest.mark.django_db
def test_a_card_names_one_person_even_by_nickname_and_never_guesses(family_group, people):
    from apps.platform.identity.models import Person, PersonNameVariation

    ama, kofi = people["ama"], people["kofi"]
    PersonNameVariation.objects.create(person=kofi.person, name="Coffee", name_type="nickname")
    assert actions.person(account=ama, family_group=family_group, name="coffee") == kofi
    other = Person.objects.create(legal_name="Kofi Darko", date_of_birth=datetime.date(1985, 1, 1))
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import UserAccount

    UserAccount.objects.create_user(username="darko", password="x-Strong-1!", person=other)
    FamilyMembership.objects.create(family_group=family_group, person=other, status="active")
    with pytest.raises(actions.ActionError, match="Ask which one"):
        actions.person(account=ama, family_group=family_group, name="Kofi")


# --- totals, cuts and counts -----------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_a_long_list_says_its_true_total_and_the_next_part_is_fetched_on_request(family_group, people):
    from apps.departments.tasks.services import create_task

    ama = people["ama"]
    for i in range(60):
        create_task(account=ama, family_group=family_group, title=f"Chore {i:02d}")
    ctx = _ctx(ama, family_group)
    first = by_name()["tasks"](ctx, which="open")
    assert 'total="60"' in first and "The list is cut" in first and "offset=25" in first
    second = by_name()["tasks"](ctx, which="open", offset=25)
    third = by_name()["tasks"](ctx, which="open", offset=50)
    assert "Chore 25" in second and "Chore 59" in third and "<cut>" not in third
    # One question may read only so many records: past that the list says it is incomplete and gives no way on.
    from apps.platform.assistant.tools import MAX_REFS

    ctx.deps.refs.extend([None] * (MAX_REFS - len(ctx.deps.refs)))
    full = by_name()["tasks"](ctx, which="open", offset=0)
    assert "used up its limit" in full and "offset=" not in full


@pytest.mark.django_db
def test_counts_cover_only_what_the_asker_may_see(family_group, people):
    from apps.departments.tasks.models import Task
    from apps.departments.tasks.services import create_task

    ama, kofi = people["ama"], people["kofi"]
    for i in range(3):
        create_task(account=ama, family_group=family_group, title=f"Mine {i}", assignee=ama)
    hidden = create_task(account=ama, family_group=family_group, title="Respond to emergency")
    Task.objects.filter(id=hidden.id).update(source_object_type="WelfareCase")
    count = by_name()["count_records"]
    assert "3 open tasks." in count(_ctx(ama, family_group), what="tasks")  # the welfare one is not in the number
    assert "0 open tasks." in count(_ctx(kofi, family_group), what="tasks")  # Ama's tasks aren't Kofi's to count
    assert "Ama: 3" in count(_ctx(ama, family_group), what="tasks", by="assignee")
    assert "can be split by" in count(_ctx(ama, family_group), what="tasks", by="colour")


@pytest.mark.django_db
def test_tasks_for_a_named_person_ask_which_when_two_fit(family_group, people):
    from apps.departments.tasks.services import create_task

    ama = people["ama"]
    create_task(account=ama, family_group=family_group, title="Fix the gate", assignee=people["kofi"])
    out = by_name()["tasks"](_ctx(ama, family_group), which="open", assignee="Coffee")
    assert "Fix the gate" in out
    assert "Nobody on the family list" in by_name()["tasks"](_ctx(ama, family_group), assignee="Zebedee")


# --- the person's own time zone ---------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_a_time_said_is_read_and_shown_in_the_persons_own_zone(family_group, people):
    ama = people["ama"]
    assert str(zone.zone_of(ama)) == "UTC"  # Ghana: nothing changes
    with zone.in_zone(ama):
        assert actions.moment("2026-12-24T15:00", what="time").isoformat() == "2026-12-24T15:00:00+00:00"
        assert actions.when(actions.moment("2026-12-24T15:00", what="time")) == "Thu 24 Dec 2026, 15:00"
    _zone(ama, "America/New_York")
    with zone.in_zone(ama):
        said = actions.moment("2026-12-24T15:00", what="time")
        assert said == datetime.datetime(2026, 12, 24, 20, 0, tzinfo=datetime.timezone.utc)  # 15:00 in New York
        assert actions.when(said) == "Thu 24 Dec 2026, 15:00" and actions.local(said) == "2026-12-24T15:00"
    _zone(ama, "Mars/Base")
    assert str(zone.zone_of(ama)) == "UTC"  # a zone nobody knows falls back to the server's


@pytest.mark.django_db
def test_the_question_carries_their_date_weekday_and_zone(on, family_group):
    ama = on["ama"]
    _zone(ama, "Pacific/Auckland")
    ai.ask(account=ama, family_group=family_group, question="what's on today?")
    asked = TestProvider.sent[-1]["question"]
    local = timezone.now().astimezone(zone.zone_of(ama))
    assert f"{local:%A %d %B %Y, %H:}" in asked and "Pacific/Auckland" in asked


@pytest.mark.django_db
def test_events_are_shown_in_their_zone_by_the_tool_ask_uses(on, family_group):
    from apps.departments.calendars import services as cal

    ama = on["ama"]
    _zone(ama, "Pacific/Auckland")
    c = cal.create_calendar(account=ama, family_group=family_group, name="Ama", category="personal")
    start = (timezone.now() + datetime.timedelta(days=2)).replace(hour=22, minute=0, second=0, microsecond=0)
    cal.create_event(account=ama, calendar=c, title="Late call", starts_at=start, ends_at=start + datetime.timedelta(hours=1))
    TestProvider.script = [("upcoming_events", {"days": 5})]
    ai.ask(account=ama, family_group=family_group, question="when is the late call?")
    shown = TestProvider.sent[-1]["tool_outputs"][0][1]
    assert f"{start.astimezone(zone.zone_of(ama)):%a %d %b %Y %H:%M} (in " in shown and "): Late call" in shown


@pytest.mark.django_db
def test_events_say_how_far_off_they_are_by_the_persons_own_days(monkeypatch):
    import datetime
    from zoneinfo import ZoneInfo

    from django.utils import timezone

    from apps.platform.assistant.tools.calendar import _how_far

    auckland = ZoneInfo("Pacific/Auckland")
    now = datetime.datetime(2026, 12, 27, 1, 38, tzinfo=auckland)  # still the 26th in Ghana
    monkeypatch.setattr(timezone, "now", lambda: now)
    with timezone.override(auckland):
        said = [_how_far(now + datetime.timedelta(hours=h)) for h in (-26, 5, 35, 72)]
    assert said == ["2 days ago", "today", "tomorrow", "in 3 days"]


@pytest.mark.django_db
def test_overdue_by_the_clock_in_the_zone_of_whoever_it_is_for(family_group, people):
    from apps.departments.tasks.services import create_task

    ama = people["ama"]
    _zone(ama, "Pacific/Auckland")
    now = timezone.now().astimezone(zone.zone_of(ama))
    ago, ahead = now - datetime.timedelta(minutes=10), now + datetime.timedelta(minutes=10)
    create_task(account=ama, family_group=family_group, title="Was due", assignee=ama, due_date=ago.date(), due_time=ago.time())
    create_task(account=ama, family_group=family_group, title="Not yet", assignee=ama, due_date=ahead.date(), due_time=ahead.time())
    with zone.in_zone(ama):
        out = by_name()["tasks"](_ctx(ama, family_group), which="overdue")
    assert "Was due" in out and "Not yet" not in out
