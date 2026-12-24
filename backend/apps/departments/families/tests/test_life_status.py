"""A death or incapacity is never one person's word."""
import datetime

import pytest
from rest_framework.test import APIClient

from apps.departments.families import life_status
from apps.departments.families.models import FamilyMembership
from apps.platform.approvals.models import ApprovalAssignment
from apps.platform.authz import family_vote
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import Person, UserAccount

PASSWORD = "CorrectHorseBattery1!"


def _member(family_group, username):
    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1985, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _client(account, family_group):
    c = APIClient()
    c.force_authenticate(account)
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


@pytest.fixture
def family(account, membership, family_group):
    return (account, *(_member(family_group, n) for n in ("kofi", "esi", "yaw")))


@pytest.mark.django_db
def test_a_death_takes_effect_only_when_a_second_person_confirms(family, family_group):
    ada, kofi, esi, yaw = family
    row = life_status.report(account=kofi, family_group=family_group, person=yaw.person, kind="deceased",
                             details="Passed away in hospital", occurred_on=datetime.date(2026, 11, 20))
    yaw.person.refresh_from_db()
    assert not yaw.person.is_deceased
    with pytest.raises(PermissionDeniedError):
        life_status.confirm(account=kofi, row=row)  # not the same person twice
    with pytest.raises(PermissionDeniedError):
        life_status.confirm(account=yaw, row=row)  # nor the person it is about
    life_status.confirm(account=esi, row=row)
    yaw.person.refresh_from_db()
    assert yaw.person.is_deceased and yaw.person.date_of_death == datetime.date(2026, 11, 20)
    assert FamilyMembership.objects.get(person=yaw.person).status == "deceased"


@pytest.mark.django_db
def test_or_a_family_vote_passes_without_the_person(family, family_group):
    ada, kofi, esi, yaw = family
    row = life_status.report(account=kofi, family_group=family_group, person=yaw.person, kind="incapacitated",
                             details="In a coma since the accident")
    row = life_status.call_vote(account=kofi, row=row)
    voters = set(ApprovalAssignment.objects.filter(request=row.approval_request).values_list("assignee__username", flat=True))
    assert voters == {"ada", "esi"}  # not the person it's about, and not who called it
    for v in (ada, esi):
        family_vote.cast(approval=row.approval_request, actor=v, decision="approve")
    row.refresh_from_db()
    assert row.status == "confirmed" and life_status.is_recorded_incapacitated(yaw.person)


@pytest.mark.django_db
def test_the_person_themselves_corrects_a_mistake_at_once(family, family_group):
    ada, kofi, esi, yaw = family
    row = life_status.report(account=kofi, family_group=family_group, person=yaw.person, kind="incapacitated", details="Not answering")
    life_status.confirm(account=esi, row=row)
    assert life_status.is_recorded_incapacitated(yaw.person)
    life_status.report(account=yaw, family_group=family_group, person=yaw.person, kind="recovered", details="")
    assert not life_status.is_recorded_incapacitated(yaw.person)
    with pytest.raises(ValidationPlatformError):
        life_status.report(account=yaw, family_group=family_group, person=yaw.person, kind="deceased", details="x")


@pytest.mark.django_db
def test_marking_a_living_member_deceased_from_the_members_page_needs_a_second_person(family, family_group):
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    ada, kofi, esi, yaw = family
    perm, _ = Permission.objects.get_or_create(code="d02.members.manage", defaults={"name": "m", "department": "D02"})
    role = Role.objects.create(family_group=family_group, code="mgr", name="m", department="D02")
    role.permissions.add(perm)
    RoleAssignment.objects.create(account=ada, family_group=family_group, role=role)
    m = FamilyMembership.objects.get(person=yaw.person)
    r = _client(ada, family_group).post(f"/api/v1/families/members/{m.id}/status/", {"status": "deceased", "reason": "Passed away"}, format="json")
    assert r.status_code == 202, r.content
    assert r.json()["status"] == "active"
    report_id = r.json()["report"]["id"]
    assert _client(kofi, family_group).post(f"/api/v1/families/life-status/{report_id}/confirm/").status_code == 200
    m.refresh_from_db()
    assert m.status == "deceased"


@pytest.mark.django_db
def test_a_child_is_neither_asked_nor_able_to_confirm(family, family_group):
    """A child can't be the second person on a death or incapacity."""
    from apps.platform.notifications.models import Notification

    ada, kofi, esi, yaw = family
    child = _member(family_group, "abena")
    child.person.date_of_birth = datetime.date.today().replace(year=datetime.date.today().year - 12)
    child.person.save(update_fields=["date_of_birth"])
    row = life_status.report(account=kofi, family_group=family_group, person=yaw.person, kind="deceased", details="Passed away")
    asked = set(Notification.objects.filter(title__startswith="Can you confirm?").values_list("recipient__username", flat=True))
    assert "abena" not in asked and "esi" in asked
    assert life_status.serialize(row, child)["can_confirm"] is False
    with pytest.raises(PermissionDeniedError):
        life_status.confirm(account=child, row=row)
    yaw.person.refresh_from_db()
    assert not yaw.person.is_deceased


@pytest.mark.django_db
def test_correcting_a_wrong_death_gives_open_sessions_their_family_back(family, family_group):
    """A session opened while wrongly recorded as deceased had no family."""
    from apps.platform.authn.models import AuthSession

    ada, kofi, esi, yaw = family
    row = life_status.report(account=kofi, family_group=family_group, person=yaw.person, kind="deceased", details="Mistaken report")
    life_status.confirm(account=esi, row=row)
    session = AuthSession.objects.create(account=yaw, family_group=None, is_active=True)
    yaw.person.refresh_from_db()
    life_status.report(account=yaw, family_group=family_group, person=yaw.person, kind="alive", details="")
    session.refresh_from_db()
    assert session.family_group_id == family_group.id
