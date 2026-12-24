"""Audit batch P8: one occurrence shows its own date, the event says what each person may do, the mute state
is visible and reversible, and a repeat can't end before it starts."""

import datetime
from zoneinfo import ZoneInfo

import pytest

from apps.departments.calendars import planning
from apps.platform.common.exceptions import ValidationPlatformError

from .test_calendars_phase2 import _client, _event, ama_cal, people  # noqa: F401  (fixtures)

LONDON = ZoneInfo("Europe/London")


@pytest.mark.django_db
def test_a_later_occurrence_has_its_own_date_and_is_not_the_first(family_group, people, ama_cal):
    first = datetime.datetime(2026, 12, 17, 18, 0, tzinfo=LONDON)
    event = _event(ama_cal, people, first)
    planning.set_repeat(account=people["ama"], event=event, frequency="weekly")
    c = _client("ama", family_group)
    second = (first + datetime.timedelta(days=7)).astimezone(datetime.timezone.utc)
    body = c.get(f"/api/v1/calendar/events/{event.id}/", {"occurrence": second.isoformat()}).json()
    assert body["starts_at"].startswith("2026-12-24")
    assert body["first_occurrence"] is False
    body = c.get(f"/api/v1/calendar/events/{event.id}/", {"occurrence": first.astimezone(datetime.timezone.utc).isoformat()}).json()
    assert body["first_occurrence"] is True
    # Moved occurrences show where they went.
    planning.change_occurrence(account=people["ama"], event=event, original_start=second, starts_at=second + datetime.timedelta(days=1))
    body = c.get(f"/api/v1/calendar/events/{event.id}/", {"occurrence": second.isoformat()}).json()
    assert body["starts_at"].startswith("2026-12-25")


@pytest.mark.django_db
def test_the_owner_may_manage_and_an_invitee_may_only_mute(family_group, people, ama_cal):
    event = _event(ama_cal, people, datetime.datetime(2026, 12, 20, 10, 0, tzinfo=LONDON))
    planning.invite(account=people["ama"], event=event, usernames=["kofi"])
    owner = _client("ama", family_group).get(f"/api/v1/calendar/events/{event.id}/").json()["can"]
    assert owner["edit"] and owner["cancel"] and owner["invite"] and owner["history"] and not owner["archive"]
    kofi = _client("kofi", family_group)
    body = kofi.get(f"/api/v1/calendar/events/{event.id}/").json()
    assert not any(body["can"][k] for k in ("edit", "cancel", "invite", "organisers"))
    assert body["my_invitation"]["muted"] is False
    assert kofi.post(f"/api/v1/calendar/events/{event.id}/reminders/", {"muted": True}, format="json").status_code == 200
    assert kofi.get(f"/api/v1/calendar/events/{event.id}/").json()["my_invitation"]["muted"] is True
    kofi.post(f"/api/v1/calendar/events/{event.id}/reminders/", {"muted": False}, format="json")
    assert kofi.get(f"/api/v1/calendar/events/{event.id}/").json()["my_invitation"]["muted"] is False


@pytest.mark.django_db
def test_a_repeat_cannot_end_before_the_event_starts(family_group, people, ama_cal):
    event = _event(ama_cal, people, datetime.datetime(2026, 12, 17, 18, 0, tzinfo=LONDON))
    with pytest.raises(ValidationPlatformError, match="on or after"):
        planning.set_repeat(account=people["ama"], event=event, frequency="weekly", until=datetime.date(2026, 12, 1))
    planning.set_repeat(account=people["ama"], event=event, frequency="weekly", until=datetime.date(2026, 12, 17))
