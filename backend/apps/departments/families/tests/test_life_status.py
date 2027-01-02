"""A death or incapacity is never one person's word."""
import datetime

import pytest
from django.utils import timezone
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


# --- the only other adult (a family of two adults) ---------------------------------------------------


def _upload():
    from django.core.files.uploadedfile import SimpleUploadedFile

    return SimpleUploadedFile("certificate.pdf", b"%PDF-1.4\n%%EOF\n", content_type="application/pdf")


@pytest.mark.django_db
def test_the_only_other_adult_confirms_a_death_after_72_hours_with_proof(family_group):
    import datetime as dt

    from django.utils import timezone

    from apps.platform.notifications.models import Notification

    kofi, yaw = _member(family_group, "kofi"), _member(family_group, "yaw")
    console_person = Person.objects.create(legal_name="Console", date_of_birth=datetime.date(1970, 1, 1))
    console = UserAccount.objects.create_user(username="console", password=PASSWORD, person=console_person, is_staff=True, is_console_holder=True)
    row = life_status.report(account=kofi, family_group=family_group, person=yaw.person, kind="deceased", details="Passed away at home")
    assert life_status.serialize(row, kofi)["sole_adult"] is True
    assert Notification.objects.filter(recipient=console, title__icontains="Nobody else can confirm").exists()
    with pytest.raises(ValidationPlatformError, match="72 hours"):
        life_status.confirm(account=kofi, row=row)
    life_status.R.objects.filter(id=row.id).update(created_at=timezone.now() - dt.timedelta(hours=73))
    row.refresh_from_db()
    with pytest.raises(ValidationPlatformError, match="proof"):
        life_status.confirm(account=kofi, row=row)
    life_status.attach_proof(account=kofi, row=row, upload=_upload())
    row.refresh_from_db()
    assert life_status.serialize(row, kofi)["can_confirm_alone"] is False and life_status.serialize(row, kofi)["proof_waits"] is True
    with pytest.raises(ValidationPlatformError, match="accept the proof"):
        life_status.confirm(account=kofi, row=row)
    life_status.check_proof(account=console, row=row, accept=True, seen=life_status.proof_id(row))
    row.refresh_from_db()
    assert life_status.serialize(row, kofi)["can_confirm_alone"] is True
    life_status.confirm(account=kofi, row=row)
    row.refresh_from_db()
    yaw.person.refresh_from_db()
    assert row.method == "sole_adult" and yaw.person.is_deceased
    assert Notification.objects.filter(recipient=console, title__icontains="only other adult").exists()


@pytest.mark.django_db
def test_a_normal_family_keeps_the_second_person_rule_and_the_person_can_cancel(family_group):
    kofi, esi, yaw = (_member(family_group, n) for n in ("kofi", "esi", "yaw"))
    row = life_status.report(account=kofi, family_group=family_group, person=yaw.person, kind="deceased", details="Reported by mistake")
    assert life_status.serialize(row, kofi)["sole_adult"] is False
    with pytest.raises(PermissionDeniedError):
        life_status.confirm(account=kofi, row=row)
    # The person reported is signed in and alive: one report cancels the pending one at once.
    life_status.report(account=yaw, family_group=family_group, person=yaw.person, kind="alive", details="")
    row.refresh_from_db()
    assert row.status == "withdrawn"


@pytest.mark.django_db
def test_the_person_reported_is_told_and_using_the_app_stops_it(family_group):
    import datetime as dt

    from django.utils import timezone

    from apps.platform.authn.models import AuthSession
    from apps.platform.notifications.models import Notification

    kofi, yaw = _member(family_group, "kofi"), _member(family_group, "yaw")
    row = life_status.report(account=kofi, family_group=family_group, person=yaw.person, kind="deceased", details="Reported by mistake")
    assert Notification.objects.filter(recipient=yaw, title__icontains="you have died").exists()
    life_status.attach_proof(account=kofi, row=row, upload=_upload())
    life_status.R.objects.filter(id=row.id).update(created_at=timezone.now() - dt.timedelta(hours=73))
    AuthSession.objects.create(account=yaw, token_hash="x" * 20, family_group=family_group, last_activity_at=timezone.now())
    row.refresh_from_db()
    assert life_status.serialize(row, kofi)["can_confirm_alone"] is False
    with pytest.raises(ValidationPlatformError, match="has been used since"):
        life_status.confirm(account=kofi, row=row)


@pytest.mark.django_db
def test_a_corrected_death_gives_the_household_back(family_group):
    from apps.departments.households.models import Household, HouseholdMember

    kofi, esi, yaw = (_member(family_group, n) for n in ("kofi", "esi", "yaw"))
    home = Household.objects.create(family_group=family_group, name="Home", status="active", created_by=kofi)
    m = HouseholdMember.objects.create(household=home, person=yaw.person, status="active", added_by=kofi)
    row = life_status.report(account=kofi, family_group=family_group, person=yaw.person, kind="deceased", details="Reported by mistake")
    life_status.confirm(account=esi, row=row)
    m.refresh_from_db()
    assert m.status == "ended"
    yaw = UserAccount.objects.get(id=yaw.id)
    life_status.report(account=yaw, family_group=family_group, person=yaw.person, kind="alive", details="")
    m.refresh_from_db()
    assert m.status == "active" and m.ended_on is None


# --- the console checks the proof ---------------------------------------------------


def _console(steward=None):
    from apps.platform.identity.models import ConsoleOffice

    who = Person.objects.create(legal_name="Console", date_of_birth=datetime.date(1970, 1, 1))
    account = UserAccount.objects.create_user(username="console", password=PASSWORD, person=who, is_staff=True, is_console_holder=True)
    if steward is not None:
        ConsoleOffice.objects.create(holder=account, steward=steward)
    return account


def _waited_with_proof(family_group, reporter, person):
    row = life_status.report(account=reporter, family_group=family_group, person=person, kind="deceased", details="Passed away at home")
    life_status.attach_proof(account=reporter, row=row, upload=_upload())
    life_status.R.objects.filter(id=row.id).update(created_at=timezone.now() - datetime.timedelta(hours=73))
    row.refresh_from_db()
    return row


@pytest.mark.django_db
def test_only_the_console_opens_and_checks_the_proof(family_group):
    kofi, yaw = _member(family_group, "kofi"), _member(family_group, "yaw")
    console = _console()
    row = _waited_with_proof(family_group, kofi, yaw.person)
    url = f"/api/v1/families/life-status/{row.id}/proof/"
    for who in (kofi, yaw):
        assert _client(who, family_group).get(url).status_code == 403
        assert _client(who, family_group).post(url + "check/", {"accept": True, "proof_id": life_status.proof_id(row)}, format="json").status_code == 403
        assert life_status.serialize(row, who).get("proof_id") is None
    office = _client(console, family_group)
    got = office.get(url)
    assert got.status_code == 200 and b"".join(got.streaming_content).startswith(b"%PDF")
    shown = life_status.serialize(row, console)
    assert shown["can_check_proof"] is True and shown["proof_id"] == life_status.proof_id(row)
    assert office.post(url + "check/", {"accept": True, "proof_id": shown["proof_id"]}, format="json").status_code == 200
    row.refresh_from_db()
    assert row.proof_accepted_at and life_status.serialize(row, console)["can_check_proof"] is False


@pytest.mark.django_db
def test_a_refused_or_replaced_proof_has_to_be_checked_again(family_group):
    kofi, yaw = _member(family_group, "kofi"), _member(family_group, "yaw")
    console = _console()
    row = _waited_with_proof(family_group, kofi, yaw.person)
    first = life_status.proof_id(row)
    with pytest.raises(ValidationPlatformError, match="what is wrong"):
        life_status.check_proof(account=console, row=row, accept=False, seen=first)
    row = life_status.check_proof(account=console, row=row, accept=False, seen=first, reason="It names someone else")
    assert life_status.serialize(row, kofi)["proof_refusal"] == "It names someone else"
    with pytest.raises(ValidationPlatformError, match="accept the proof"):
        life_status.confirm(account=kofi, row=row)
    row = life_status.attach_proof(account=kofi, row=row, upload=_upload())
    with pytest.raises(ValidationPlatformError, match="replaced"):  # the console was still looking at the first one
        life_status.check_proof(account=console, row=row, accept=True, seen=first)
    row = life_status.check_proof(account=console, row=row, accept=True, seen=life_status.proof_id(row))
    row = life_status.attach_proof(account=kofi, row=row, upload=_upload())  # changed after it was accepted
    with pytest.raises(ValidationPlatformError, match="accept the proof"):
        life_status.confirm(account=kofi, row=row)
    assert not Person.objects.get(id=yaw.person_id).is_deceased


@pytest.mark.django_db
def test_when_the_person_who_died_held_the_console_the_wait_and_the_proof_are_enough(family_group):
    kofi, yaw = _member(family_group, "kofi"), _member(family_group, "yaw")
    console = _console(steward=yaw.person)
    row = _waited_with_proof(family_group, kofi, yaw.person)
    assert life_status.serialize(row, console)["can_check_proof"] is False
    assert life_status.serialize(row, kofi)["can_confirm_alone"] is True
    life_status.confirm(account=kofi, row=row)
    assert Person.objects.get(id=yaw.person_id).is_deceased


@pytest.mark.django_db
def test_a_console_held_by_the_reporter_is_no_second_pair_of_eyes(family_group):
    kofi, yaw = _member(family_group, "kofi"), _member(family_group, "yaw")
    console = _console(steward=kofi.person)
    row = _waited_with_proof(family_group, kofi, yaw.person)
    assert not life_status.serialize(row, console).get("can_check_proof")
    with pytest.raises(PermissionDeniedError):
        life_status.check_proof(account=console, row=row, accept=True, seen=life_status.proof_id(row))


@pytest.mark.django_db
def test_a_vote_with_nobody_else_to_vote_is_refused(family_group):
    kofi, yaw = _member(family_group, "kofi"), _member(family_group, "yaw")
    console = _console()
    row = life_status.report(account=kofi, family_group=family_group, person=yaw.person, kind="deceased", details="Passed away at home")
    for who in (kofi, console):
        assert life_status.serialize(row, who)["can_call_vote"] is False
        with pytest.raises(ValidationPlatformError, match="nobody else to vote"):
            life_status.call_vote(account=who, row=row)
    row.refresh_from_db()
    assert row.status == "pending"


@pytest.mark.django_db
@pytest.mark.parametrize("how", ["suspended", "inactive", "account off", "another family"])
def test_nobody_makes_themselves_the_only_adult_left(family_group, how):
    kofi, esi, yaw = (_member(family_group, n) for n in ("kofi", "esi", "yaw"))
    m = FamilyMembership.objects.get(person=esi.person)
    if how == "account off":
        UserAccount.objects.filter(pk=esi.pk).update(is_active=False)
    elif how == "another family":
        other = type(family_group).objects.create(name="Other Family")
        FamilyMembership.objects.create(family_group=other, person=yaw.person, status="active")
        m.family_group = other
        m.save()
    else:
        m.status = how
        m.save()
    row = life_status.report(account=kofi, family_group=family_group, person=yaw.person, kind="deceased", details="Passed away at home")
    assert row.alone_from_start is False and life_status.serialize(row, kofi)["sole_adult"] is False
    with pytest.raises(PermissionDeniedError):
        life_status.attach_proof(account=kofi, row=row, upload=_upload())


@pytest.mark.django_db
def test_the_wait_starts_with_a_report_made_when_nobody_else_was_left(family_group):
    kofi, esi, yaw = (_member(family_group, n) for n in ("kofi", "esi", "yaw"))
    row = life_status.report(account=kofi, family_group=family_group, person=yaw.person, kind="deceased", details="Passed away at home")
    long_ago = timezone.now() - datetime.timedelta(days=60)
    life_status.R.objects.filter(id=row.id).update(created_at=long_ago)
    FamilyMembership.objects.filter(person=esi.person).update(status="inactive", updated_at=long_ago)
    row.refresh_from_db()
    shown = life_status.serialize(row, kofi)
    assert shown["sole_adult"] is False and shown["report_again"] is True
    with pytest.raises(PermissionDeniedError):
        life_status.confirm(account=kofi, row=row)
    life_status.withdraw(account=kofi, row=row)
    again = life_status.report(account=kofi, family_group=family_group, person=yaw.person, kind="deceased", details="Passed away at home")
    assert life_status.serialize(again, kofi)["sole_adult"] is True


@pytest.mark.django_db
def test_using_the_console_they_hold_shows_they_are_alive(family_group):
    from apps.platform.authn.models import AuthSession

    kofi, yaw = _member(family_group, "kofi"), _member(family_group, "yaw")
    console = _console(steward=yaw.person)
    row = _waited_with_proof(family_group, kofi, yaw.person)
    AuthSession.objects.create(account=console, token_hash="y" * 20, last_activity_at=timezone.now())
    assert life_status.serialize(row, kofi)["can_confirm_alone"] is False
    with pytest.raises(ValidationPlatformError, match="has been used since"):
        life_status.confirm(account=kofi, row=row)


@pytest.mark.django_db
def test_a_suspended_person_still_sees_and_stops_a_report_about_themselves(family_group):
    kofi, yaw, esi = (_member(family_group, n) for n in ("kofi", "yaw", "esi"))
    mine = life_status.report(account=kofi, family_group=family_group, person=yaw.person, kind="deceased", details="Passed away at home")
    life_status.report(account=kofi, family_group=family_group, person=esi.person, kind="incapacitated", details="In hospital")
    FamilyMembership.objects.filter(person=yaw.person).update(status="suspended")
    assert list(life_status.visible_reports(account=yaw, family_group=family_group)) == [mine]
    life_status.report(account=yaw, family_group=family_group, person=yaw.person, kind="alive", details="")
    mine.refresh_from_db()
    assert mine.status == "withdrawn"


@pytest.mark.django_db
def test_a_new_version_of_an_accepted_proof_is_checked_again(family_group):
    from apps.departments.documents.models import Document

    kofi, yaw = _member(family_group, "kofi"), _member(family_group, "yaw")
    console = _console()
    row = _waited_with_proof(family_group, kofi, yaw.person)
    row = life_status.check_proof(account=console, row=row, accept=True, seen=life_status.proof_id(row))
    other = life_status.attach_proof(account=kofi, row=_waited_copy(row), upload=_upload())
    newer = Document.objects.get(id=other.proof_document_id).file_id
    life_status.R.objects.filter(id=row.id).update(proof_document_id=row.proof_document_id, proof_accepted_at=row.proof_accepted_at,
                                                   proof_accepted_file=row.proof_accepted_file)
    Document.objects.filter(id=row.proof_document_id).update(file_id=newer)
    row.refresh_from_db()
    assert life_status.serialize(row, console)["can_check_proof"] is True
    with pytest.raises(ValidationPlatformError, match="accept the proof"):
        life_status.confirm(account=kofi, row=row)
    row = life_status.check_proof(account=console, row=row, accept=True, seen=life_status.proof_id(row))  # and the new one can be accepted
    assert life_status.serialize(row, kofi)["can_confirm_alone"] is True


def _waited_copy(row):
    return life_status.R.objects.get(id=row.id)


@pytest.mark.django_db
def test_stopping_a_mistaken_report_undoes_nothing_else(family_group, monkeypatch):
    kofi, yaw = _member(family_group, "kofi"), _member(family_group, "yaw")
    life_status.report(account=kofi, family_group=family_group, person=yaw.person, kind="deceased", details="Reported by mistake")
    monkeypatch.setattr(life_status, "_apply", lambda *a: pytest.fail("nothing was recorded, so nothing is undone"))
    row = life_status.report(account=yaw, family_group=family_group, person=yaw.person, kind="alive", details="")
    assert row.status == "confirmed" and row.method == "self"
    with pytest.raises(ValidationPlatformError, match="already"):
        life_status.report(account=yaw, family_group=family_group, person=yaw.person, kind="alive", details="")
