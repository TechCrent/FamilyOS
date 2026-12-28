"""Meetings of the whole family: who may call one, who is invited, agenda edits, notices, and the calendar read."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.governance import proceedings as pr
from apps.departments.governance import services as gov
from apps.departments.governance.models import Appointment, Meeting, Office
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

from .test_proceedings import _client, _grant, _member

LATER = lambda days=3: timezone.now() + datetime.timedelta(days=days)  # noqa: E731


@pytest.fixture
def folks(family_group):
    p = {n: _member(n, family_group) for n in ("admin", "holder", "former", "plain", "kid")}
    _grant(p["admin"], family_group, gov.PERM_ADMIN)
    p["kid"].person.date_of_birth = datetime.date(2015, 1, 1)
    p["kid"].person.save()
    office = gov.create_office(account=p["admin"], family_group=family_group,
                               data={"title": "Family secretary", "selection_method": Office.Selection.APPOINTMENT, "seats": 3})
    gov.appoint(account=p["admin"], office=office, person=p["holder"].person, basis="Chosen")
    old = gov.appoint(account=p["admin"], office=office, person=p["former"].person, basis="Chosen",
                      starts_on=datetime.date.today() - datetime.timedelta(days=30))
    gov.end_appointment(account=p["admin"], appointment=old, how="resigned", reason="Moved")
    p["office"] = office
    return p


def _call(account, family_group, **kw):
    return pr.call_family_meeting(account=account, family_group=family_group, title="Reunion planning", starts_at=LATER(), **kw)


@pytest.mark.django_db
def test_who_may_call_a_whole_family_meeting(folks, family_group, other_family):
    assert _call(folks["admin"], family_group).body_id is None
    assert _call(folks["holder"], family_group).family_group_id == family_group.id
    for who in ("plain", "former", "kid"):
        with pytest.raises(PermissionDeniedError):
            _call(folks[who], family_group)
    outsider = _member("outsider", other_family)
    with pytest.raises(PermissionDeniedError):
        _call(outsider, family_group)
    assert Meeting.objects.count() == 2


@pytest.mark.django_db
def test_an_under_18_office_holder_still_cannot(folks, family_group):
    office = gov.create_office(account=folks["admin"], family_group=family_group,
                               data={"title": "Youth rep", "selection_method": Office.Selection.APPOINTMENT, "seats": 1})
    Appointment.objects.create(office=office, person=folks["kid"].person, starts_on=datetime.date.today(), basis="x",
                               appointed_by=folks["admin"])
    with pytest.raises(PermissionDeniedError):
        _call(folks["kid"], family_group)


@pytest.mark.django_db
def test_the_server_enforces_it_over_the_api(folks, family_group):
    body = {"body_id": "family", "title": "All together", "starts_at": LATER().isoformat()}
    assert _client("plain", family_group).post("/api/v1/governance/meetings/", body, format="json").status_code == 403
    r = _client("holder", family_group).post("/api/v1/governance/meetings/", body, format="json")
    assert r.status_code == 201 and r.data["whole_family"] and r.data["body"]["name"] == "Whole family"
    rights = _client("holder", family_group).get("/api/v1/governance/meetings/rights/").data
    assert rights["can_call_family_meeting"] and rights["can_call_meeting"]
    assert not _client("plain", family_group).get("/api/v1/governance/meetings/rights/").data["can_call_meeting"]


@pytest.mark.django_db
def test_everyone_is_invited_sees_it_and_answers(folks, family_group):
    m = _call(folks["holder"], family_group)
    got = set(Notification.objects.filter(source_object_id=str(m.id)).values_list("recipient__username", flat=True))
    assert got == {"admin", "holder", "former", "plain", "kid"}
    for who in ("plain", "kid"):
        row = _client(who, family_group).get("/api/v1/governance/meetings/").data
        assert [x["id"] for x in row] == [str(m.id)] and row[0]["can_rsvp"] and not row[0]["can_run"]
        pr.rsvp_meeting(account=folks[who], meeting=m, coming=True)
    assert [x.id for x in pr.meetings_between(account=folks["plain"], family_group=family_group, start=datetime.date.today(),
                                              end=datetime.date.today() + datetime.timedelta(days=10))] == [m.id]


@pytest.mark.django_db
def test_an_outsider_sees_nothing(folks, family_group, other_family):
    m = _call(folks["holder"], family_group)
    outsider = _member("outsider", other_family)
    assert pr.meetings_between(account=outsider, family_group=family_group, start=LATER(0), end=LATER(10)) == []
    assert not pr.can_see_meeting(gov.Ctx(outsider, family_group), m)
    assert _client("outsider", other_family).get("/api/v1/governance/meetings/").data == []
    assert _client("outsider", other_family).post(f"/api/v1/governance/meetings/{m.id}/", {"action": "rsvp", "coming": True}, format="json").status_code == 403


@pytest.mark.django_db
def test_who_runs_it(folks, family_group):
    m = _call(folks["holder"], family_group)
    with pytest.raises(PermissionDeniedError):
        pr.cancel_meeting(account=folks["plain"], meeting=m, reason="no")
    with pytest.raises(PermissionDeniedError):
        pr.update_meeting(account=folks["former"], meeting=m, agenda=["x"])
    pr.update_meeting(account=folks["holder"], meeting=m, agenda=["x"])
    pr.update_meeting(account=folks["admin"], meeting=m, agenda=["x", "y"])
    pr.save_minutes(account=folks["holder"], meeting=m, text="We met")
    pr.approve_minutes(account=folks["admin"], meeting=m)
    pr.cancel_meeting(account=folks["admin"], meeting=m, reason="Rain")
    assert pr.meetings_between(account=folks["plain"], family_group=family_group, start=LATER(0), end=LATER(10)) == []
    assert Notification.objects.filter(title__startswith="Cancelled:").count() == 5


@pytest.mark.django_db
def test_agenda_edits_tell_nobody_but_time_and_place_do(folks, family_group):
    m = _call(folks["holder"], family_group, agenda=["One", "Two"])
    Notification.objects.all().delete()
    pr.update_meeting(account=folks["holder"], meeting=m, agenda=["Two", "Three", "  "])
    m.refresh_from_db()
    assert m.agenda == ["Two", "Three"] and Notification.objects.count() == 0
    pr.update_meeting(account=folks["holder"], meeting=m, location="The house")
    assert Notification.objects.filter(title__startswith="Changed:").count() == 5
    Notification.objects.all().delete()
    pr.update_meeting(account=folks["holder"], meeting=m, location="The house")  # no real change
    assert Notification.objects.count() == 0
    r = _client("holder", family_group).post(f"/api/v1/governance/meetings/{m.id}/", {"action": "agenda", "agenda": ["Only"]}, format="json")
    assert r.status_code == 200 and r.data["agenda"] == ["Only"] and r.data["can_edit"]
    m.status = Meeting.Status.HELD
    m.save()
    with pytest.raises(ValidationPlatformError):
        pr.update_meeting(account=folks["holder"], meeting=m, agenda=["late"])


@pytest.mark.django_db
def test_body_meetings_keep_their_rules_and_calendar_read_skips_other_bodies(folks, family_group):
    body = gov.create_body(account=folks["admin"], family_group=family_group,
                           data={"name": "Council", "kind": "family_council", "purpose": "Steer", "jurisdiction": "x", "visibility": "restricted"})
    gov.add_body_member(account=folks["admin"], body=body, person=folks["holder"].person, role="chair", basis="x")
    with pytest.raises(PermissionDeniedError):
        pr.schedule_meeting(account=folks["plain"], body=body, title="Nope", starts_at=LATER())
    m = pr.schedule_meeting(account=folks["holder"], body=body, title="Council", starts_at=LATER())
    assert m.family_group_id == family_group.id
    assert [x.id for x in pr.meetings_between(account=folks["holder"], family_group=family_group, start=LATER(0), end=LATER(9))] == [m.id]
    assert pr.meetings_between(account=folks["plain"], family_group=family_group, start=LATER(0), end=LATER(9)) == []


@pytest.mark.django_db
def test_a_notice_about_it_opens_for_people_with_no_body(folks, family_group):
    from apps.platform.notifications.about import visible_ids

    m = _call(folks["holder"], family_group)
    assert visible_ids(account=folks["plain"], family_group=family_group, kind="Meeting", ids=[str(m.id)]) == {str(m.id)}


@pytest.mark.django_db(transaction=True)
def test_the_migration_fills_in_the_family_of_existing_meetings(folks, family_group):
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    body = gov.create_body(account=folks["admin"], family_group=family_group,
                           data={"name": "Council", "kind": "family_council", "purpose": "Steer", "jurisdiction": "x"})
    old = [("governance", "0005_meeting_family_group")]
    executor = MigrationExecutor(connection)
    executor.migrate(old)
    Old = executor.loader.project_state(old).apps.get_model("governance", "Meeting")
    Old.objects.create(body_id=body.id, title="Before", starts_at=LATER(), created_by_id=folks["admin"].id)
    assert Old.objects.get().family_group_id is None
    executor = MigrationExecutor(connection)
    executor.migrate([("governance", "0007_meeting_family_group_required")])
    assert Meeting.objects.get(title="Before").family_group_id == family_group.id
    executor.migrate(old)  # and back
    executor = MigrationExecutor(connection)
    executor.migrate([("governance", "0007_meeting_family_group_required")])


@pytest.mark.parametrize("said", ["Whole family", "family", "Everyone", "the family"])
def test_the_assistant_takes_whole_family_as_the_body(said):
    from apps.platform.assistant.actions.change import _record

    assert _record(None, "meeting_body", said) == ("family", "Whole family")
