"""Someone added by one person shows a green dot until another person confirms them, and everyone is
asked in the app."""

import datetime

import pytest

from apps.departments.families.models import FamilyLifeEvent, FamilyMembership
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount
from apps.platform.notifications.models import Notification

from .test_d02_stage2 import PW, act, client_for, fam, submit  # noqa: F401


def _asked(person_id):
    return set(Notification.objects.filter(source_object_type="Person", source_object_id=str(person_id), read_at__isnull=True)
               .values_list("recipient__username", flat=True))


def _membership(c, person_id):
    return c.get(f"/api/v1/families/people/{person_id}/").json()["membership"]


@pytest.mark.django_db
def test_everyone_else_is_asked_and_one_of_them_confirms(fam, family_group):  # noqa: F811
    ada, yaw = client_for(fam["ada"], family_group), client_for(fam["yaw"], family_group)
    pid = submit(ada, "Akua Mensah")["person_id"]  # a manager's addition joins at once, but still waits for a second person
    assert _asked(pid) == {"kofi", "esi", "yaw", "ben"}
    m = _membership(ada, pid)
    assert m["status"] == "active" and m["needs_confirmation"] is True and m["can_confirm"] is False and m["added_by"] == "Ada"
    assert act(ada, "person-confirm", person_id=pid).status_code == 403
    assert _membership(yaw, pid)["can_confirm"] is True
    assert act(yaw, "person-confirm", person_id=pid).status_code == 200
    m = _membership(yaw, pid)
    assert m["needs_confirmation"] is False and m["added_by"] is None
    row = FamilyMembership.objects.get(person_id=pid)
    assert row.confirmed_by == fam["yaw"] and row.confirmed_at and row.events.filter(event_type="confirmed", actor=fam["yaw"]).exists()
    assert _asked(pid) == set()  # nobody is still asked
    assert act(client_for(fam["esi"], family_group), "person-confirm", person_id=pid).status_code == 400


@pytest.mark.django_db
def test_a_plain_member_can_let_in_someone_another_member_added(fam, family_group):  # noqa: F811
    yaw, esi = client_for(fam["yaw"], family_group), client_for(fam["esi"], family_group)
    out = submit(yaw, "Akua Mensah")
    assert out["status"] == "pending"
    assert [p["name"] for p in esi.get("/api/v1/families/overview/").json()["to_confirm"] if p["can_confirm"]] == ["Akua Mensah"]
    assert act(yaw, "person-confirm", person_id=out["person_id"]).status_code == 403
    r = act(esi, "person-confirm", person_id=out["person_id"])
    assert r.status_code == 200 and r.json()["status"] == "active"
    assert esi.get("/api/v1/families/overview/").json()["to_confirm"] == []


@pytest.mark.django_db
def test_a_manager_approving_is_the_second_person(fam, family_group):  # noqa: F811
    out = submit(client_for(fam["yaw"], family_group), "Akua Mensah")
    url = f"/api/v1/families/members/{out['membership_id']}/status/"
    assert client_for(fam["ada"], family_group).post(url, {"status": "active"}, format="json").status_code == 200
    assert not FamilyMembership.objects.get(id=out["membership_id"]).needs_confirmation


@pytest.mark.django_db
def test_a_death_needs_an_adult(fam, family_group):  # noqa: F811
    p = Person.objects.create(legal_name="Kid Mensah", date_of_birth=datetime.date.today() - datetime.timedelta(days=365 * 10))
    kid = UserAccount.objects.create_user(username="kid", password=PW, person=p)
    FamilyMembership.objects.create(family_group=family_group, person=p, status="active")
    pid = submit(client_for(fam["ada"], family_group), "Nana Mensah", is_deceased=True)["person_id"]
    assert "kid" not in _asked(pid) and "yaw" in _asked(pid)
    assert act(client_for(kid, family_group), "person-confirm", person_id=pid).status_code == 403
    assert not FamilyLifeEvent.objects.filter(person_id=pid, event_type="death").exists()
    assert act(client_for(fam["yaw"], family_group), "person-confirm", person_id=pid).json()["status"] == "deceased"
    assert FamilyLifeEvent.objects.filter(person_id=pid, event_type="death").count() == 1


@pytest.mark.django_db
def test_the_console_and_its_stewards_own_account_are_one_person(fam, family_group):  # noqa: F811
    office = Person.objects.create(legal_name="Family affairs manager", date_of_birth=datetime.date(1980, 1, 1))
    holder = UserAccount.objects.create_user(username="office", password=PW, person=office, is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=holder, steward=fam["ada"].person)
    person = Person.objects.create(legal_name="Akua Mensah")
    FamilyMembership.objects.create(family_group=family_group, person=person, status="active", requested_by=holder, needs_confirmation=True)
    assert act(client_for(fam["ada"], family_group), "person-confirm", person_id=str(person.id)).status_code == 403
    assert act(client_for(fam["ben"], family_group), "person-confirm", person_id=str(person.id)).status_code == 200


@pytest.mark.django_db
def test_a_new_account_hears_about_everyone_waiting_and_may_confirm_themselves(fam, family_group):  # noqa: F811
    from apps.platform.authn.services import create_member_account

    office = Person.objects.create(legal_name="Family affairs manager", date_of_birth=datetime.date(1980, 1, 1))
    holder = UserAccount.objects.create_user(username="office", password=PW, person=office, is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=holder, steward=fam["ada"].person)
    submit(client_for(fam["yaw"], family_group), "Akua Mensah")
    account, _ = create_member_account(holder=holder, username="efua", legal_name="Efua Mensah", date_of_birth=datetime.date(1991, 1, 1),
                                       realm="family", family_group_id=str(family_group.id))
    notes = list(account.notifications.filter(metadata__ask="confirm_person"))
    assert [n.title for n in notes] == ["2 people on the family tree to confirm"]
    assert "yaw" in _asked(account.person_id)
    assert act(client_for(account, family_group), "person-confirm", person_id=str(account.person_id)).status_code == 200


@pytest.mark.django_db
def test_other_families_see_nothing(fam, family_group):  # noqa: F811
    from apps.departments.families.models import FamilyGroup

    pid = submit(client_for(fam["yaw"], family_group), "Akua Mensah")["person_id"]
    other = FamilyGroup.objects.create(name="Other", slug="other")
    p = Person.objects.create(legal_name="Outsider", date_of_birth=datetime.date(1980, 1, 1))
    stranger = UserAccount.objects.create_user(username="stranger", password=PW, person=p)
    FamilyMembership.objects.create(family_group=other, person=p, status="active")
    assert act(client_for(stranger, other), "person-confirm", person_id=pid).status_code == 403
    assert "stranger" not in _asked(pid)
