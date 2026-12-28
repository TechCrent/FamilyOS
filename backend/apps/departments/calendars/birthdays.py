"""The Birthdays calendar: one read-only calendar per family, worked out when it is asked for.

Every living, active family member with a known birthday appears on it each year, by name,
on the day and month only. The year of birth and the age never leave this module: the date a
client sees is the date of that year's birthday. Nothing is stored, so nothing can drift.
A member keeps their own off with the "birthday_calendar" choice on their profile.
"""

from __future__ import annotations

import datetime
import uuid

from apps.departments.families.models import FamilyMembership

CALENDAR_NAMESPACE = uuid.UUID("5b0f6a4e-3c1d-4f0e-9b6a-7d2f1c8e4a10")
FIRST_YEAR, LAST_YEAR = 1900, 2200
COLOUR = "#c8913a"
CHOICE_KEY = "birthday_calendar"  # in Person.profile_privacy; "off" keeps the person off the calendar


def calendar_id(family_group) -> str:
    return str(uuid.uuid5(CALENDAR_NAMESPACE, str(family_group.id)))


def is_calendar(family_group, value) -> bool:
    return str(value) == calendar_id(family_group)


def _event_id(person, year: int) -> str:
    return str(uuid.uuid5(CALENDAR_NAMESPACE, f"{person.id}:{year}"))


def calendar_dict(family_group) -> dict:
    return {
        "id": calendar_id(family_group), "name": "Birthdays",
        "description": "Everyone's birthday, every year.",
        "category": "family", "colour": COLOUR, "timezone": "UTC", "visibility": "family", "owner_type": "family",
        "owner_person_id": None, "owner_object_id": None, "is_archived": False, "my_access": "view",
        "read_only": True, "kind": "birthdays", "who_sees": "Family",
    }


def is_on(person) -> bool:
    return (person.profile_privacy or {}).get(CHOICE_KEY) != "off"


def _birthday_in(person, year: int) -> datetime.date:
    born = person.date_of_birth
    if born.month == 2 and born.day == 29 and not _leap(year):
        return datetime.date(year, 2, 28)  # a 29 February birthday is kept on the 28th in other years
    return datetime.date(year, born.month, born.day)


def _leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def _people(family_group):
    rows = FamilyMembership.objects.filter(
        family_group=family_group, status=FamilyMembership.MembershipStatus.ACTIVE,
        person__date_of_birth__isnull=False, person__is_deceased=False, person__date_of_death__isnull=True,
        person__is_archived=False,
    ).select_related("person")
    return [m.person for m in rows if is_on(m.person)]


def _utc(day: datetime.date) -> datetime.datetime:
    return datetime.datetime.combine(day, datetime.time.min, tzinfo=datetime.timezone.utc)


def event_dict(person, day: datetime.date) -> dict:
    return {
        "id": _event_id(person, day.year), "calendar_id": None, "starts_at": _utc(day),
        "ends_at": _utc(day + datetime.timedelta(days=1)), "all_day": True, "repeats": False, "occurrence_start": None,
        "busy_only": False, "people": [{"person_id": str(person.id), "name": person.display_name, "role": "birthday", "reply": None}],
        "title": f"{person.display_name}'s birthday", "description": "", "location": "", "event_type": "celebration",
        "status": "confirmed", "timezone": "UTC", "is_tentative": False, "details_private": False, "is_official": False,
        "owner": "", "owner_name": "", "organisers": [], "my_edit": None, "created_at": None, "updated_at": None,
        "repeat": None, "reminder_minutes": [], "reminders_usual": False, "capacity": None, "occurrence_changed": False,
        "read_only": True, "kind": "birthday",
    }


def events_between(family_group, start: datetime.datetime, end: datetime.datetime) -> list[dict]:
    """The birthdays that fall on any day touched by [start, end)."""
    out = []
    cid = calendar_id(family_group)
    for person in _people(family_group):
        for year in range(start.year, end.year + 1):
            day = _birthday_in(person, year)
            if _utc(day) < end and _utc(day + datetime.timedelta(days=1)) > start:
                out.append({**event_dict(person, day), "calendar_id": cid})
    out.sort(key=lambda e: (e["starts_at"], e["title"]))
    return out


def event_by_id(family_group, event_id) -> dict | None:
    """One birthday by its id, or None when it is not on this family's calendar."""
    wanted = str(event_id)
    for person in _people(family_group):
        for year in range(FIRST_YEAR, LAST_YEAR):
            if _event_id(person, year) == wanted:
                return {**event_dict(person, _birthday_in(person, year)), "calendar_id": calendar_id(family_group)}
    return None
