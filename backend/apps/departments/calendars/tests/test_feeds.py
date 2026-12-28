"""Private calendar links: who sees what, stopping, escaping, repeats, zones and the guests' files."""

import datetime
import re

import pytest
from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient

from apps.departments.calendars import feed_build, feeds, ics, services
from apps.departments.calendars.feed_models import CalendarFeed
from apps.departments.calendars.models import Event, EventOccurrence
from apps.departments.calendars.tests.test_calendars import _client, _member

UTC = datetime.timezone.utc
FEED = "/api/v1/calendar/feeds/"


def _base():
    return (timezone.now() + datetime.timedelta(days=10)).replace(hour=10, minute=0, second=0, microsecond=0)


# --- a small strict reader, so the output is checked as a calendar and not as text -------------------------------------


def parse(body: str) -> list[dict]:
    """Components as {"name", "props": [(name, params, value)], "children": [...]}; fails on anything malformed."""
    assert body.endswith("\r\n") and "\n" not in body.replace("\r\n", "")
    raw = body[:-2].split("\r\n")
    for line in raw:
        assert len(line.encode()) <= 75, line
    lines: list[str] = []
    for line in raw:
        if line.startswith(" "):
            lines[-1] += line[1:]
        else:
            lines.append(line)
    stack = [{"name": "ROOT", "props": [], "children": []}]
    for line in lines:
        m = re.match(r"^([A-Z][A-Z0-9-]*)((?:;[A-Z-]+=[^:;]+)*):(.*)$", line)
        assert m, line
        name, params, value = m.group(1), dict(p.split("=", 1) for p in m.group(2).split(";")[1:]), m.group(3)
        if name == "BEGIN":
            comp = {"name": value, "props": [], "children": []}
            stack[-1]["children"].append(comp)
            stack.append(comp)
        elif name == "END":
            assert stack[-1]["name"] == value, line
            stack.pop()
        else:
            stack[-1]["props"].append((name, params, value))
    assert len(stack) == 1
    return stack[0]["children"]


def prop(comp, name, default=None):
    return next((v for n, _p, v in comp["props"] if n == name), default)


def props(comp, name):
    return [(p, v) for n, p, v in comp["props"] if n == name]


def events_of(body, birthdays=False):
    (cal,) = parse(body)
    assert cal["name"] == "VCALENDAR" and prop(cal, "VERSION") == "2.0"
    found = [c for c in cal["children"] if c["name"] == "VEVENT"]
    return cal, [c for c in found if birthdays or prop(c, "CATEGORIES") != "Birthday"]


# --- helpers ---------------------------------------------------------------------------------------------------------------


@pytest.fixture
def ada(family_group):
    return _member("ada", family_group)


@pytest.fixture
def kofi(family_group):
    return _member("kofi", family_group)


def _make(account, family_group, **data):
    client = _client(account.username, family_group)
    from apps.platform.authn.models import AuthSession

    AuthSession.objects.filter(account=account).update(step_up_at=timezone.now())
    response = client.post(FEED, {"name": "My Google Calendar", **data}, format="json")
    assert response.status_code == 201, response.content
    return client, response.json()


def _secret(url):
    return re.search(r"/feed/([^/]+)\.ics$", url).group(1)


def _fetch(secret, **extra):
    return APIClient().get(f"/api/v1/calendar/feed/{secret}.ics", **extra)


def _personal(account, family_group, name="Mine"):
    return services.create_calendar(account=account, family_group=family_group, name=name, category="personal")


def _event(account, cal, **kw):
    start = kw.pop("starts_at", _base())
    params = dict(account=account, calendar=cal, title="Dinner", starts_at=start, ends_at=start + datetime.timedelta(hours=2))
    params.update(kw)
    return services.create_event(**params)


# --- the link itself -------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_link_needs_a_fresh_confirmation(family_group, ada):
    client = _client("ada", family_group)
    response = client.post(FEED, {"name": "Phone"}, format="json")
    assert response.status_code == 403 and response.json()["error"]["code"] == "step_up_required"
    assert not CalendarFeed.objects.exists()


@pytest.mark.django_db
def test_only_a_hash_is_kept_and_the_secret_is_shown_once(family_group, ada):
    client, made = _make(ada, family_group)
    secret = _secret(made["url"])
    assert made["webcal_url"].startswith("webcal://") and secret not in str(client.get(FEED).json())
    row = CalendarFeed.objects.get()
    assert secret not in (row.secret_hash, row.name) and len(row.secret_hash) == 64
    assert _fetch(secret).status_code == 200


@pytest.mark.django_db
def test_headers_keep_it_private(family_group, ada):
    _, made = _make(ada, family_group)
    response = _fetch(_secret(made["url"]))
    assert response["Content-Type"].startswith("text/calendar")
    assert response["Cache-Control"] == "no-store" and "noindex" in response["X-Robots-Tag"]
    assert response["Referrer-Policy"] == "no-referrer"
    again = _fetch(_secret(made["url"]), HTTP_IF_NONE_MATCH=response["ETag"])
    assert again.status_code == 304


@pytest.mark.django_db
def test_wrong_and_stopped_secrets_get_the_same_answer(family_group, ada):
    client, made = _make(ada, family_group)
    wrong = _fetch("x" * 43)
    assert wrong.status_code == 404
    feed_id = made["id"]
    assert client.delete(f"{FEED}{feed_id}/").status_code == 204
    stopped = _fetch(_secret(made["url"]))
    assert (stopped.status_code, stopped.content, stopped["Content-Type"]) == (wrong.status_code, wrong.content, wrong["Content-Type"])
    assert client.get(FEED).json() == []


@pytest.mark.django_db
def test_a_new_address_stops_the_old_one(family_group, ada):
    client, made = _make(ada, family_group)
    new = client.post(f"{FEED}{made['id']}/renew/").json()
    assert _fetch(_secret(made["url"])).status_code == 404
    assert _fetch(_secret(new["url"])).status_code == 200
    assert client.patch(f"{FEED}{made['id']}/", {"name": "Samsung"}, format="json").json()["name"] == "Samsung"


@pytest.mark.django_db
def test_nobody_else_can_change_or_stop_a_link(family_group, ada, kofi):
    _, made = _make(ada, family_group)
    other = _client("kofi", family_group)
    assert other.delete(f"{FEED}{made['id']}/").status_code in (403, 404)
    assert other.patch(f"{FEED}{made['id']}/", {"name": "x"}, format="json").status_code in (403, 404)
    assert other.get(FEED).json() == []
    assert _fetch(_secret(made["url"])).status_code == 200


@pytest.mark.django_db
def test_a_suspended_person_or_account_stops_the_link(family_group, ada):
    from apps.departments.families.models import FamilyMembership

    _, made = _make(ada, family_group)
    secret = _secret(made["url"])
    membership = FamilyMembership.objects.get(person=ada.person, family_group=family_group)
    membership.status = FamilyMembership.MembershipStatus.SUSPENDED
    membership.save()
    assert _fetch(secret).status_code == 404
    membership.status = FamilyMembership.MembershipStatus.ACTIVE
    membership.save()
    assert _fetch(secret).status_code == 200
    ada.is_active = False
    ada.save()
    assert _fetch(secret).status_code == 404


@pytest.mark.django_db
def test_too_many_wrong_tries_slow_a_caller_down(family_group, ada):
    from django.core.cache import cache

    cache.clear()
    for _ in range(feeds.MISSES_PER_QUARTER_HOUR):
        assert _fetch("y" * 43).status_code == 404
    assert _fetch("y" * 43).status_code == 429


@pytest.mark.django_db
def test_the_secret_is_scrubbed_from_log_lines():
    from apps.departments.ops.logging import redact

    secret = "A" * 43
    assert secret not in redact(f"GET /api/v1/calendar/feed/{secret}.ics 404 3ms")
    assert secret not in redact(f"Not Found: /api/v1/calendar/feed/{secret}.ics")


# --- what it shows ---------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_only_my_own_events_and_never_someone_elses(family_group, ada, kofi):
    mine, theirs = _personal(ada, family_group), _personal(kofi, family_group, "Kofi")
    _event(ada, mine, title="Ada's dentist")
    _event(kofi, theirs, title="Kofi's secret plan")
    _, made = _make(ada, family_group)
    body = _fetch(_secret(made["url"])).content.decode()
    assert "Ada's dentist" in body and "secret plan" not in body


@pytest.mark.django_db
def test_private_details_leave_as_busy_even_for_the_organiser(family_group, ada, kofi):
    cal = _personal(ada, family_group)
    _event(ada, cal, title="Surprise party", description="Bring cake", location="Her house", details_private=True)
    _, made = _make(ada, family_group)
    body = _fetch(_secret(made["url"])).content.decode()
    assert "Surprise" not in body and "cake" not in body and "Her house" not in body and "SUMMARY:Busy" in body


@pytest.mark.django_db
def test_busy_only_link_hides_everything(family_group, ada):
    cal = _personal(ada, family_group)
    _event(ada, cal, title="Counselling", description="private words", location="Clinic")
    _, made = _make(ada, family_group, details="busy", include_tasks=True, include_reminders=True)
    body = _fetch(_secret(made["url"])).content.decode()
    assert "Counselling" not in body and "Clinic" not in body and "private words" not in body
    assert "VALARM" not in body and "SUMMARY:Busy" in body


@pytest.mark.django_db
def test_a_calendar_that_is_taken_away_disappears_at_the_next_fetch(family_group, ada, kofi):
    cal = _personal(ada, family_group, "Ada's")
    _event(ada, cal, title="Shared lunch")
    grant = services.grant_calendar_access(account=ada, calendar=cal, recipient=kofi, level="view")
    _, made = _make(kofi, family_group)
    secret = _secret(made["url"])
    assert "Shared lunch" in _fetch(secret).content.decode()
    services.revoke_calendar_access(account=ada, calendar=cal, grant_id=grant.id)
    assert "Shared lunch" not in _fetch(secret).content.decode()


@pytest.mark.django_db
def test_cancelled_events_are_marked_cancelled_with_the_same_uid(family_group, ada):
    cal = _personal(ada, family_group)
    event = _event(ada, cal, title="Picnic")
    _, made = _make(ada, family_group)
    secret = _secret(made["url"])
    _, (before,) = events_of(_fetch(secret).content.decode())
    services.change_status(account=ada, event=event, status="cancelled", reason="Rain")
    _, (after,) = events_of(_fetch(secret).content.decode())
    assert prop(after, "UID") == prop(before, "UID") == f"{event.id}@familyos"
    assert prop(after, "STATUS") == "CANCELLED" and int(prop(after, "SEQUENCE")) > int(prop(before, "SEQUENCE"))


@pytest.mark.django_db
def test_escaping_and_folding(family_group, ada):
    cal = _personal(ada, family_group)
    long = "Café, ünïcode; with \\ slash\nsecond line " + "word " * 60 + "日本語" * 20
    _event(ada, cal, title="A, B; C", description=long, location="Room 1, Floor 2")
    _, made = _make(ada, family_group)
    body = _fetch(_secret(made["url"])).content.decode()
    _, (event,) = events_of(body)  # parse() also checks no line is over 75 octets
    assert prop(event, "SUMMARY") == "A\\, B\\; C" and prop(event, "LOCATION") == "Room 1\\, Floor 2"
    desc = prop(event, "DESCRIPTION")
    assert "\\n" in desc and "\\\\" in desc and "\\;" in desc and "日本語" * 20 in desc


def test_folding_never_splits_a_character():
    line = "DESCRIPTION:" + "é" * 100
    folded = ics.fold(line).split("\r\n")
    assert all(len(p.encode()) <= 75 for p in folded) and "".join(p[1:] if i else p for i, p in enumerate(folded)) == line


@pytest.mark.django_db
def test_all_day_events_use_dates_in_their_own_zone(family_group, ada):
    cal = _personal(ada, family_group)
    day = (timezone.now() + datetime.timedelta(days=12)).date()
    _event(ada, cal, title="Holiday", starts_at=day, ends_at=day + datetime.timedelta(days=1), all_day=True, timezone_name="Pacific/Auckland")
    _, made = _make(ada, family_group)
    _, (event,) = events_of(_fetch(_secret(made["url"])).content.decode())
    start, end = props(event, "DTSTART")[0], props(event, "DTEND")[0]
    assert start[0] == {"VALUE": "DATE"} and start[1] == day.strftime("%Y%m%d")
    assert end[1] == (day + datetime.timedelta(days=2)).strftime("%Y%m%d")


@pytest.mark.django_db
def test_repeating_event_with_a_skipped_and_a_moved_day(family_group, ada):
    from apps.departments.calendars import planning

    cal = _personal(ada, family_group)
    start = (timezone.now() + datetime.timedelta(days=5)).astimezone(datetime.timezone.utc).replace(hour=9, minute=0, second=0, microsecond=0)
    event = _event(ada, cal, title="Piano", starts_at=start, timezone_name="Europe/London")
    planning.set_repeat(account=ada, event=event, frequency="weekly", interval=1, weekdays=[start.weekday()], count=6)
    event.refresh_from_db()
    second = start + datetime.timedelta(days=7)
    third = start + datetime.timedelta(days=14)
    planning.skip_occurrence(account=ada, event=event, original_start=second)
    planning.change_occurrence(account=ada, event=event, original_start=third, starts_at=third + datetime.timedelta(hours=1),
                               ends_at=third + datetime.timedelta(hours=3), title="Piano (moved)")
    _, made = _make(ada, family_group)
    cal_obj, events = events_of(_fetch(_secret(made["url"])).content.decode())
    master = next(e for e in events if prop(e, "RRULE"))
    assert prop(master, "RRULE") == f"FREQ=WEEKLY;WKST=MO;BYDAY={feed_build.WEEKDAYS[start.weekday()]};COUNT=6"
    (exdate,) = props(master, "EXDATE")
    assert exdate[0]["TZID"] == "Europe/London"
    moved = next(e for e in events if prop(e, "RECURRENCE-ID"))
    assert prop(moved, "UID") == prop(master, "UID") and prop(moved, "SUMMARY") == "Piano (moved)"
    assert any(c["name"] == "VTIMEZONE" and prop(c, "TZID") == "Europe/London" for c in cal_obj["children"])


@pytest.mark.django_db
def test_reminder_times_become_alarms_only_where_the_app_reminds_me(family_group, ada, kofi):
    cal = _personal(ada, family_group)
    mine = _event(ada, cal, title="Mine")
    Event.objects.filter(id=mine.id).update(reminder_minutes=[60, 0])
    _, made = _make(ada, family_group)
    _, (event,) = events_of(_fetch(_secret(made["url"])).content.decode())
    alarms = [c for c in event["children"] if c["name"] == "VALARM"]
    assert sorted(prop(a, "TRIGGER") for a in alarms) == ["-PT0S", "-PT60M"]


@pytest.mark.django_db
def test_tasks_and_assistant_reminders_only_when_chosen(family_group, ada):
    from apps.departments.tasks.models import Task
    from apps.platform.assistant.models import AssistantReminder

    AssistantReminder.objects.create(account=ada, family_group=family_group, text="Call the bank", remind_at=_base(), minutes=[10])
    Task.objects.create(family_group=family_group, title="Pay rent", created_by=ada, owner_type="personal", owner_person=ada.person,
                        assignee=ada, due_date=_base().date(), status="assigned")
    _, plain = _make(ada, family_group)
    assert "Call the bank" not in _fetch(_secret(plain["url"])).content.decode()
    _, more = _make(ada, family_group, include_tasks=True, include_reminders=True)
    body = _fetch(_secret(more["url"])).content.decode()
    assert "Call the bank" in body and "Task: Pay rent" in body


@pytest.mark.django_db
def test_birthdays_have_a_day_and_month_but_no_year_of_birth(family_group, ada, kofi):
    kofi.person.date_of_birth = datetime.date(1951, _base().month, 15)
    kofi.person.save()
    _, made = _make(ada, family_group)
    body = _fetch(_secret(made["url"])).content.decode()
    _, events = events_of(body, birthdays=True)
    birthday = next(e for e in events if "birthday" in prop(e, "SUMMARY"))
    # Stamps and ids are left out: at 19:51 every stamp holds "1951". The whole date is looked for everywhere.
    said = [line for line in body.splitlines() if not line.startswith(("DTSTAMP", "LAST-MODIFIED", "UID"))]
    assert "1951" not in "\n".join(said) and f"1951{_base().month:02d}15" not in body
    assert prop(birthday, "CATEGORIES") == "Birthday"
    off = _make(ada, family_group, include_birthdays=False)[1]
    assert "birthday" not in _fetch(_secret(off["url"])).content.decode()


# --- the guests' invitations -------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_an_invitation_email_carries_a_calendar_file_and_updates_keep_its_uid(family_group, ada, settings):
    from apps.departments.calendars import planning

    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    cal = _personal(ada, family_group)
    event = _event(ada, cal, title="Naming ceremony", location="Hall")
    planning.invite(account=ada, event=event, guests=[{"name": "Esi", "email": "esi@example.com"}])
    first = mail.outbox[-1]
    ((name, content, kind),) = first.attachments
    assert name == "invitation.ics" and kind == "text/calendar"
    _, (one,) = events_of(content)
    uid = prop(one, "UID")
    assert uid == f"{event.id}@familyos" and "ATTENDEE" not in content and "ORGANIZER" not in content
    services.update_event(account=ada, event=event, changes={"location": "Garden"})
    update = mail.outbox[-1]
    _, (two,) = events_of(update.attachments[0][1])
    assert prop(two, "UID") == uid and prop(two, "LOCATION") == "Garden" and int(prop(two, "SEQUENCE")) > int(prop(one, "SEQUENCE"))
    services.change_status(account=ada, event=event, status="cancelled", reason="Postponed")
    _, (three,) = events_of(mail.outbox[-1].attachments[0][1])
    assert prop(three, "UID") == uid and prop(three, "STATUS") == "CANCELLED" and mail.outbox[-1].subject.startswith("Cancelled")


@pytest.mark.django_db
def test_guests_never_get_the_notes_and_hear_of_a_change_only_once_it_is_approved(family_group, ada, settings):
    from apps.departments.calendars import guest_mail, planning
    from apps.departments.calendars.models import Event

    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    event = _event(ada, _personal(ada, family_group), title="Naming ceremony", location="Hall")
    Event.objects.filter(pk=event.pk).update(description="Do not tell Uncle about the money")
    event.refresh_from_db()
    planning.invite(account=ada, event=event, guests=[{"name": "Esi", "email": "esi@example.com"}])
    sent = mail.outbox[-1]
    assert "Uncle" not in sent.attachments[0][1] and "Uncle" not in sent.body
    before = len(mail.outbox)
    Event.objects.filter(pk=event.pk).update(status="pending")
    event.refresh_from_db()
    assert guest_mail.send_changed(event) == 0 and len(mail.outbox) == before
    services.change_status(account=ada, event=event, status="confirmed")
    assert len(mail.outbox) == before + 1 and mail.outbox[-1].subject.startswith("Updated")
