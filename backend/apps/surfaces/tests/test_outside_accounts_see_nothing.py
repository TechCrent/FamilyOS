"""an outside (Family Circle) account sees none of the family's records through the family
departments' list endpoints. Each endpoint is refused or comes back empty; a family member gets an answer, so the
paths are real."""
import datetime

import pytest
from rest_framework.test import APIClient

LISTS = [
    "/api/v1/families/members/", "/api/v1/contacts/", "/api/v1/social/relationships/", "/api/v1/properties/",
    "/api/v1/businesses/", "/api/v1/finance/investments/", "/api/v1/documents/", "/api/v1/calendar/events/",
    "/api/v1/tasks/", "/api/v1/vault/vaults/", "/api/v1/governance/proposals/", "/api/v1/welfare/cases/",
    "/api/v1/education/institutions/", "/api/v1/households/", "/api/v1/approvals/requests/", "/api/v1/audit/",
    "/api/v1/activity/feed/", "/api/v1/identity/people/",
]


def _client(account, family):
    c = APIClient()
    c.force_authenticate(account)
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family.id)
    return c


def _records(body):
    """Every record a response carries, whatever its shape."""
    if isinstance(body, list):
        return body
    if isinstance(body, dict):
        rows = []
        for value in body.values():
            if isinstance(value, list):
                rows += value
        return rows
    return []


@pytest.mark.django_db
def test_an_outside_account_sees_no_family_records(db):
    from apps.departments.circle import services as circle
    from apps.platform.common.devdata import seed_all
    from apps.platform.identity.models import Person, UserAccount

    world = seed_all()
    family = world.family
    ada = UserAccount.objects.get(username="ada")
    console = UserAccount.objects.filter(is_console_holder=True).first()
    person = Person.objects.create(legal_name="Outside Tester", date_of_birth=datetime.date(1980, 1, 1))
    outsider = UserAccount.objects.create_user(username="outside.tester", password="CorrectHorseBattery1!", person=person,
                                               realm="outside")
    types = [str(t.id) for t in circle.member_types(family, include_retired=False)[:1]]
    circle.save_profile(actor=console, family_group=family, account=outsider, type_ids=types, connected_ids=[ada.person_id])

    member, outside = _client(ada, family), _client(outsider, family)
    leaks, unreal = [], []
    for path in LISTS:
        if member.get(path).status_code != 200:
            unreal.append(path)
            continue
        r = outside.get(path)
        if r.status_code in (401, 403, 404):
            continue
        mine = path == "/api/v1/identity/people/" and all(x.get("id") == str(person.id) for x in _records(r.json()))
        if r.status_code != 200 or (_records(r.json()) and not mine):
            leaks.append((path, r.status_code, str(r.content[:160])))
    assert not unreal, f"not list endpoints any more: {unreal}"
    assert not leaks, f"an outside account sees family records: {leaks}"
