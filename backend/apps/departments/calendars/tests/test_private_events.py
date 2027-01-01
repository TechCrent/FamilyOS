"""A private event is private from calendar managers and the console too."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.calendars import planning, services
from apps.departments.calendars.models import Event, EventOrganiser
from apps.departments.families.models import FamilyMembership
from apps.platform.activity.models import ActivityEvent
from apps.platform.audit.models import AuditRecord
from apps.platform.authz.record_visibility import can_view_record
from apps.platform.authz.tests.test_private_access import _console
from apps.platform.common.exceptions import PermissionDeniedError

from .test_calendars import T0, _client, _event, _grant, _listed, _member

pytestmark = pytest.mark.django_db
SECRET = "Fertility clinic"


@pytest.fixture
def w(family_group):
    p = {n: _member(n, family_group) for n in ("ada", "kofi", "esi", "yaw")}
    _grant(p["ada"], family_group, services.PERM_MANAGE_COLLECTIVE)
    cal = services.create_calendar(account=p["ada"], family_group=family_group, name="Family", category="family",
                                   owner_type="family", visibility="family")
    services.grant_calendar_access(account=p["ada"], calendar=cal, recipient=p["esi"], level="edit")
    services.grant_calendar_access(account=p["ada"], calendar=cal, recipient=p["kofi"], level="edit")
    return {**p, "cal": cal, "fg": family_group}


def _secret(w, who="kofi", **kw):
    return _event(w[who], w["cal"], title=SECRET, location="Ridge", description="Bring the letter", details_private=True, **kw)


def test_a_calendar_manager_and_an_editor_see_only_busy(w):
    e = _secret(w)
    for who in ("ada", "esi", "yaw"):
        assert _listed(w[who], w["fg"], e) == ("busy", None), who
        assert not can_view_record(account=w[who], family_group=w["fg"], object_type="Event", object_id=e.id)
    assert _listed(w["kofi"], w["fg"], e) == ("full", "manage")
    c = _client("ada", w["fg"])
    for path in (f"events/{e.id}/", "events/?from=2026-11-20&to=2026-12-20", "export.ics?from=2026-11-20&to=2026-12-20"):
        r = c.get(f"/api/v1/calendar/{path}")
        assert r.status_code == 200 and SECRET not in r.content.decode() and "Ridge" not in r.content.decode(), path


def test_the_console_sees_only_busy(w):
    e = _secret(w)
    assert _listed(_console(w["ada"].person), w["fg"], e) == ("busy", None)


def test_someone_who_sees_only_busy_can_change_nothing(w):
    e = _secret(w)
    for who in ("ada", "esi"):
        with pytest.raises(PermissionDeniedError):
            services.update_event(account=w[who], event=e, changes={"title": "x"})
        with pytest.raises(PermissionDeniedError):
            services.change_status(account=w[who], event=e, status="cancelled", reason="x")
        with pytest.raises(PermissionDeniedError):
            services.add_organiser(account=w[who], event=e, recipient=w[who])
        with pytest.raises(PermissionDeniedError):
            planning.invite(account=w[who], event=e, usernames=[who])
    c = _client("ada", w["fg"])
    assert c.patch(f"/api/v1/calendar/events/{e.id}/", {"details_private": False}, format="json").status_code == 403
    assert c.get(f"/api/v1/calendar/events/{e.id}/history/").status_code == 403


def test_organisers_and_invited_people_and_the_owner_of_a_personal_calendar_see_it(w):
    e = _secret(w)
    planning.invite(account=w["kofi"], event=e, usernames=["yaw"])
    EventOrganiser.objects.create(event=e, account=w["esi"], role="organiser", added_by=w["kofi"])
    assert _listed(w["yaw"], w["fg"], e) == ("full", None)
    assert _listed(w["esi"], w["fg"], e) == ("full", "manage")
    mine = services.create_calendar(account=w["yaw"], family_group=w["fg"], name="Yaw", category="personal")
    services.grant_calendar_access(account=w["yaw"], calendar=mine, recipient=w["kofi"], level="edit")
    other = _event(w["kofi"], mine, title=SECRET, details_private=True)
    assert _listed(w["yaw"], w["fg"], other) == ("full", "manage")


def test_whoever_approves_sees_it_only_until_they_answer_and_can_only_answer(w):
    services.revoke_calendar_access(account=w["ada"], calendar=w["cal"], grant_id=w["cal"].access_grants.get(account=w["kofi"]).id)
    e = _secret(w)  # kofi can only propose now
    assert e.status == "proposed"
    c = _client("ada", w["fg"])
    body = c.get(f"/api/v1/calendar/events/{e.id}/").json()
    assert body["title"] == SECRET and body["my_edit"] is None
    can = body["can"]
    assert can["confirm"] and can["cancel"] and not any(can[k] for k in ("edit", "contribute", "invite", "organisers", "repeat", "archive"))
    assert _listed(w["yaw"], w["fg"], e) == ("busy", None)
    for changes in ({"details_private": False}, {"description": "x"}, {"title": "x"}):
        with pytest.raises(PermissionDeniedError):
            services.update_event(account=w["ada"], event=e, changes=changes)
    with pytest.raises(PermissionDeniedError):
        services.change_status(account=w["ada"], event=e, status="pending")
    assert SECRET not in c.get("/api/v1/calendar/export.ics?from=2026-11-20&to=2026-12-20").content.decode()
    with pytest.raises(PermissionDeniedError):
        planning.invite(account=w["ada"], event=e, usernames=["ada"])
    with pytest.raises(PermissionDeniedError):
        services.add_organiser(account=w["ada"], event=e, recipient=w["ada"])
    r = c.post(f"/api/v1/calendar/events/{e.id}/status/", {"status": "confirmed"}, format="json")
    assert r.status_code == 200 and r.json()["busy_only"] and SECRET not in r.content.decode()
    assert _listed(w["ada"], w["fg"], e) == ("busy", None)


def test_turning_a_private_event_down_does_not_send_it_back(w):
    services.revoke_calendar_access(account=w["ada"], calendar=w["cal"], grant_id=w["cal"].access_grants.get(account=w["kofi"]).id)
    e = _secret(w)
    r = _client("ada", w["fg"]).post(f"/api/v1/calendar/events/{e.id}/status/", {"status": "cancelled", "reason": "Full day"}, format="json")
    assert r.status_code == 200 and r.json()["busy_only"] and not {"title", "location", "description", "people"} & set(r.json())
    assert Event.objects.get(pk=e.id).status == "cancelled"


def test_time_is_not_freed_while_someone_invited_is_still_here(w):
    e = _secret(w)
    planning.invite(account=w["kofi"], event=e, usernames=["yaw"])
    FamilyMembership.objects.filter(person=w["kofi"].person).update(status="inactive")
    url = f"/api/v1/calendar/events/{e.id}/"
    c = _client("ada", w["fg"])
    assert c.get(url).json()["can_free"] is False and c.post(f"{url}free/").status_code == 403


def test_a_private_draft_and_a_cancelled_private_event_take_no_time_from_others(w):
    draft = _secret(w, status="draft")
    assert _listed(w["ada"], w["fg"], draft) == (None, None)
    e = _secret(w)
    services.change_status(account=w["kofi"], event=e, status="cancelled", reason="Moved")
    assert _listed(w["ada"], w["fg"], e) == (None, None)
    assert _listed(w["kofi"], w["fg"], e)[0] == "full"


def test_new_log_lines_never_name_it(w):
    e = _secret(w)
    services.update_event(account=w["kofi"], event=e, changes={"title": "Oncology", "location": "City Hospital"}, reason="Clinic moved")
    services.update_event(account=w["kofi"], event=e, changes={"details_private": False, "title": "Dinner"})
    logs = str(list(AuditRecord.objects.filter(object_id=str(e.id)).values()))
    logs += str(list(ActivityEvent.objects.filter(source_object_id=str(e.id)).values()))
    for word in (SECRET, "Oncology", "City Hospital", "Ridge", "letter", "Clinic moved"):
        assert word not in logs, word
    assert "Private event" in logs
    assert SECRET in str(list(e.history.values_list("changes", flat=True)))  # its own people keep the real history


def test_only_its_own_people_can_make_an_event_private(w):
    e = _event(w["kofi"], w["cal"], title="Dinner")
    with pytest.raises(PermissionDeniedError):
        services.update_event(account=w["ada"], event=e, changes={"details_private": True})
    services.update_event(account=w["kofi"], event=e, changes={"details_private": True})
    assert _listed(w["ada"], w["fg"], e) == ("busy", None)


def test_the_filters_never_say_what_a_busy_time_is(w):
    e = _secret(w, event_type="appointment")
    c = _client("ada", w["fg"])
    base = "/api/v1/calendar/events/?from=2026-11-20&to=2026-12-20"
    assert str(e.id) in c.get(base).content.decode()
    for extra in ("type=appointment", "status=confirmed", f"person={w['kofi'].person_id}"):
        assert str(e.id) not in c.get(f"{base}&{extra}").content.decode(), extra


def test_a_manager_can_free_the_time_when_nobody_it_belongs_to_is_left(w):
    e = _secret(w)
    c = _client("ada", w["fg"])
    url = f"/api/v1/calendar/events/{e.id}/"
    assert c.get(url).json()["can_free"] is False
    assert c.post(f"{url}free/").status_code == 403
    FamilyMembership.objects.filter(person=w["kofi"].person).update(status="inactive")
    assert c.get(url).json()["can_free"] is True
    listed = c.get("/api/v1/calendar/events/?from=2026-11-20&to=2026-12-20").json()
    assert next(x for x in listed if x["id"] == str(e.id))["can_free"] is True
    assert _client("yaw", w["fg"]).post(f"{url}free/").status_code == 403  # sees busy, runs nothing
    r = c.post(f"{url}free/")
    assert r.status_code == 200 and SECRET not in r.content.decode()
    assert Event.objects.get(pk=e.id).status == "cancelled"
    assert c.post(f"{url}free/").status_code == 403


def test_papers_on_a_private_event_stay_with_its_own_people(w):
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.departments.documents import links
    from apps.departments.documents.services import PERM_VIEW_COLLECTIVE, visible_documents
    def sees(account):
        return "Letter" in {d.title for d in visible_documents(account=account, family_group=w["fg"])}

    _grant(w["ada"], w["fg"], PERM_VIEW_COLLECTIVE)
    e = _secret(w)
    planning.invite(account=w["kofi"], event=e, usernames=["yaw"])
    link, _ = links.attach_upload(account=w["kofi"], family_group=w["fg"], record_type="Event", record_id=str(e.id), title="Letter", kind="other",
                                  upload=SimpleUploadedFile("letter.pdf", b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF", content_type="application/pdf"))
    office = _console(w["ada"].person)
    assert sees(w["kofi"]) and sees(w["yaw"]) and not sees(w["ada"]) and not sees(w["esi"]) and not sees(office)
    links.unlink(account=w["kofi"], family_group=w["fg"], link_id=link.id)
    assert sees(w["kofi"]) and not sees(w["yaw"]) and not sees(w["ada"]) and not sees(office)


def test_nobody_else_changes_a_personal_task(w):
    from apps.departments.tasks import services as ts

    task = ts.create_task(account=w["kofi"], family_group=w["fg"], title="Call the clinic")
    _grant(w["ada"], w["fg"], ts.PERM_MANAGE_COLLECTIVE)
    for who in ("ada", "esi", "yaw"):
        assert not ts.can_view(account=w[who], task=task) and not ts.can_manage(account=w[who], task=task)


def test_the_feed_and_google_show_busy_to_a_manager(w):
    from apps.departments.calendars import feed_build

    e = _secret(w, starts_at=timezone.now() + datetime.timedelta(days=2), ends_at=timezone.now() + datetime.timedelta(days=2, hours=1))
    assert e.starts_at > T0 and services.event_access(account=w["ada"], event=e) == ("busy", None)
    rows = [r for r in feed_build._my_events(w["ada"], w["fg"], timezone.now()) if r[0].id == e.id]
    assert rows and rows[0][1] is False


def test_a_family_paper_put_on_a_private_event_stays_open_to_the_family(w):
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.departments.documents import links
    from apps.departments.documents.models import Document
    from apps.departments.documents.services import PERM_VIEW_COLLECTIVE, upload_document, visible_documents

    _grant(w["ada"], w["fg"], PERM_VIEW_COLLECTIVE)
    doc = upload_document(account=w["kofi"], family_group=w["fg"], title="Insurance", owner_type=Document.OwnerType.FAMILY,
                          upload=SimpleUploadedFile("i.pdf", b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF", content_type="application/pdf"))
    Document.objects.filter(id=doc.id).update(created_at=timezone.now() - datetime.timedelta(days=3))
    links.attach_existing(account=w["kofi"], family_group=w["fg"], record_type="Event", record_id=str(_secret(w).id), document_id=doc.id, kind="other")
    assert doc.id in {d.id for d in visible_documents(account=w["ada"], family_group=w["fg"])}
