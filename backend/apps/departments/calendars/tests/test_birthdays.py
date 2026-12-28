"""The Birthdays calendar: day and month only, never the year or the age, anyone can opt out."""
import datetime
import re

import pytest
from rest_framework.test import APIClient

from apps.departments.families.models import FamilyMembership
from apps.platform.identity.models import Person, UserAccount

PASSWORD = "CorrectHorseBattery1!"
RANGE = "from=2027-01-01T00:00:00Z&to=2028-01-01T00:00:00Z"


def _member(family_group, username, born, **extra):
    person = Person.objects.create(legal_name=username.title(), date_of_birth=born, **extra)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    if born is None:
        return person  # no birth date recorded, so no account either
    return UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)


def _client(account, family_group):
    client = APIClient(SERVER_NAME="localhost")
    client.force_authenticate(account)
    client.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return client


def _birthdays(client, query=RANGE):
    cals = client.get("/api/v1/calendar/calendars/").json()
    cal = next(c for c in cals if c["name"] == "Birthdays")
    events = client.get(f"/api/v1/calendar/events/?{query}").json()
    return cal, [e for e in events if e["calendar_id"] == cal["id"]]


@pytest.mark.django_db
def test_every_living_member_with_a_birthday_is_on_it_by_day_and_month_only(family_group):
    ama = _member(family_group, "ama", datetime.date(1984, 3, 9))
    _member(family_group, "kofi", datetime.date(2015, 12, 25))
    _member(family_group, "esi", None)
    _member(family_group, "yaa", datetime.date(1950, 5, 5), is_deceased=True)
    cal, events = _birthdays(_client(ama, family_group))
    assert cal["my_access"] == "view" and cal["read_only"] is True
    assert sorted(e["title"] for e in events) == ["Ama's birthday", "Kofi's birthday"]
    mine = next(e for e in events if e["title"] == "Ama's birthday")
    assert mine["starts_at"].startswith("2027-03-09") and mine["all_day"] is True
    assert mine["my_edit"] is None and mine["reminder_minutes"] == []
    # Without the ids: a random one can hold "1950" by chance (it did, 27 Dec 2026).
    blob = re.sub(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", "", str(cal) + str(events))
    for year in ("1984", "2015", "1950"):
        assert year not in blob
    assert "age" not in {k for e in events for k in e}


@pytest.mark.django_db
def test_a_member_can_keep_theirs_off_and_back_on(family_group):
    ama = _member(family_group, "ama", datetime.date(1984, 3, 9))
    kofi = _member(family_group, "kofi", datetime.date(1990, 4, 4))
    c = _client(kofi, family_group)
    assert c.post("/api/v1/families/actions/profile-update/", {"birthday_on_calendar": False}, format="json").json()["birthday_on_calendar"] is False
    _, events = _birthdays(_client(ama, family_group))
    assert [e["title"] for e in events] == ["Ama's birthday"]
    c.post("/api/v1/families/actions/profile-update/", {"birthday_on_calendar": True}, format="json")
    _, events = _birthdays(_client(ama, family_group))
    assert len(events) == 2


@pytest.mark.django_db
def test_29_february_falls_on_the_28th_in_other_years(family_group):
    ama = _member(family_group, "ama", datetime.date(2000, 2, 29))
    c = _client(ama, family_group)
    _, events = _birthdays(c)
    assert events[0]["starts_at"].startswith("2027-02-28")
    _, leap = _birthdays(c, "from=2028-01-01T00:00:00Z&to=2029-01-01T00:00:00Z")
    assert leap[0]["starts_at"].startswith("2028-02-29")


@pytest.mark.django_db
def test_another_family_and_non_members_do_not_see_it(family_group, other_family):
    _member(family_group, "ama", datetime.date(1984, 3, 9))
    outsider = _member(other_family, "zed", datetime.date(1970, 1, 2))
    _, events = _birthdays(_client(outsider, other_family))
    assert [e["title"] for e in events] == ["Zed's birthday"]
    stranger = _member(other_family, "stranger", datetime.date(1970, 1, 3))
    r = _client(stranger, family_group).get(f"/api/v1/calendar/events/?{RANGE}")
    assert r.status_code == 403 or r.json() == []


@pytest.mark.django_db
def test_one_birthday_opens_and_has_no_invitations_or_editing(family_group):
    ama = _member(family_group, "ama", datetime.date(1984, 3, 9))
    c = _client(ama, family_group)
    _, events = _birthdays(c)
    one = c.get(f"/api/v1/calendar/events/{events[0]['id']}/")
    assert one.status_code == 200 and one.json()["title"] == "Ama's birthday"
    assert c.get(f"/api/v1/calendar/events/{events[0]['id']}/invitations/").json() == []
    assert c.patch(f"/api/v1/calendar/events/{events[0]['id']}/", {"title": "x"}, format="json").status_code in (403, 404)


@pytest.mark.django_db
def test_only_the_birthdays_calendar_can_be_asked_for(family_group):
    ama = _member(family_group, "ama", datetime.date(1984, 3, 9))
    c = _client(ama, family_group)
    cal, _ = _birthdays(c)
    ids = c.get(f"/api/v1/calendar/events/?{RANGE}&calendars={cal['id']}").json()
    assert [e["title"] for e in ids] == ["Ama's birthday"]


@pytest.mark.django_db
def test_the_switch_endpoint_reads_and_changes_only_your_own(family_group):
    ama = _member(family_group, "ama", datetime.date(1984, 3, 9))
    kofi = _member(family_group, "kofi", datetime.date(1990, 4, 4))
    c = _client(ama, family_group)
    assert c.get("/api/v1/families/me/birthday/").json() == {"on": True, "has_birthday": True}
    assert c.patch("/api/v1/families/me/birthday/", {"on": False}, format="json").json()["on"] is False
    assert _client(kofi, family_group).get("/api/v1/families/me/birthday/").json()["on"] is True
