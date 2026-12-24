"""D08 Phase 2: repetition, invitations and RSVP, attendance, reminders,
conflicts, availability (spec §4.5, §5, §6, §14; rules 1, 5, 12, 13)."""

import datetime
import re
from zoneinfo import ZoneInfo

import pytest
from django.core import mail
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.departments.calendars import planning
from apps.departments.calendars import services as cal
from apps.departments.calendars.models import EventInvitation, EventReminderLog
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

PASSWORD = "CorrectHorseBattery1!"
UTC = datetime.timezone.utc


def _member(username, family_group):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1985, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _client(username, family_group):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(request=request, username=username, password=PASSWORD,
                                   device_fingerprint=f"{username}-d", family_group_id=str(family_group.id))
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


@pytest.fixture
def people(family_group):
    return {n: _member(n, family_group) for n in ("ama", "kofi", "esi", "yaw")}


@pytest.fixture
def ama_cal(people, family_group):
    return cal.create_calendar(account=people["ama"], family_group=family_group, name="Ama", category="personal",
                               timezone_name="Europe/London")


def _event(ama_cal, people, start, hours=1, **kw):
    kw.setdefault("title", "Choir practice")
    return cal.create_event(account=people["ama"], calendar=ama_cal, starts_at=start, ends_at=start + datetime.timedelta(hours=hours),
                            timezone_name="Europe/London", **kw)


def _starts(rows):
    return [e.starts_at for e, _, _ in rows]


# --- repetition ---------------------------------------------------------------------------------


@pytest.mark.django_db
def test_weekly_repeats_on_chosen_days_and_keep_local_time_across_dst(family_group, people, ama_cal):
    first = datetime.datetime(2026, 10, 19, 18, 0, tzinfo=ZoneInfo("Europe/London"))  # Mon, summer time
    event = _event(ama_cal, people, first)
    planning.set_repeat(account=people["ama"], event=event, frequency="weekly", weekdays=[0, 3])  # Mon, Thu
    rows = cal.list_events(account=people["ama"], family_group=family_group, start=first - datetime.timedelta(days=1),
                           end=first + datetime.timedelta(days=14))
    local = [s.astimezone(ZoneInfo("Europe/London")) for s in _starts(rows)]
    assert [d.strftime("%a %d") for d in local] == ["Mon 19", "Thu 22", "Mon 26", "Thu 29"]
    assert all(d.hour == 18 for d in local)  # 18:00 before and after the clocks change on 25 Oct


@pytest.mark.django_db
def test_one_occurrence_can_be_skipped_moved_or_added(family_group, people, ama_cal):
    first = datetime.datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
    event = _event(ama_cal, people, first, title="Standup")
    planning.set_repeat(account=people["ama"], event=event, frequency="daily", count=5)
    day = datetime.timedelta(days=1)
    planning.skip_occurrence(account=people["ama"], event=event, original_start=first + day, reason="Holiday")
    planning.change_occurrence(account=people["ama"], event=event, original_start=first + 2 * day,
                               starts_at=first + 2 * day + datetime.timedelta(hours=3), title="Late standup")
    planning.add_occurrence(account=people["ama"], event=event, starts_at=first + 10 * day)
    with pytest.raises(ValidationPlatformError):
        planning.skip_occurrence(account=people["ama"], event=event, original_start=first + datetime.timedelta(hours=5))
    rows = cal.list_events(account=people["ama"], family_group=family_group, start=first, end=first + 12 * day)
    titles = [(e.starts_at.day, e.starts_at.hour, e.title) for e, _, _ in rows]
    assert titles == [(1, 9, "Standup"), (3, 12, "Late standup"), (4, 9, "Standup"), (5, 9, "Standup"), (11, 9, "Standup")]


@pytest.mark.django_db
def test_this_and_future_starts_a_new_series_and_keeps_the_past(family_group, people, ama_cal):
    first = datetime.datetime(2027, 1, 4, 19, 0, tzinfo=UTC)
    event = _event(ama_cal, people, first, title="Bible study")
    planning.set_repeat(account=people["ama"], event=event, frequency="weekly")
    planning.invite(account=people["ama"], event=event, usernames=["kofi"])
    split_at = first + datetime.timedelta(weeks=2)
    new = planning.split_future(account=people["ama"], event=event, original_start=split_at, changes={"location": "Esi's house"})
    rows = cal.list_events(account=people["ama"], family_group=family_group, start=first, end=first + datetime.timedelta(weeks=4))
    assert [(e.starts_at.day, e.location) for e, _, _ in rows] == [(4, ""), (11, ""), (18, "Esi's house"), (25, "Esi's house")]
    assert new.split_from == event and new.invitations.filter(account=people["kofi"]).exists()


# --- invitations --------------------------------------------------------------------------------


@pytest.mark.django_db
def test_invitations_let_you_see_but_not_change(family_group, people, ama_cal):
    start = timezone.now() + datetime.timedelta(days=3)
    event = _event(ama_cal, people, start, title="Medical appointment", details_private=True)
    kofi = people["kofi"]
    with pytest.raises(PermissionDeniedError):
        cal.get_event(account=kofi, event_id=event.id, family_group=family_group)
    planning.invite(account=people["ama"], event=event, usernames=["kofi"])
    _, visibility, edit = cal.get_event(account=kofi, event_id=event.id, family_group=family_group)
    assert visibility == "full" and edit is None  # rule 1
    with pytest.raises(PermissionDeniedError):
        cal.update_event(account=kofi, event=event, changes={"title": "x"})
    with pytest.raises(PermissionDeniedError):
        planning.invite(account=kofi, event=event, usernames=["esi"])
    assert any("invited" in t for t in Notification.objects.filter(recipient=kofi).values_list("title", flat=True))


@pytest.mark.django_db
def test_capacity_waiting_list_and_promotion(family_group, people, ama_cal):
    event = _event(ama_cal, people, timezone.now() + datetime.timedelta(days=5), title="Boat trip")
    event.capacity = 1
    event.save()
    planning.invite(account=people["ama"], event=event, usernames=["kofi", "esi"])
    assert planning.respond(account=people["kofi"], event=event, response="accepted").response == "accepted"
    assert planning.respond(account=people["esi"], event=event, response="accepted").response == "waitlisted"
    planning.respond(account=people["kofi"], event=event, response="declined", note="Sea-sick")
    assert EventInvitation.objects.get(event=event, account=people["esi"]).response == "accepted"
    with pytest.raises(PermissionDeniedError):
        planning.respond(account=people["yaw"], event=event, response="accepted")


@pytest.mark.django_db
def test_external_guests_answer_by_link_and_see_only_their_invitation(family_group, people, ama_cal):
    event = _event(ama_cal, people, timezone.now() + datetime.timedelta(days=10), title="Naming ceremony",
                   description="Private family notes", location="East Legon")
    planning.invite(account=people["ama"], event=event, guests=[{"name": "Auntie Efua", "email": "efua@example.org"}])
    token = re.search(r"rsvp#token=([A-Za-z0-9_-]+)", mail.outbox[-1].body).group(1)
    view = planning.guest_view(token)
    assert view["title"] == "Naming ceremony" and "description" not in view and "Private" not in str(view)
    assert planning.guest_respond(token, "tentative", "Flight not booked yet")["response"] == "tentative"
    assert EventInvitation.objects.get(guest_email="efua@example.org").token_hash != token
    with pytest.raises(PermissionDeniedError):
        planning.guest_view("not-a-real-token")
    r = APIClient().post("/api/v1/calendar/rsvp/", {"token": token, "response": "accepted"}, format="json")
    assert r.status_code == 200 and r.json()["response"] == "accepted"


@pytest.mark.django_db
def test_attendance_is_recorded_after_the_event_and_kept_apart_from_rsvp(family_group, people, ama_cal):
    event = _event(ama_cal, people, timezone.now() + datetime.timedelta(days=1))
    inv = planning.invite(account=people["ama"], event=event, usernames=["kofi"])[0]
    planning.respond(account=people["kofi"], event=event, response="accepted")
    with pytest.raises(ValidationPlatformError):
        planning.record_attendance(account=people["ama"], invitation=inv, attendance="absent")
    event.starts_at = timezone.now() - datetime.timedelta(hours=2)
    event.ends_at = timezone.now() - datetime.timedelta(hours=1)
    event.save()
    inv.refresh_from_db()
    with pytest.raises(PermissionDeniedError):
        planning.record_attendance(account=people["kofi"], invitation=inv, attendance="in_person")
    planning.record_attendance(account=people["ama"], invitation=inv, attendance="absent")
    inv.refresh_from_db()
    assert inv.response == "accepted" and inv.attendance == "absent"


# --- reminders -------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_reminders_go_once_to_people_who_are_coming(family_group, people, ama_cal):
    now = timezone.now()
    event = _event(ama_cal, people, now + datetime.timedelta(minutes=55), title="Family call")
    planning.set_reminders(account=people["ama"], event=event, minutes=[60])
    planning.invite(account=people["ama"], event=event, usernames=["kofi", "esi", "yaw"])
    planning.respond(account=people["kofi"], event=event, response="accepted")
    planning.respond(account=people["esi"], event=event, response="declined", note="Busy")
    planning.respond(account=people["yaw"], event=event, response="accepted")
    planning.mute_reminders(account=people["yaw"], event=event, muted=True)
    assert planning.send_event_reminders(now=now) == 2 and planning.send_event_reminders(now=now) == 0
    assert set(EventReminderLog.objects.values_list("account__username", flat=True)) == {"ama", "kofi"}
    with pytest.raises(ValidationPlatformError):
        planning.set_reminders(account=people["ama"], event=event, minutes=[-5])


# --- conflicts and availability --------------------------------------------------------------------


@pytest.mark.django_db
def test_conflicts_warn_but_never_block(family_group, people, ama_cal):
    start = timezone.now() + datetime.timedelta(days=2)
    _event(ama_cal, people, start, title="Dentist")
    c = _client("ama", family_group)
    r = c.post("/api/v1/calendar/events/", {"calendar_id": str(ama_cal.id), "title": "Lunch with Esi",
                                             "starts_at": (start + datetime.timedelta(minutes=30)).isoformat(),
                                             "ends_at": (start + datetime.timedelta(hours=2)).isoformat()}, format="json")
    assert r.status_code == 201 and [x["title"] for x in r.json()["conflicts"]] == ["Dentist"]


@pytest.mark.django_db
def test_availability_only_where_already_shared_and_never_what(family_group, people, ama_cal):
    start = timezone.now() + datetime.timedelta(days=1)
    _event(ama_cal, people, start, title="Therapy session", details_private=True)
    window = {"start": start - datetime.timedelta(hours=1), "end": start + datetime.timedelta(days=1)}
    kofi = people["kofi"]
    before = planning.free_busy(account=kofi, family_group=family_group, usernames=["ama"], **window)[0]
    assert before["shared"] is False and before["busy"] == []
    cal.grant_calendar_access(account=people["ama"], calendar=ama_cal, recipient=kofi, level="busy")
    after = planning.free_busy(account=kofi, family_group=family_group, usernames=["ama"], **window)[0]
    assert after["shared"] and len(after["busy"]) == 1 and "Therapy" not in str(after)
    slots = planning.suggest_times(account=kofi, family_group=family_group, usernames=["ama"], duration_minutes=60,
                                   start_date=start.date(), tz="UTC")["slots"]
    assert slots and all(not (s["starts_at"] < start + datetime.timedelta(hours=1) and s["ends_at"] > start) for s in slots)


@pytest.mark.django_db
def test_task_deadlines_show_on_the_calendar_only_to_people_who_see_the_task(family_group, people, ama_cal):
    from apps.departments.tasks.services import create_task

    due = timezone.localdate() + datetime.timedelta(days=2)
    create_task(account=people["ama"], family_group=family_group, title="Renew passport", due_date=due)
    rng = {"start": timezone.now(), "end": timezone.now() + datetime.timedelta(days=7)}
    assert [t["title"] for t in planning.tasks_due(account=people["ama"], family_group=family_group, **rng)] == ["Renew passport"]
    assert planning.tasks_due(account=people["kofi"], family_group=family_group, **rng) == []


@pytest.mark.django_db
def test_ics_export_hides_private_details(family_group, people, ama_cal):
    start = timezone.now() + datetime.timedelta(days=1)
    _event(ama_cal, people, start, title="Therapy session", details_private=True)
    cal.grant_calendar_access(account=people["ama"], calendar=ama_cal, recipient=people["kofi"], level="view")
    text = _client("kofi", family_group).get("/api/v1/calendar/export.ics").content.decode()
    assert "BEGIN:VCALENDAR" in text and "SUMMARY:Busy" in text and "Therapy" not in text


# --- outsider-review regressions ---------------------------------------------


@pytest.mark.django_db
def test_long_daily_series_keep_going(family_group, people, ama_cal):
    first = datetime.datetime(2027, 1, 1, 7, 0, tzinfo=UTC)
    event = _event(ama_cal, people, first, title="Morning prayer")
    planning.set_repeat(account=people["ama"], event=event, frequency="daily")
    later = first + datetime.timedelta(days=1500)  # beyond the old 1,000-occurrence cap
    rows = cal.list_events(account=people["ama"], family_group=family_group, start=later, end=later + datetime.timedelta(days=2))
    assert len(rows) == 2


@pytest.mark.django_db
def test_cancelling_tells_the_invitees(family_group, people, ama_cal):
    event = _event(ama_cal, people, timezone.now() + datetime.timedelta(days=4), title="Picnic")
    planning.invite(account=people["ama"], event=event, usernames=["kofi"])
    cal.change_status(account=people["ama"], event=event, status="cancelled", reason="Rain")
    assert Notification.objects.filter(recipient=people["kofi"], title="Cancelled: Picnic").exists()

@pytest.mark.django_db
def test_my_invitations_list_waiting_and_answered_upcoming_only(people, ama_cal, family_group):
    """The Invites page: your upcoming invitations, waiting or answered."""
    soon = timezone.now() + datetime.timedelta(days=2)
    later = timezone.now() + datetime.timedelta(days=5)
    past = timezone.now() - datetime.timedelta(days=5)
    a = _event(ama_cal, people, soon, title="Lunch")
    b = _event(ama_cal, people, later, title="Choir")
    old = _event(ama_cal, people, past, title="Old")
    for e in (a, b, old):
        planning.invite(account=people["ama"], event=e, usernames=["kofi"])
    c = _client("kofi", family_group)
    waiting = c.get("/api/v1/calendar/invitations/mine/", {"status": "pending", "page": 1}).json()
    assert [r["event"]["title"] for r in waiting["results"]] == ["Lunch", "Choir"], "soonest first, no past events"
    c.post(f"/api/v1/calendar/events/{a.id}/rsvp/", {"response": "accepted"}, format="json")
    waiting = c.get("/api/v1/calendar/invitations/mine/", {"status": "pending", "page": 1}).json()
    answered = c.get("/api/v1/calendar/invitations/mine/", {"status": "answered", "page": 1}).json()
    assert [r["event"]["title"] for r in waiting["results"]] == ["Choir"]
    assert [(r["event"]["title"], r["response"]) for r in answered["results"]] == [("Lunch", "accepted")]
    assert _client("esi", family_group).get("/api/v1/calendar/invitations/mine/", {"page": 1}).json()["count"] == 0


@pytest.mark.django_db
def test_my_invitations_keep_repeating_events_and_drop_archived_ones(people, ama_cal, family_group):
    """A weekly event that started last week still waits for an answer;
    an archived event, or one on an archived calendar, doesn't."""
    weekly = _event(ama_cal, people, timezone.now() - datetime.timedelta(days=6), title="Weekly choir")
    planning.set_repeat(account=people["ama"], event=weekly, frequency="weekly")
    archived = _event(ama_cal, people, timezone.now() + datetime.timedelta(days=3), title="Archived")
    for e in (weekly, archived):
        planning.invite(account=people["ama"], event=e, usernames=["kofi"])
    archived.status = "archived"
    archived.save()
    c = _client("kofi", family_group)
    titles = [r["event"]["title"] for r in c.get("/api/v1/calendar/invitations/mine/", {"status": "pending", "page": 1}).json()["results"]]
    assert titles == ["Weekly choir"]


@pytest.mark.django_db
def test_yes_again_on_the_waiting_list_keeps_your_place(family_group, people, ama_cal):
    event = _event(ama_cal, people, timezone.now() + datetime.timedelta(days=5), title="Boat trip")
    event.capacity = 1
    event.save()
    planning.invite(account=people["ama"], event=event, usernames=["kofi", "esi", "yaw"])
    planning.respond(account=people["kofi"], event=event, response="accepted")
    planning.respond(account=people["esi"], event=event, response="accepted")
    planning.respond(account=people["yaw"], event=event, response="accepted")
    before = Notification.objects.filter(recipient=people["ama"]).count()
    planning.respond(account=people["esi"], event=event, response="accepted")  # still full: still waiting
    assert Notification.objects.filter(recipient=people["ama"]).count() == before
    planning.respond(account=people["kofi"], event=event, response="declined")
    assert EventInvitation.objects.get(event=event, account=people["esi"]).response == "accepted", "Esi was first in the queue"


@pytest.mark.django_db
def test_guest_emails_are_checked_once_each_and_a_failed_send_is_reported(family_group, people, ama_cal, monkeypatch):
    from apps.platform.notifications import channels

    event = _event(ama_cal, people, timezone.now() + datetime.timedelta(days=10), title="Outdooring")
    with pytest.raises(ValidationPlatformError, match="isn't an email"):
        planning.invite(account=people["ama"], event=event, guests=[{"name": "Nobody", "email": "not-an-email"}])
    planning.invite(account=people["ama"], event=event, guests=[{"name": "Auntie Efua", "email": "efua@example.org"}])
    with pytest.raises(ValidationPlatformError, match="already invited"):
        planning.invite(account=people["ama"], event=event, guests=[{"name": "Efua again", "email": "EFUA@example.org"}])

    def broken(*args, **kwargs):
        raise channels.ChannelError("mail is down")

    monkeypatch.setattr(channels, "send_email", broken)
    made = planning.invite(account=people["ama"], event=event, guests=[{"name": "Uncle Kwesi", "email": "kwesi@example.org"}])
    assert made[0].email_failed is True
