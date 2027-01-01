"""Reminders the day before, 2 hours before, 10 minutes before and at the time: events, tasks and
FamilyAI's own; through quiet hours only for what the person set themselves; and the phone's own ring."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.calendars import planning
from apps.departments.calendars.tests.test_calendars_phase2 import _client, _event, ama_cal, people  # noqa: F401
from apps.departments.tasks import services as ts
from apps.departments.tasks import work
from apps.platform.assistant import pending, proactive
from apps.platform.assistant.models import AssistantReminder
from apps.platform.assistant.tests.test_actions import _confirm, _on
from apps.platform.assistant.tools import Ctx
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications import lead, rings
from apps.platform.notifications.models import Notification, NotificationDelivery
from apps.platform.notifications.services import get_or_create_preferences
from apps.platform.notifications.tasks import deliver_due_notifications

pytestmark = pytest.mark.django_db
MIN = datetime.timedelta(minutes=1)
N = Notification


def _start(days=3):
    return (timezone.now() + datetime.timedelta(days=days)).replace(second=0, microsecond=0)


def _titles(account, kind):
    return list(N.objects.filter(recipient=account, source_object_type=kind).order_by("created_at").values_list("title", flat=True))


def _quiet_now(account):
    prefs, now = get_or_create_preferences(account=account), timezone.now()
    prefs.quiet_hours_enabled, prefs.timezone = True, "UTC"
    prefs.quiet_hours_start, prefs.quiet_hours_end = (now - 60 * MIN).time(), (now + 180 * MIN).time()
    prefs.save()


def test_words():
    assert lead.said(lead.USUAL) == "1 day before, 2 hours before, 10 minutes before and at the time"
    assert [lead.ahead(m) for m in (10080, 60, 90, 1, 0)] == ["in 1 week", "in 1 hour", "in 90 minutes", "in 1 minute", "now"]
    for bad in ([-1], [40321], ["10"], [True], "10", [1, 2, 3, 4, 5, 6]):
        with pytest.raises(ValidationPlatformError):
            lead.clean(bad)


def test_an_event_reminds_four_times_and_at_the_time_itself(family_group, people, ama_cal):  # noqa: F811
    start = _start()
    event = _event(ama_cal, people, start, title="Lunch", location="City mall")
    for m in (1441, 1440, 121, 120, 11, 10, 9, 0, -1):
        planning.send_event_reminders(now=start - m * MIN)
    assert _titles(people["ama"], "Event") == [f"Starting {w}: Lunch" for w in ("in 1 day", "in 2 hours", "in 10 minutes", "now")]
    n = N.objects.get(source_object_id=str(event.id), title="Starting now: Lunch")
    assert n.metadata["place"] == "City mall" and "City mall" in n.body and "email" not in n.channels
    # None chosen, others chosen, and back to the usual.
    planning.set_reminders(account=people["ama"], event=event, minutes=[])
    assert planning.send_event_reminders(now=start - 120 * MIN) == 0
    planning.set_reminders(account=people["ama"], event=event, minutes=None)
    event.refresh_from_db()
    assert event.reminder_minutes is None


def test_usual_times_already_past_are_left_out(family_group, people, ama_cal):  # noqa: F811
    start = timezone.now() + 115 * MIN
    _event(ama_cal, people, start)
    assert planning.send_event_reminders(now=timezone.now()) == 0  # 2 hours before was 5 minutes ago
    assert planning.send_event_reminders(now=start - 10 * MIN) == 1
    # The server was down over the start: "now" an hour later would be wrong.
    assert planning.send_event_reminders(now=start + 60 * MIN) == 0


def test_an_all_day_event_reminds_the_day_before_and_that_morning(family_group, people, ama_cal):  # noqa: F811
    from zoneinfo import ZoneInfo

    day = datetime.datetime.combine((timezone.now() + datetime.timedelta(days=4)).date(), datetime.time(0), tzinfo=ZoneInfo("Europe/London"))
    _event(ama_cal, people, day, hours=24, title="Reunion", all_day=True)
    for d, h in ((-1, 7), (-1, 8), (0, 0), (0, 8), (1, 8)):
        planning.send_event_reminders(now=day + datetime.timedelta(days=d, hours=h, minutes=1))
    assert _titles(people["ama"], "Event") == ["Tomorrow: Reunion", "Today: Reunion"]


def test_a_repeating_event_reminds_each_time(family_group, people, ama_cal):  # noqa: F811
    start = _start(1)
    event = _event(ama_cal, people, start, title="Choir")
    planning.set_repeat(account=people["ama"], event=event, frequency="weekly")
    for week in (0, 1, 2):
        assert planning.send_event_reminders(now=start + datetime.timedelta(weeks=week) - 10 * MIN) == 1


def test_a_task_with_a_time_reminds_four_times_and_one_without_keeps_its_days(family_group, people):  # noqa: F811
    ama, kofi, due = people["ama"], people["kofi"], _start()
    task = ts.create_task(account=ama, family_group=family_group, title="Pay the plumber", assignee=kofi, due_date=due.date(), due_time=due.time())
    for m in (1440, 1440, 120, 10, 0):
        work.send_timed_reminders(now=due - m * MIN)
    timed = [t for t in _titles(kofi, "Task") if t.startswith("Due")]
    assert timed == [f"Due {w}: Pay the plumber" for w in ("in 1 day", "in 2 hours", "in 10 minutes", "now")]
    assert work.send_reminders(today=due.date()) == 0  # not said twice
    plain = ts.create_task(account=ama, family_group=family_group, title="Buy paint", assignee=kofi, due_date=due.date())
    assert work.send_timed_reminders(now=due) == 0 and work.send_reminders(today=due.date()) == 1
    ts.update_task(account=ama, task=task, changes={"reminder_minutes": [60]})
    assert work.send_timed_reminders(now=due - 60 * MIN) == 1
    ts.update_task(account=ama, task=plain, changes={"reminder_minutes": None})


def test_quiet_hours_let_through_only_the_last_two_and_only_your_own(family_group, people, ama_cal):  # noqa: F811
    ama, kofi = people["ama"], people["kofi"]
    start = _start(1)
    event = _event(ama_cal, people, start, title="Night bus")
    planning.invite(account=ama, event=event, usernames=["kofi"])
    planning.respond(account=kofi, event=event, response="accepted")
    N.objects.all().delete()
    _quiet_now(ama)
    _quiet_now(kofi)
    planning.send_event_reminders(now=start - 120 * MIN)
    assert set(N.objects.values_list("status", flat=True)) == {"pending"}
    planning.send_event_reminders(now=start - 10 * MIN)
    late = {n.recipient_id: n.status for n in N.objects.filter(title__contains="10 minutes")}
    assert late[ama.id] == "delivered" and late[kofi.id] == "pending"


def test_a_held_reminder_that_would_come_too_late_goes_in_the_list_without_a_sound(family_group, people, ama_cal):  # noqa: F811
    kofi, start = people["kofi"], timezone.now() + 30 * MIN  # quiet for 3 more hours
    event = _event(ama_cal, people, start)
    planning.set_reminders(account=people["ama"], event=event, minutes=[30])
    planning.invite(account=people["ama"], event=event, usernames=["kofi"])
    planning.respond(account=kofi, event=event, response="accepted")
    _quiet_now(kofi)
    planning.send_event_reminders(now=timezone.now())
    n = N.objects.get(recipient=kofi, title__startswith="Starting")
    assert n.status == "delivered" and not NotificationDelivery.objects.filter(notification=n, channel="push").exclude(status="skipped_quiet").exists()


def _card(account, family_group, **inputs):
    proactive.update_settings(account=account, family_group=family_group, data={"reminders": {"enabled": True}})
    deps = Ctx(account=account, family_group=family_group)
    out = pending.prepare(deps, "set_reminder", {"about": "Dentist", **inputs})
    return pending.PendingAction.objects.get(id=deps.cards[0]) if deps.cards else out


@pytest.fixture
def acting(people, family_group, settings):  # noqa: F811
    settings.ASSISTANT_PROVIDER = "test"
    _on(family_group, people["ama"])
    pending.set_actions(account=people["ama"], family_group=family_group, enabled=True)
    return people["ama"]


def test_familyais_reminder_comes_four_times_and_cancelling_stops_them_all(family_group, acting):
    at = _start()
    pa = _card(acting, family_group, at=at.isoformat(), place="City clinic")
    rows = dict(pa.card["rows"])
    assert rows["Reminders"] == "1 day before, 2 hours before, 10 minutes before and at the time" and rows["Place"] == "City clinic"
    _confirm(acting, family_group, pa)
    r = AssistantReminder.objects.get()
    notices = N.objects.filter(source_object_type="AssistantReminder", source_object_id=str(r.id))
    assert sorted(n.scheduled_for for n in notices) == [at - m * MIN for m in lead.USUAL] and r.notification.scheduled_for == at
    assert sorted(bool(n.metadata.get("through_quiet")) for n in notices) == [False, False, True, True]
    shown = proactive.list_reminders(account=acting, family_group=family_group)[0]
    assert shown["ring"] == "family" and shown["place"] == "City clinic" and shown["status"] == "scheduled"
    c = _client("ama", family_group)
    for on, app in ((False, ""), (True, "family")):
        assert c.patch(f"/api/v1/assistant/reminders/{r.id}/", {"ring": on}, format="json").json()["ring"] == app
    assert _client("kofi", family_group).patch(f"/api/v1/assistant/reminders/{r.id}/", {"ring": True}, format="json").status_code == 400
    # The first has come: it's still waiting for the rest, and cancelling stops those.
    N.objects.filter(id=min(notices, key=lambda n: n.scheduled_for).id).update(scheduled_for=timezone.now() - MIN)
    assert deliver_due_notifications() == 1
    proactive.cancel_reminder(account=acting, family_group=family_group, reminder_id=r.id)
    with pytest.raises(ValidationPlatformError):
        proactive.set_ring(account=acting, family_group=family_group, reminder_id=r.id, on=True)
    assert notices.filter(status="pending").count() == 0 and notices.filter(status="dismissed").count() == 3


def test_a_soon_reminder_only_has_what_is_left_and_its_card_can_be_corrected(family_group, acting):
    from apps.platform.assistant import editing

    at = timezone.now() + 60 * MIN
    pa = _card(acting, family_group, at=at.isoformat())
    assert dict(pa.card["rows"])["Reminders"] == "10 minutes before and at the time"
    who = dict(account=acting, family_group=family_group, action_id=pa.id)
    names = {f["name"]: f for f in editing.fields(**who)["fields"]}
    assert names["minutes_before"]["value"] == ["1440", "120", "10", "0"] and names["ring"]["value"] == "yes"  # fills the screen unless it's turned off
    editing.correct(**who, shown_fingerprint=pa.fingerprint, given={"minutes_before": ["30"], "ring": "yes", "place": "City market"})
    pa.refresh_from_db()
    rows = dict(pa.card["rows"])
    assert rows["Reminders"] == "30 minutes before" and rows["Place"] == "City market" and "Rings like an alarm" in rows
    assert "already passed" in _card(acting, family_group, at=at.isoformat(), minutes_before=[120])


def test_a_phone_rings_for_your_own_events_and_tasks_until_they_end(family_group, people, ama_cal):  # noqa: F811
    ama, kofi, start = people["ama"], people["kofi"], _start()
    event = _event(ama_cal, people, start, title="Flight", location="City airport", details_private=True)
    task = ts.create_task(account=ama, family_group=family_group, title="Call", assignee=ama, due_date=(start - 5 * MIN).date(), due_time=(start - 5 * MIN).time())
    c = _client("ama", family_group)
    for kind, o in (("Event", event), ("Task", task)):
        assert c.post("/api/v1/notifications/rings/", {"type": kind, "id": str(o.id), "on": True}, format="json").json() == {"on": True}
    got = c.get("/api/v1/notifications/rings/").json()
    assert [(r["type"], r["text"], r["place"]) for r in got][-1] == ("Event", "Flight", "City airport") and len(got) == 2
    assert c.get(f"/api/v1/calendar/events/{event.id}/").json()["rings"] is True and c.get(f"/api/v1/tasks/{task.id}/").json()["rings"] is True
    # Someone who can't see it can't ring for it, and an odd kind or a wrong id is refused.
    with pytest.raises(PermissionDeniedError):
        rings.choose(account=kofi, family_group=family_group, kind="Event", object_id=str(event.id), on=True)
    assert c.post("/api/v1/notifications/rings/", {"type": "Person", "id": "x", "on": True}, format="json").status_code == 400
    ts.update_task(account=ama, task=task, changes={"due_time": None})
    type(event).objects.filter(id=event.id).update(status="cancelled")
    assert c.get("/api/v1/notifications/rings/").json() == []


def test_the_api_takes_usual_none_or_chosen_times(family_group, people, ama_cal):  # noqa: F811
    c, event = _client("ama", family_group), _event(ama_cal, people, _start())
    url = f"/api/v1/calendar/events/{event.id}/"
    assert c.get(url).json()["reminder_minutes"] == [1440, 120, 10, 0] and c.get(url).json()["reminders_usual"] is True
    for chosen in ([], [30, 0]):
        got = c.post(url + "reminders/", {"minutes": chosen}, format="json").json()
        assert got["reminder_minutes"] == chosen and got["reminders_usual"] is False
    assert c.post(url + "reminders/", {"minutes": None}, format="json").json()["reminders_usual"] is True
