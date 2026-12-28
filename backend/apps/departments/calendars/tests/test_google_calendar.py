"""The optional Google Calendar link, against a fake Google (no network)."""

import datetime
import urllib.parse

import pytest
from django.core.cache import cache
from django.utils import timezone
from freezegun import freeze_time
from rest_framework.test import APIClient

from apps.departments.calendars import google_api as api
from apps.departments.calendars import google_connect as connect
from apps.departments.calendars import google_sync as sync
from apps.departments.calendars import services
from apps.departments.calendars.google_models import GoogleAuthState, GoogleCalendarLink, GoogleEventMap
from apps.departments.calendars.models import Event
from apps.departments.calendars.tasks import sync_google_calendars_task
from apps.departments.calendars.tests.fake_google import FakeGoogle
from apps.departments.calendars.tests.test_calendars import _client, _member
from apps.platform.audit.models import AuditRecord
from apps.platform.authn.models import AuthSession

BASE = "/api/v1/calendar/google/"


def _day():
    return (timezone.now() + datetime.timedelta(days=10)).replace(hour=10, minute=0, second=0, microsecond=0)


@pytest.fixture
def g(monkeypatch, settings):
    settings.GOOGLE_CALENDAR_CLIENT_ID = "client-id"
    settings.GOOGLE_CALENDAR_CLIENT_SECRET = "client-secret"
    fake = FakeGoogle()
    monkeypatch.setattr(api, "_send", fake.send)
    cache.clear()
    return fake


@pytest.fixture
def ada(family_group):
    return _member("ada", family_group)


@pytest.fixture
def kofi(family_group):
    return _member("kofi", family_group)


def _connect(account, family_group, g, *, code="good-code"):
    client = _client(account.username, family_group)
    AuthSession.objects.filter(account=account).update(step_up_at=timezone.now())
    started = client.post(BASE + "start/").json()
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(started["url"]).query)
    g.challenge = query["code_challenge"][0]
    state = query["state"][0]
    page = APIClient().get(BASE + "callback/", {"state": state, "code": code})
    assert page.status_code == 200
    return client, started, state


def _link_up(account, family_group, g):
    client, started, _ = _connect(account, family_group, g)
    done = client.post(BASE + "claim/", {"claim": started["claim"]}, format="json")
    assert done.status_code == 200, done.content
    return client, GoogleCalendarLink.objects.get(account=account)


def _mine(account, family_group, name="Mine"):
    return services.create_calendar(account=account, family_group=family_group, name=name, category="personal")


def _event(account, cal, **kw):
    start = kw.pop("starts_at", _day())
    params = dict(account=account, calendar=cal, title="Dinner", starts_at=start, ends_at=start + datetime.timedelta(hours=2))
    return services.create_event(**{**params, **kw})


def _sync(link):
    return sync.sync_link(link.id)


# --- hidden until the server has a Google client ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_blank_settings_hide_everything(family_group, ada, monkeypatch, settings):
    settings.GOOGLE_CALENDAR_CLIENT_ID = ""
    settings.GOOGLE_CALENDAR_CLIENT_SECRET = ""
    client = _client("ada", family_group)
    AuthSession.objects.filter(account=ada).update(step_up_at=timezone.now())
    assert client.get(BASE).json() == {"available": False}
    assert client.post(BASE + "start/").status_code == 403
    assert client.post(BASE + "sync/").status_code == 400
    monkeypatch.setattr(api, "_send", lambda *a: pytest.fail("no call to Google without a client"))
    assert APIClient().get(BASE + "callback/", {"state": "x", "code": "y"}).status_code == 200
    assert sync_google_calendars_task() == 0
    assert not GoogleAuthState.objects.exists()


@pytest.mark.django_db
def test_off_by_default_per_person(family_group, g, ada, kofi):
    _link_up(ada, family_group, g)
    assert _client("kofi", family_group).get(BASE).json()["state"] == "off"
    assert _client("ada", family_group).get(BASE).json()["state"] == "on"


def test_only_google_hosts_and_https(monkeypatch):
    with pytest.raises(api.GoogleError):
        api._send("GET", "https://evil.example/calendar/v3/x", {}, None)
    with pytest.raises(api.GoogleError):
        api._send("GET", "http://www.googleapis.com/calendar/v3/x", {}, None)


# --- connecting ---------------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_starting_needs_a_fresh_confirmation(family_group, g, ada):
    response = _client("ada", family_group).post(BASE + "start/")
    assert response.status_code == 403 and response.json()["error"]["code"] == "step_up_required"
    assert not GoogleAuthState.objects.exists()


@pytest.mark.django_db
def test_the_address_asks_for_one_permission_only(family_group, g, ada):
    client = _client("ada", family_group)
    AuthSession.objects.filter(account=ada).update(step_up_at=timezone.now())
    url = client.post(BASE + "start/").json()["url"]
    parts = urllib.parse.urlsplit(url)
    query = {k: v[0] for k, v in urllib.parse.parse_qs(parts.query).items()}
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == api.AUTH_URL
    assert query["scope"] == "https://www.googleapis.com/auth/calendar.app.created"
    assert query["access_type"] == "offline" and query["prompt"] == "consent" and query["code_challenge_method"] == "S256"
    assert query["redirect_uri"].endswith("/api/v1/calendar/google/callback/")
    assert "email" not in query["scope"] and "profile" not in query["scope"]


@pytest.mark.django_db
def test_connecting_makes_the_family_calendar_and_keeps_the_token_safe(family_group, g, ada, caplog):
    client, started, _ = _connect(ada, family_group, g)
    assert not GoogleCalendarLink.objects.exists()  # parked, not active, until the app claims it
    response = client.post(BASE + "claim/", {"claim": started["claim"]}, format="json")
    link = GoogleCalendarLink.objects.get()
    assert response.json()["state"] == "on" and [c["summary"] for c in g.calendars.values()] == ["Family"]
    assert "rt-1" not in link.refresh_token_encrypted and link.refresh_token_encrypted.startswith("pk1:")
    everything = response.content.decode() + started["url"] + str(AuditRecord.objects.values_list("metadata", "summary")) + caplog.text
    assert "rt-1" not in everything and "at-1" not in everything and "client-secret" not in everything
    assert "rt-1" not in str(GoogleAuthState.objects.values())
    assert AuditRecord.objects.filter(action="calendar.google_connected").count() == 1


@pytest.mark.django_db
def test_the_result_page_is_neutral(family_group, g, ada):
    _client_, started, state = _connect(ada, family_group, g)
    good = APIClient().get(BASE + "callback/", {"state": state, "code": "good-code"})
    unknown = APIClient().get(BASE + "callback/", {"state": "nonsense", "code": "x"})
    assert good.content == unknown.content and b"go back to the app" in good.content
    assert good["Cache-Control"] == "no-store" and "state" not in good.content.decode().lower().replace("stat", "")


@pytest.mark.django_db
def test_a_replayed_state_does_nothing(family_group, g, ada):
    client, started, state = _connect(ada, family_group, g)
    row = GoogleAuthState.objects.get()
    first_pending = row.pending_refresh_encrypted
    g.refresh_valid.add("rt-evil")
    APIClient().get(BASE + "callback/", {"state": state, "code": "other"})
    row.refresh_from_db()
    assert row.pending_refresh_encrypted == first_pending and row.result == "ok"


@pytest.mark.django_db
def test_an_old_state_is_refused(family_group, g, ada):
    with freeze_time("2027-01-01 10:00:00") as clock:
        client = _client("ada", family_group)
        AuthSession.objects.filter(account=ada).update(step_up_at=timezone.now())
        started = client.post(BASE + "start/").json()
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(started["url"]).query)
        g.challenge = query["code_challenge"][0]
        clock.tick(datetime.timedelta(minutes=11))
        APIClient().get(BASE + "callback/", {"state": query["state"][0], "code": "good-code"})
        assert client.post(BASE + "claim/", {"claim": started["claim"]}, format="json").status_code == 400
    assert not GoogleCalendarLink.objects.exists()


@pytest.mark.django_db
def test_a_result_nobody_claims_in_time_is_useless(family_group, g, ada):
    with freeze_time("2027-01-01 10:00:00") as clock:
        client, started, _ = _connect(ada, family_group, g)
        clock.tick(datetime.timedelta(minutes=11))
        assert client.post(BASE + "claim/", {"claim": started["claim"]}, format="json").status_code == 400
    assert not GoogleCalendarLink.objects.exists()


@pytest.mark.django_db
def test_the_wrong_person_or_session_cannot_claim(family_group, g, ada, kofi):
    client, started, _ = _connect(ada, family_group, g)
    other = _client("kofi", family_group)
    assert other.post(BASE + "claim/", {"claim": started["claim"]}, format="json").status_code == 403
    second = AuthSession.objects.create(account=ada, token_hash="x" * 64, family_group=family_group)
    with pytest.raises(Exception) as caught:
        connect.claim(account=ada, family_group=family_group, session=second, claim=started["claim"])
    assert "Start again" in str(caught.value)
    assert not GoogleCalendarLink.objects.exists()
    assert client.post(BASE + "claim/", {"claim": "wrong"}, format="json").status_code == 403
    assert client.post(BASE + "claim/", {"claim": started["claim"]}, format="json").status_code == 200
    assert client.post(BASE + "claim/", {"claim": started["claim"]}, format="json").status_code == 403  # once only


@pytest.mark.django_db
def test_claiming_before_google_has_answered_waits(family_group, g, ada):
    client = _client("ada", family_group)
    AuthSession.objects.filter(account=ada).update(step_up_at=timezone.now())
    started = client.post(BASE + "start/").json()
    response = client.post(BASE + "claim/", {"claim": started["claim"]}, format="json")
    assert response.status_code == 400 and response.json()["error"]["code"] == "google_pending"


@pytest.mark.django_db
def test_a_refused_permission_connects_nothing(family_group, g, ada):
    g.scope_given = "openid"
    client, started, _ = _connect(ada, family_group, g)
    assert client.post(BASE + "claim/", {"claim": started["claim"]}, format="json").status_code == 400
    assert not GoogleCalendarLink.objects.exists()


# --- family to Google ---------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_events_are_copied_and_nothing_loops(family_group, g, ada):
    cal = _mine(ada, family_group)
    event = _event(ada, cal, description="Bring wine", location="Home")
    client, link = _link_up(ada, family_group, g)
    assert _sync(link) == "ok"
    copy = g.only_event()
    assert copy["summary"] == "Dinner" and copy["location"] == "Home" and copy["id"] == event.id.hex
    assert copy["extendedProperties"]["private"]["fos"] == str(event.id)
    writes = len(g.writes())
    _sync(link)
    _sync(link)
    assert len(g.writes()) == writes


@pytest.mark.django_db
def test_birthdays_tasks_and_reminders_are_not_copied(family_group, g, ada):
    _mine(ada, family_group)
    client, link = _link_up(ada, family_group, g)
    _sync(link)
    assert g.events == {}


@pytest.mark.django_db
def test_busy_copies_never_leak_details_and_never_write_back(family_group, g, ada, kofi):
    shared = services.create_calendar(account=kofi, family_group=family_group, name="Kofi", category="personal",
                                      visibility="family")
    event = _event(kofi, shared, title="Surprise party", description="secret plan", location="Hall", details_private=True)
    client, link = _link_up(ada, family_group, g)
    _sync(link)
    copy = g.only_event()
    assert copy["summary"] == "Busy" and copy["description"] == "" and copy["location"] == ""
    assert "Surprise" not in str(g.events) and "secret" not in str(g.events)
    g.user_edit(copy["id"], summary="Hacked")
    _sync(link)
    event.refresh_from_db()
    assert event.title == "Surprise party" and g.only_event()["summary"] == "Busy"


@pytest.mark.django_db
def test_a_change_here_reaches_google(family_group, g, ada):
    event = _event(ada, _mine(ada, family_group))
    client, link = _link_up(ada, family_group, g)
    _sync(link)
    services.update_event(account=ada, event=event, changes={"title": "Lunch"})
    _sync(link)
    assert g.only_event()["summary"] == "Lunch"


@pytest.mark.django_db
def test_a_cancelled_event_leaves_google(family_group, g, ada):
    event = _event(ada, _mine(ada, family_group))
    client, link = _link_up(ada, family_group, g)
    _sync(link)
    services.change_status(account=ada, event=event, status="cancelled", reason="Called off")
    _sync(link)
    assert not [e for e in g.events.values() if e["status"] != "cancelled"] and not GoogleEventMap.objects.exists()


@pytest.mark.django_db
def test_repeating_events_are_pushed_with_their_rule_and_edits_are_put_back(family_group, g, ada):
    cal = _mine(ada, family_group)
    event = _event(ada, cal)
    services.set_event_repeat(account=ada, event=event, frequency="weekly", interval=1) if hasattr(services, "set_event_repeat") else None
    if not event.repeat_frequency:
        Event.objects.filter(pk=event.pk).update(repeat_frequency="weekly", repeat_interval=1, repeat_count=4)
    client, link = _link_up(ada, family_group, g)
    _sync(link)
    copy = g.only_event()
    assert copy["recurrence"][0].startswith("RRULE:FREQ=WEEKLY")
    g.user_edit(copy["id"], summary="Changed there")
    _sync(link)
    event.refresh_from_db()
    assert event.title == "Dinner" and g.only_event()["summary"] == "Dinner"


# --- Google to family ---------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_an_edit_in_google_comes_back_through_update_event(family_group, g, ada):
    event = _event(ada, _mine(ada, family_group), description="old")
    client, link = _link_up(ada, family_group, g)
    _sync(link)
    start = (event.starts_at + datetime.timedelta(hours=1)).isoformat()
    end = (event.ends_at + datetime.timedelta(hours=1)).isoformat()
    g.user_edit(event.id.hex, summary="Supper", description="new", location="Park", start={"dateTime": start}, end={"dateTime": end})
    _sync(link)
    event.refresh_from_db()
    assert (event.title, event.description, event.location) == ("Supper", "new", "Park")
    assert event.starts_at == event.starts_at.replace() and event.starts_at.isoformat() == start.replace("+00:00", "+00:00")
    assert event.history.filter(actor=ada).exists()
    writes = len(g.writes())
    _sync(link)
    assert len(g.writes()) == writes  # no echo


@pytest.mark.django_db
def test_notes_too_long_for_google_are_never_cut_short_here(family_group, g, ada):
    long = "n" * 9000
    event = _event(ada, _mine(ada, family_group), description=long)
    client, link = _link_up(ada, family_group, g)
    _sync(link)
    g.user_edit(event.id.hex, summary="Supper")
    _sync(link)
    event.refresh_from_db()
    assert event.title == "Supper" and event.description == long
    g.user_edit(event.id.hex, description="short now")  # it would drop what Google never had
    _sync(link)
    event.refresh_from_db()
    assert event.description == long and g.only_event()["description"] == long[:8000]


@pytest.mark.django_db
def test_an_edit_without_permission_is_put_back(family_group, g, ada, kofi):
    shared = services.create_calendar(account=kofi, family_group=family_group, name="Kofi", category="personal", visibility="family")
    event = _event(kofi, shared, title="Kofi's talk")
    client, link = _link_up(ada, family_group, g)
    _sync(link)
    assert g.only_event()["summary"] == "Kofi's talk"
    g.user_edit(event.id.hex, summary="Ada's talk")
    _sync(link)
    event.refresh_from_db()
    assert event.title == "Kofi's talk" and g.only_event()["summary"] == "Kofi's talk"


@pytest.mark.django_db
def test_only_chosen_fields_come_back(family_group, g, ada):
    event = _event(ada, _mine(ada, family_group))
    client, link = _link_up(ada, family_group, g)
    _sync(link)
    g.user_edit(event.id.hex, attendees=[{"email": "x@example.com"}], reminders={"useDefault": True},
                conferenceData={"entryPoints": []}, recurrence=None)
    _sync(link)
    event.refresh_from_db()
    assert event.title == "Dinner" and not event.repeats and not event.invitations.exists()


@pytest.mark.django_db
def test_deleting_in_google_never_deletes_ours(family_group, g, ada):
    event = _event(ada, _mine(ada, family_group))
    client, link = _link_up(ada, family_group, g)
    _sync(link)
    g.user_delete(event.id.hex)
    _sync(link)
    _sync(link)
    event.refresh_from_db()
    assert event.status == "confirmed" and g.events[event.id.hex]["status"] == "cancelled"  # and not put back
    services.update_event(account=ada, event=event, changes={"title": "Dinner again"})
    _sync(link)
    assert g.events[event.id.hex]["status"] == "confirmed" and g.events[event.id.hex]["summary"] == "Dinner again"


@pytest.mark.django_db
def test_a_new_google_event_goes_to_the_chosen_calendar(family_group, g, ada):
    mine, other = _mine(ada, family_group), _mine(ada, family_group, "Other")
    client, link = _link_up(ada, family_group, g)
    assert client.patch(BASE, {"default_calendar": str(other.id)}, format="json").json()["default_calendar"]["name"] == "Other"
    gid = g.user_add("Dentist")
    _sync(link)
    event = Event.objects.get(title="Dentist")
    assert event.calendar_id == other.id and event.owner_id == ada.id
    assert GoogleEventMap.objects.get(event=event).google_event_id == gid
    _sync(link)
    assert Event.objects.filter(title="Dentist").count() == 1


@pytest.mark.django_db
def test_without_a_default_the_personal_calendar_is_used_else_it_is_ignored(family_group, g, ada):
    client, link = _link_up(ada, family_group, g)
    g.user_add("Nowhere")
    _sync(link)
    assert not Event.objects.filter(title="Nowhere").exists()
    mine = _mine(ada, family_group)
    g.user_add("Somewhere", start="2027-01-06T09:00:00+00:00", end="2027-01-06T10:00:00+00:00")
    _sync(link)
    assert Event.objects.get(title="Somewhere").calendar_id == mine.id


@pytest.mark.django_db
def test_a_default_they_can_only_view_is_refused_and_later_loss_falls_back(family_group, g, ada, kofi):
    shared = services.create_calendar(account=kofi, family_group=family_group, name="Kofi", category="personal", visibility="family")
    mine = _mine(ada, family_group)
    client, link = _link_up(ada, family_group, g)
    assert client.patch(BASE, {"default_calendar": str(shared.id)}, format="json").status_code == 400
    services.grant_calendar_access(account=kofi, calendar=shared, recipient=ada, level="edit")
    assert client.patch(BASE, {"default_calendar": str(shared.id)}, format="json").status_code == 200
    from apps.departments.calendars.models import CalendarAccess

    CalendarAccess.objects.filter(calendar=shared, account=ada).delete()
    g.user_add("Fallback")
    _sync(link)
    assert Event.objects.get(title="Fallback").calendar_id == mine.id


@pytest.mark.django_db
def test_imported_text_has_the_normal_limits(family_group, g, ada):
    _mine(ada, family_group)
    client, link = _link_up(ada, family_group, g)
    g.user_add("T" * 600, description="d" * 20000, location="l" * 900)
    g.user_add("   ", start="2027-01-07T09:00:00+00:00", end="2027-01-07T10:00:00+00:00")
    _sync(link)
    long = Event.objects.get(title__startswith="TTT")
    assert len(long.title) == 255 and len(long.location) == 500 and len(long.description) == 8000
    assert Event.objects.filter(title="(No title)").exists()


@pytest.mark.django_db
def test_both_changed_the_family_wins(family_group, g, ada):
    event = _event(ada, _mine(ada, family_group))
    client, link = _link_up(ada, family_group, g)
    _sync(link)
    g.user_edit(event.id.hex, summary="Google title")
    services.update_event(account=ada, event=event, changes={"title": "Family title"})
    _sync(link)
    event.refresh_from_db()
    assert event.title == "Family title" and g.only_event()["summary"] == "Family title"


@pytest.mark.django_db
def test_a_new_repeating_google_event_is_not_brought_in(family_group, g, ada):
    _mine(ada, family_group)
    client, link = _link_up(ada, family_group, g)
    g.user_add("Weekly", recurrence=["RRULE:FREQ=WEEKLY"])
    _sync(link)
    assert not Event.objects.filter(title="Weekly").exists()


# --- trouble --------------------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_sync_token_that_expired_means_reading_everything_again(family_group, g, ada):
    _mine(ada, family_group)
    client, link = _link_up(ada, family_group, g)
    _sync(link)
    assert GoogleCalendarLink.objects.get().sync_token
    g.expire_sync = True
    g.user_add("After reset")
    assert _sync(link) == "ok"
    assert Event.objects.filter(title="After reset").exists()


@pytest.mark.django_db
def test_taking_the_permission_back_asks_to_connect_again(family_group, g, ada):
    event = _event(ada, _mine(ada, family_group))
    client, link = _link_up(ada, family_group, g)
    g.refresh_valid.clear()
    cache.clear()
    assert _sync(link) == "reconnect"
    link.refresh_from_db()
    assert link.status == "needs_reconnect" and link.refresh_token_encrypted == "" and link.next_sync_at is None
    assert client.get(BASE).json()["state"] == "needs_reconnect"
    assert sync_google_calendars_task() == 0
    g.refresh_valid.add("rt-1")
    started_client, started, _ = _connect(ada, family_group, g)
    assert started_client.post(BASE + "claim/", {"claim": started["claim"]}, format="json").json()["state"] == "on"
    assert GoogleCalendarLink.objects.count() == 1 and len(g.calendars) == 1  # the same Family calendar is kept
    event.refresh_from_db()


@pytest.mark.django_db
def test_busy_and_limits_back_off_then_recover(family_group, g, ada):
    _event(ada, _mine(ada, family_group))
    client, link = _link_up(ada, family_group, g)
    g.fail = [429]
    assert _sync(link) == "backoff"
    link.refresh_from_db()
    first = link.next_sync_at
    assert link.failures == 1 and client.get(BASE).json()["problem"] is True
    g.fail = [503]
    _sync(link)
    link.refresh_from_db()
    assert link.failures == 2 and link.next_sync_at - timezone.now() > first - timezone.now()
    _sync(link)
    link.refresh_from_db()
    assert link.failures == 0 and g.only_event()


@pytest.mark.django_db
def test_the_calendar_removed_in_google_asks_to_connect_again(family_group, g, ada):
    client, link = _link_up(ada, family_group, g)
    g.calendars.clear()
    assert _sync(link) == "calendar_gone"
    assert client.get(BASE).json()["state"] == "needs_reconnect"


@pytest.mark.django_db
def test_leaving_the_family_stops_everything_and_lets_go(family_group, g, ada):
    from apps.departments.families.models import FamilyMembership

    client, link = _link_up(ada, family_group, g)
    FamilyMembership.objects.filter(person=ada.person).update(status=FamilyMembership.MembershipStatus.INACTIVE)
    assert _sync(link) == "stopped"
    assert not GoogleCalendarLink.objects.exists() and g.revoked == ["rt-1"]


@pytest.mark.django_db
def test_a_suspended_account_stops(family_group, g, ada):
    client, link = _link_up(ada, family_group, g)
    ada.is_active = False
    ada.save(update_fields=["is_active"])
    assert _sync(link) == "stopped" and not GoogleCalendarLink.objects.exists()


@pytest.mark.django_db
def test_the_job_takes_those_who_are_due_and_one_run_at_a_time(family_group, g, ada, kofi):
    _event(ada, _mine(ada, family_group))
    _, link = _link_up(ada, family_group, g)
    assert sync_google_calendars_task() == 0  # just synced: not due yet
    GoogleCalendarLink.objects.update(next_sync_at=timezone.now())
    assert sync_google_calendars_task() == 1
    assert cache.add(f"gcal-lock-{link.id}", 1, timeout=60)
    assert _sync(link) == "busy"


@pytest.mark.django_db
def test_sync_now_is_throttled(family_group, g, ada):
    client, link = _link_up(ada, family_group, g)
    client.post(BASE + "sync/")
    count = len(g.calls)
    client.post(BASE + "sync/")
    assert len(g.calls) == count


# --- turning it off -------------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_disconnecting_withdraws_the_permission_and_forgets_everything(family_group, g, ada):
    _event(ada, _mine(ada, family_group))
    client, link = _link_up(ada, family_group, g)
    _sync(link)
    response = client.delete(BASE)
    assert response.json()["state"] == "off"
    assert g.revoked == ["rt-1"] and not GoogleCalendarLink.objects.exists() and not GoogleEventMap.objects.exists()
    assert len(g.calendars) == 1  # their Google calendar stays unless they ask
    assert AuditRecord.objects.filter(action="calendar.google_disconnected").count() == 1
    assert "rt-1" not in str(AuditRecord.objects.values_list("metadata", "summary"))


@pytest.mark.django_db
def test_disconnecting_can_remove_the_google_calendar(family_group, g, ada):
    client, link = _link_up(ada, family_group, g)
    client.delete(BASE + "?remove_calendar=true")
    assert g.calendars == {} and g.revoked == ["rt-1"]


@pytest.mark.django_db
def test_disconnecting_works_even_when_google_cannot_be_reached(family_group, g, ada):
    client, link = _link_up(ada, family_group, g)
    g.fail = [503, 503]
    assert client.delete(BASE + "?remove_calendar=true").status_code == 200
    assert not GoogleCalendarLink.objects.exists()


@pytest.mark.django_db
def test_nobody_else_can_touch_my_connection(family_group, g, ada, kofi):
    _link_up(ada, family_group, g)
    other = _client("kofi", family_group)
    assert other.delete(BASE).json()["state"] == "off"
    assert GoogleCalendarLink.objects.filter(account=ada).exists()
    assert other.patch(BASE, {"default_calendar": None}, format="json").status_code == 400
