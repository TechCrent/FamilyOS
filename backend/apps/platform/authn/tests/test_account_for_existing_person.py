"""Someone already on the family tree can be given an account, without being added twice."""

import datetime

import pytest

from apps.departments.families.models import FamilyMembership
from apps.platform.authn.services import reveal_enrolment
from apps.platform.identity.models import Person, UserAccount

from .test_console_office import _client, _holder, _login, _staff

URL = "/api/v1/auth/console/accounts/"


@pytest.fixture
def console(family_group):
    _holder()
    return _client(_login("holder", device="holder-laptop")[1])


def _relative(fg, name="Esi Mensah", born=datetime.date(1990, 5, 6), status="active", **extra):
    person = Person.objects.create(legal_name=name, date_of_birth=born, **extra)
    FamilyMembership.objects.create(family_group=fg, person=person, status=status)
    return person


def _give(console, fg, person, **extra):
    return console.post(URL, {"username": "esi", "person_id": str(person.id), "family_group_id": str(fg.id), **extra}, format="json")


@pytest.mark.django_db
def test_the_account_goes_to_the_person_already_there(console, family_group):
    esi = _relative(family_group)
    people, members = Person.objects.count(), FamilyMembership.objects.count()
    # A different name or birth date sent along changes nothing on their record.
    r = _give(console, family_group, esi, legal_name="Someone Else", date_of_birth="2001-01-01")
    assert r.status_code == 201, r.content
    assert UserAccount.objects.get(username="esi").person == esi
    assert (Person.objects.count(), FamilyMembership.objects.count()) == (people, members)
    esi.refresh_from_db()
    assert esi.legal_name == "Esi Mensah" and esi.date_of_birth == datetime.date(1990, 5, 6)
    assert reveal_enrolment(username="esi", handoff_code=r.json()["handoff_code"])
    again = _give(console, family_group, esi, username="esi2")
    assert again.status_code == 400 and "already has an account" in again.json()["error"]["message"]


@pytest.mark.django_db
def test_a_missing_birth_date_is_asked_for_and_kept(console, family_group):
    esi = _relative(family_group, born=None)
    assert console.get(f"/api/v1/families/people/{esi.id}/", HTTP_X_FAMILY_GROUP_ID=str(family_group.id)).json()["has_birth_date"] is False
    assert _give(console, family_group, esi).status_code == 400
    assert _give(console, family_group, esi, date_of_birth="2999-01-01").status_code == 400
    assert _give(console, family_group, esi, date_of_birth="1990-05-06").status_code == 201
    esi.refresh_from_db()
    assert esi.date_of_birth == datetime.date(1990, 5, 6)


@pytest.mark.django_db
def test_only_living_active_members_of_this_family(console, family_group):
    outsider = Person.objects.create(legal_name="Not Family", date_of_birth=datetime.date(1990, 1, 1))
    for person in (outsider, _relative(family_group, "Late One", is_deceased=True), _relative(family_group, "Waiting One", status="pending")):
        assert _give(console, family_group, person).status_code == 400
    esi = _relative(family_group)
    assert _give(console, family_group, esi, realm="outside").status_code == 400
    assert console.post(URL, {"username": "esi", "person_id": str(esi.id)}, format="json").status_code == 400  # no family named
    assert _give(console, family_group, esi, person_id="nonsense").status_code == 400
    assert not UserAccount.objects.filter(username="esi").exists()


@pytest.mark.django_db
def test_nobody_but_the_console_can(console, family_group):
    esi = _relative(family_group)
    _staff()
    from apps.platform.authn.services import _require_console_holder, create_member_account
    from apps.platform.common.exceptions import PermissionDeniedError

    clerk = UserAccount.objects.get(username="clerk")
    with pytest.raises(PermissionDeniedError):
        _require_console_holder(clerk)
    with pytest.raises(PermissionDeniedError):
        create_member_account(holder=clerk, username="esi", legal_name="", date_of_birth=None,
                              family_group_id=str(family_group.id), person_id=str(esi.id))


@pytest.mark.django_db
def test_a_new_account_warns_when_the_person_is_already_there(console, family_group):
    _relative(family_group)
    body = {"username": "esi", "legal_name": "Esi Mensah", "date_of_birth": "1990-05-06", "family_group_id": str(family_group.id)}
    r = console.post(URL, body, format="json")
    assert r.status_code == 400 and r.json()["error"]["code"] == "possible_duplicate"
    assert not UserAccount.objects.filter(username="esi").exists()
    assert console.post(URL, {**body, "confirm_duplicate": True}, format="json").status_code == 201
