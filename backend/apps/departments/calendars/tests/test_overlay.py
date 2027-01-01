"""What else shows on the calendar: due tasks, the person's own reminders and the meetings they are invited to."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.calendars import overlay
from apps.departments.calendars import services as cal
from apps.departments.calendars.tests.test_calendars_phase2 import _client, _member

UTC = datetime.timezone.utc


@pytest.fixture
def people(family_group):
    return {n: _member(n, family_group) for n in ("ama", "kofi")}


def _reminder(account, family_group, text, at):
    from apps.platform.assistant.models import AssistantReminder

    return AssistantReminder.objects.create(account=account, family_group=family_group, text=text, remind_at=at)


def _range():
    return {"start": timezone.now(), "end": timezone.now() + datetime.timedelta(days=7)}


@pytest.mark.django_db
def test_a_reminder_shows_only_to_its_owner(family_group, people):
    _reminder(people["ama"], family_group, "Call the bank", timezone.now() + datetime.timedelta(days=1))
    mine = overlay.also_on(account=people["ama"], family_group=family_group, **_range())
    assert [r["title"] for r in mine["reminders"]] == ["Call the bank"]
    assert overlay.also_on(account=people["kofi"], family_group=family_group, **_range())["reminders"] == []


@pytest.mark.django_db
def test_a_repeating_reminder_shows_once_at_its_next_time_with_how_it_repeats(family_group, people):
    from apps.platform.assistant.models import AssistantReminder

    r = _reminder(people["ama"], family_group, "Bins", timezone.now() + datetime.timedelta(days=1))
    AssistantReminder.objects.filter(id=r.id).update(repeat="daily", repeat_every=2)
    got = overlay.also_on(account=people["ama"], family_group=family_group, **_range())["reminders"]
    assert [(x["title"], x["repeats"]) for x in got] == [("Bins", "Every 2 days")]
    _reminder(people["ama"], family_group, "Once", timezone.now() + datetime.timedelta(days=2))
    assert overlay.also_on(account=people["ama"], family_group=family_group, **_range())["reminders"][1]["repeats"] == ""


@pytest.mark.django_db
def test_the_endpoint_gives_reminders_to_nobody_else_even_an_administrator(family_group, people):
    from apps.platform.identity.models import UserAccount

    _reminder(people["ama"], family_group, "Call the bank", timezone.now() + datetime.timedelta(days=1))
    admin = people["kofi"]
    UserAccount.objects.filter(id=admin.id).update(is_staff=True, is_superuser=True)
    body = _client("kofi", family_group).get("/api/v1/calendar/also-on/").json()
    assert body["reminders"] == []
    assert [r["title"] for r in _client("ama", family_group).get("/api/v1/calendar/also-on/").json()["reminders"]] == ["Call the bank"]


@pytest.mark.django_db
def test_a_sent_or_far_off_reminder_is_left_out(family_group, people):
    from apps.platform.assistant.models import AssistantReminder

    r = _reminder(people["ama"], family_group, "Done one", timezone.now() + datetime.timedelta(days=1))
    AssistantReminder.objects.filter(id=r.id).update(status="sent")
    _reminder(people["ama"], family_group, "Far off", timezone.now() + datetime.timedelta(days=60))
    assert overlay.also_on(account=people["ama"], family_group=family_group, **_range())["reminders"] == []


@pytest.mark.django_db
def test_an_event_of_the_same_name_hides_nothing(family_group, people):
    from apps.departments.tasks.services import create_task

    cal_ = cal.create_calendar(account=people["ama"], family_group=family_group, name="Ama", category="personal", timezone_name="UTC")
    at = timezone.now().replace(hour=15, minute=0, second=0, microsecond=0) + datetime.timedelta(days=2)
    cal.create_event(account=people["ama"], calendar=cal_, title="Dentist", starts_at=at, ends_at=at + datetime.timedelta(hours=1), timezone_name="UTC")
    _reminder(people["ama"], family_group, "dentist", at - datetime.timedelta(hours=2))
    _reminder(people["ama"], family_group, "Buy milk", at)
    create_task(account=people["ama"], family_group=family_group, title="Dentist", due_date=timezone.localtime(at).date())
    out = overlay.also_on(account=people["ama"], family_group=family_group, **_range())
    assert [r["title"] for r in out["reminders"]] == ["dentist", "Buy milk"]
    assert [t["title"] for t in out["tasks"]] == ["Dentist"]
    midnight = timezone.localtime(at).replace(hour=0, minute=0)
    before = overlay.also_on(account=people["ama"], family_group=family_group, start=midnight - datetime.timedelta(days=1), end=midnight)
    assert before["tasks"] == []  # due on the day after the last one shown


@pytest.mark.django_db
def test_a_whole_family_meeting_shows_for_every_member_and_nobody_else(family_group, people):
    from apps.departments.governance.models import Meeting

    start = timezone.now() + datetime.timedelta(days=2)
    m = Meeting.objects.create(family_group=family_group, title="Reunion plans", starts_at=start, created_by=people["ama"])
    window = {"family_group": family_group, "start": timezone.now(), "end": start + datetime.timedelta(days=3)}
    for who in people.values():
        out = overlay.also_on(account=who, **window)
        assert [(x["id"], x["body"]) for x in out["meetings"]] == [(str(m.id), "Whole family")]
    Meeting.objects.filter(id=m.id).update(status=Meeting.Status.CANCELLED)
    assert overlay.also_on(account=people["ama"], **window)["meetings"] == []


@pytest.mark.django_db
def test_a_calendar_says_who_can_see_it(family_group, people):
    mine = cal.create_calendar(account=people["ama"], family_group=family_group, name="Mine", category="personal", timezone_name="UTC")
    assert overlay.who_sees(mine, people["ama"]) == "Only me"
    assert overlay.who_sees(mine, people["kofi"]) == "Some people"
    cal.grant_calendar_access(account=people["ama"], calendar=mine, recipient=people["kofi"], level="view")
    assert overlay.who_sees(mine, people["ama"]) == "Some people"
    cal.update_calendar(account=people["ama"], calendar=mine, changes={"visibility": "family"})
    mine.refresh_from_db()
    assert overlay.who_sees(mine, people["ama"]) == "Family"
    rows = _client("ama", family_group).get("/api/v1/calendar/calendars/").json()
    assert {r["name"]: r["who_sees"] for r in rows}["Mine"] == "Family"
