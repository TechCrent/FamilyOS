"""D08 Calendar and Events, Phase 1 (spec §3, §4.2-4.4, §5, §13, §22)."""

import datetime
from zoneinfo import ZoneInfo

import pytest
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import APIClient

from apps.platform.audit.models import AuditRecord
from apps.platform.authn.services import login_with_password
from apps.platform.authz.record_visibility import can_view_record
from apps.departments.calendars import services
from apps.departments.calendars.models import Calendar, Event
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

PASSWORD = "CorrectHorseBattery1!"
UTC = datetime.timezone.utc


def _member(username, family_group):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1990, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(
        family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE
    )
    return account


def _grant(account, family_group, code):
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    perm, _ = Permission.objects.get_or_create(code=code, defaults={"name": code, "department": "D08"})
    role = Role.objects.create(
        family_group=family_group, code=f"r-{account.username}-{code}", name=code, department="D08"
    )
    role.permissions.add(perm)
    RoleAssignment.objects.create(account=account, family_group=family_group, role=role)


def _client(username, family_group):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(
        request=request, username=username, password=PASSWORD,
        device_fingerprint=f"{username}-device", family_group_id=str(family_group.id),
    )
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


T0 = datetime.datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


def _event(account, calendar, **kw):
    params = dict(account=account, calendar=calendar, title="Dinner", starts_at=T0, ends_at=T0 + datetime.timedelta(hours=2))
    params.update(kw)
    return services.create_event(**params)


def _listed(account, family_group, event):
    rows = services.list_events(
        account=account, family_group=family_group,
        start=T0 - datetime.timedelta(days=30), end=T0 + datetime.timedelta(days=30),
    )
    return next(((v, e) for ev, v, e in rows if ev.id == event.id), (None, None))


@pytest.fixture
def ada(family_group):
    return _member("ada", family_group)


@pytest.fixture
def kofi(family_group):
    return _member("kofi", family_group)


@pytest.fixture
def family_cal(family_group, ada):
    _grant(ada, family_group, services.PERM_MANAGE_COLLECTIVE)
    return services.create_calendar(
        account=ada, family_group=family_group, name="Family", category="family",
        owner_type="family", visibility="family",
    )


@pytest.mark.django_db
def test_personal_calendar_is_private_by_default(family_group, ada, kofi):
    cal = services.create_calendar(account=ada, family_group=family_group, name="Ada", category="personal")
    event = _event(ada, cal)
    assert cal.owner_person_id == ada.person_id and cal.visibility == "private"
    assert services.calendar_level(account=ada, calendar=cal) == "manage"
    assert services.calendar_level(account=kofi, calendar=cal) is None
    assert _listed(kofi, family_group, event) == (None, None)
    assert not can_view_record(account=kofi, family_group=family_group, object_type="Event", object_id=event.id)
    with pytest.raises(PermissionDeniedError):
        services.get_event(account=kofi, event_id=event.id, family_group=family_group)


@pytest.mark.django_db
def test_sharing_levels_and_expiry(family_group, ada, kofi):
    cal = services.create_calendar(account=ada, family_group=family_group, name="Ada", category="personal")
    event = _event(ada, cal)
    services.grant_calendar_access(account=ada, calendar=cal, recipient=kofi, level="busy")
    assert _listed(kofi, family_group, event) == ("busy", None)
    services.grant_calendar_access(account=ada, calendar=cal, recipient=kofi, level="view")
    assert _listed(kofi, family_group, event) == ("full", None)
    # A viewer cannot change the calendar's events or share it on.
    with pytest.raises(PermissionDeniedError):
        services.update_event(account=kofi, event=event, changes={"title": "Mine now"})
    with pytest.raises(PermissionDeniedError):
        services.grant_calendar_access(account=kofi, calendar=cal, recipient=kofi, level="manage")
    services.grant_calendar_access(account=ada, calendar=cal, recipient=kofi, level="edit")
    services.update_event(account=kofi, event=event, changes={"title": "Family dinner"})
    # An expired grant gives nothing.
    grant = cal.access_grants.get(account=kofi)
    grant.expires_at = timezone.now() - datetime.timedelta(minutes=1)
    grant.save()
    assert services.calendar_level(account=kofi, calendar=cal) is None
    assert AuditRecord.objects.filter(action="calendar.shared").count() == 3


@pytest.mark.django_db
def test_private_details_show_only_busy(family_group, ada, kofi):
    cal = services.create_calendar(account=ada, family_group=family_group, name="Ada", category="personal")
    services.grant_calendar_access(account=ada, calendar=cal, recipient=kofi, level="view")
    secret = _event(ada, cal, title="Doctor", location="Clinic", details_private=True)
    assert _listed(kofi, family_group, secret) == ("busy", None)
    assert _listed(ada, family_group, secret) == ("full", "manage")
    # Search and activity use the visibility rule, which requires full access.
    assert not can_view_record(account=kofi, family_group=family_group, object_type="Event", object_id=secret.id)
    c = _client("kofi", family_group)
    body = c.get(f"/api/v1/calendar/events/{secret.id}/").json()
    assert body["busy_only"] is True and "title" not in body and "location" not in body


@pytest.mark.django_db
def test_family_members_propose_but_only_editors_confirm(family_group, ada, kofi, family_cal):
    assert services.calendar_level(account=kofi, calendar=family_cal) == "view"
    with pytest.raises(PermissionDeniedError):
        _event(kofi, family_cal, status="confirmed")
    proposal = _event(kofi, family_cal, title="Reunion")
    assert proposal.status == "proposed"
    # The proposer may change their own proposal but cannot approve it.
    services.update_event(account=kofi, event=proposal, changes={"location": "Kumasi"})
    with pytest.raises(PermissionDeniedError):
        services.change_status(account=kofi, event=proposal, status="confirmed")
    services.change_status(account=ada, event=proposal, status="confirmed")
    assert proposal.status == "confirmed"


@pytest.mark.django_db
def test_personal_calendars_take_no_proposals(family_group, ada, kofi):
    cal = services.create_calendar(account=ada, family_group=family_group, name="Ada", category="personal")
    services.grant_calendar_access(account=ada, calendar=cal, recipient=kofi, level="view")
    with pytest.raises(PermissionDeniedError):
        _event(kofi, cal)


@pytest.mark.django_db
def test_drafts_are_hidden_from_calendar_viewers(family_group, ada, kofi, family_cal):
    draft = _event(ada, family_cal, status="draft")
    assert _listed(kofi, family_group, draft) == (None, None)
    services.change_status(account=ada, event=draft, status="confirmed")
    assert _listed(kofi, family_group, draft) == ("full", None)


@pytest.mark.django_db
def test_event_permissions_are_independent_of_calendar_permissions(family_group, ada, kofi):
    cal = services.create_calendar(account=ada, family_group=family_group, name="Ada", category="personal")
    event = _event(ada, cal)
    services.add_organiser(account=ada, event=event, recipient=kofi, role="contributor")
    # Kofi has no calendar access but, as a contributor, sees this one event...
    assert services.calendar_level(account=kofi, calendar=cal) is None
    assert _listed(kofi, family_group, event) == ("full", "contribute")
    # ...and may change only its description and location.
    services.update_event(account=kofi, event=event, changes={"location": "Accra"})
    with pytest.raises(PermissionDeniedError):
        services.update_event(account=kofi, event=event, changes={"title": "Renamed"})
    with pytest.raises(PermissionDeniedError):
        services.change_status(account=kofi, event=event, status="cancelled", reason="x")
    services.add_organiser(account=ada, event=event, recipient=kofi, role="organiser")
    services.update_event(account=kofi, event=event, changes={"title": "Renamed"})
    other = _event(ada, cal, title="Other")
    assert _listed(kofi, family_group, other) == (None, None)


@pytest.mark.django_db
def test_rescheduling_keeps_history(family_group, ada):
    cal = services.create_calendar(account=ada, family_group=family_group, name="Ada", category="personal")
    event = _event(ada, cal)
    later = T0 + datetime.timedelta(days=1)
    services.update_event(
        account=ada, event=event,
        changes={"starts_at": later, "ends_at": later + datetime.timedelta(hours=2)}, reason="Clash",
    )
    assert event.status == "rescheduled"
    last = event.history.last()
    assert last.action == "rescheduled" and last.reason == "Clash"
    assert last.changes["starts_at"][0].startswith("2026-12-01T10:00")
    assert last.changes["status"] == ["confirmed", "rescheduled"]
    services.change_status(account=ada, event=event, status="confirmed")
    assert [h.action for h in event.history.all()] == ["created", "rescheduled", "status_changed"]


@pytest.mark.django_db
def test_official_events_need_publish_permission(family_group, ada, kofi, family_cal):
    services.grant_calendar_access(account=ada, calendar=family_cal, recipient=kofi, level="edit")
    with pytest.raises(PermissionDeniedError):
        _event(kofi, family_cal, is_official=True, status="confirmed")
    pending = _event(kofi, family_cal, title="Naming ceremony", is_official=True, status="pending")
    with pytest.raises(PermissionDeniedError):
        services.change_status(account=kofi, event=pending, status="confirmed")
    _grant(ada, family_group, services.PERM_PUBLISH)
    services.change_status(account=ada, event=pending, status="confirmed")
    # Moving it without publish rights sends it back for approval (§13.4).
    services.update_event(
        account=kofi, event=pending,
        changes={"starts_at": T0 + datetime.timedelta(days=2), "ends_at": T0 + datetime.timedelta(days=2, hours=3)},
    )
    assert pending.status == "pending"


@pytest.mark.django_db
def test_lifecycle_rules(family_group, ada):
    cal = services.create_calendar(account=ada, family_group=family_group, name="Ada", category="personal")
    event = _event(ada, cal)
    with pytest.raises(ValidationPlatformError):
        services.change_status(account=ada, event=event, status="draft")
    with pytest.raises(ValidationPlatformError):
        services.change_status(account=ada, event=event, status="cancelled")  # needs a reason
    with pytest.raises(ValidationPlatformError):
        services.set_event_archived(account=ada, event=event, archived=True)
    services.change_status(account=ada, event=event, status="cancelled", reason="Rain")
    with pytest.raises(ValidationPlatformError):
        services.update_event(account=ada, event=event, changes={"title": "Again"})
    services.set_event_archived(account=ada, event=event, archived=True)
    assert event.status == "archived"
    assert _listed(ada, family_group, event) == (None, None)
    services.set_event_archived(account=ada, event=event, archived=False)
    assert event.status == "cancelled"


@pytest.mark.django_db
def test_all_day_and_time_zones(family_group, ada):
    cal = services.create_calendar(
        account=ada, family_group=family_group, name="Ada", category="personal", timezone_name="Europe/London"
    )
    with pytest.raises(ValidationPlatformError):
        services.create_calendar(account=ada, family_group=family_group, name="X", category="personal", timezone_name="Mars/Base")
    event = _event(
        ada, cal, all_day=True, starts_at=datetime.date(2026, 7, 4), ends_at=datetime.date(2026, 7, 5),
    )
    london = ZoneInfo("Europe/London")
    assert event.timezone == "Europe/London"
    assert event.starts_at.astimezone(london) == datetime.datetime(2026, 7, 4, tzinfo=london)
    assert event.ends_at.astimezone(london) == datetime.datetime(2026, 7, 6, tzinfo=london)
    # Moving the start of an all-day event keeps its end; it does not grow.
    services.update_event(account=ada, event=event, changes={"starts_at": datetime.date(2026, 7, 5)})
    assert event.ends_at.astimezone(london) == datetime.datetime(2026, 7, 6, tzinfo=london)
    with pytest.raises(ValidationPlatformError):
        _event(ada, cal, starts_at=T0, ends_at=T0)


@pytest.mark.django_db
def test_collective_calendars_need_permission(family_group, ada, kofi):
    with pytest.raises(PermissionDeniedError):
        services.create_calendar(account=kofi, family_group=family_group, name="F", category="family", owner_type="family")
    with pytest.raises(ValidationPlatformError):
        services.create_calendar(account=kofi, family_group=family_group, name="F", category="personal", owner_type="family")
    _grant(kofi, family_group, services.PERM_MANAGE_COLLECTIVE)
    with pytest.raises(ValidationPlatformError):
        services.create_calendar(
            account=kofi, family_group=family_group, name="Shop", category="business",
            owner_type="business", owner_object_id="00000000-0000-0000-0000-000000000000",
        )


@pytest.mark.django_db
def test_delegate_manages_a_personal_calendar(family_group, ada, kofi):
    from apps.platform.authz.authority import grant_delegation

    with pytest.raises(PermissionDeniedError):
        services.create_calendar(account=kofi, family_group=family_group, name="Ada", category="personal", owner_person=ada.person)
    grant_delegation(
        family_group=family_group, represented=ada.person, representative=kofi.person,
        basis="informal_family", granted_by=ada,
        scopes=[{"department": "D08", "resource_type": "Calendar", "permitted_actions": ["view", "edit", "manage"]}],
    )
    cal = services.create_calendar(account=kofi, family_group=family_group, name="Ada", category="personal", owner_person=ada.person)
    assert cal.owner_person_id == ada.person_id
    assert services.calendar_level(account=kofi, calendar=cal) == "manage"
    assert services.calendar_level(account=ada, calendar=cal) == "manage"


@pytest.mark.django_db
def test_other_families_see_nothing(family_group, other_family, ada):
    from apps.departments.families.models import FamilyMembership

    outsider = _member("outsider", other_family)
    cal = services.create_calendar(account=ada, family_group=family_group, name="Ada", category="personal")
    with pytest.raises(ValidationPlatformError):
        services.grant_calendar_access(account=ada, calendar=cal, recipient=outsider, level="view")
    assert services.visible_calendars(account=outsider, family_group=family_group) == []
    assert not FamilyMembership.objects.filter(person=outsider.person, family_group=family_group).exists()


@pytest.mark.django_db
def test_api_create_list_and_combined_view(family_group, ada, kofi, family_cal):
    c = _client("ada", family_group)
    r = c.post("/api/v1/calendar/calendars/", {"name": "Mine", "category": "personal", "timezone": "Africa/Accra"}, format="json")
    assert r.status_code == 201, r.content
    mine = r.json()["id"]
    r = c.post(
        "/api/v1/calendar/events/",
        {"calendar_id": mine, "title": "Gym", "starts_at": "2026-12-02T07:00:00Z", "ends_at": "2026-12-02T08:00:00Z"},
        format="json",
    )
    assert r.status_code == 201, r.content
    c.post(
        "/api/v1/calendar/events/",
        {"calendar_id": str(family_cal.id), "title": "Lunch", "starts_at": "2026-12-03", "all_day": True},
        format="json",
    )
    both = c.get("/api/v1/calendar/events/?from=2026-12-01&to=2026-12-10").json()
    assert sorted(e["title"] for e in both) == ["Gym", "Lunch"]
    one = c.get(f"/api/v1/calendar/events/?from=2026-12-01&to=2026-12-10&calendars={mine}").json()
    assert [e["title"] for e in one] == ["Gym"]
    # Kofi sees the family calendar's event but not Ada's personal one.
    k = _client("kofi", family_group)
    assert [e["title"] for e in k.get("/api/v1/calendar/events/?from=2026-12-01&to=2026-12-10").json()] == ["Lunch"]
    assert k.get(f"/api/v1/calendar/calendars/{mine}/").status_code in (403, 404)
    history = c.get(f"/api/v1/calendar/events/{r.json()['id']}/history/").json()
    assert history[0]["action"] == "created"


@pytest.mark.django_db
def test_an_event_on_the_last_day_of_the_range_is_listed(family_group, ada, family_cal):
    """A bare-date `to` includes that day (month view asks for the last day)."""
    c = _client("ada", family_group)
    r = c.post("/api/v1/calendar/events/", {"calendar_id": str(family_cal.id), "title": "Year end", "starts_at": "2026-12-31",
                                            "all_day": True}, format="json")
    assert r.status_code == 201, r.content
    titles = [e["title"] for e in c.get("/api/v1/calendar/events/?from=2026-12-01&to=2026-12-31").json()]
    assert "Year end" in titles
    assert "Year end" not in [e["title"] for e in c.get("/api/v1/calendar/events/?from=2026-12-01&to=2026-12-30").json()]
