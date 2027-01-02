"""A household living in someone's private home: asked of a person, never of a property."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.households import home_asks, repairs
from apps.departments.households import operations as ops
from apps.departments.households import services as hh
from apps.departments.households.models import HomeAsk, HouseholdProperty, HouseholdRequest, HouseholdRole
from apps.departments.households.presenters import overview
from apps.departments.properties import parts
from apps.departments.properties import services as ps
from apps.departments.properties.models import MaintenanceRequest
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

from .test_households import _client, _member
from .test_operations import V, house  # noqa: F401  (the fixture)
from .test_handoff import _console, _said


def _owner(family_group, name="yaw"):
    owner = _member(name, family_group)
    prop = ps.propose_property(account=owner, family_group=family_group, name="Yaw's secret villa", ownership="individual",
                               property_type="land", owner_person=owner.person)
    wing = parts.add(account=owner, prop=prop, name="Garden wing", component_type="house")
    return owner, prop, wing


def _ask(p, family_group, home, who="yaw", **kw):
    return home_asks.ask(account=p["ama"], household=home, view=V(p, "ama", family_group, home), username=who, basis="shared", note="We'd love to", **kw)


@pytest.mark.django_db
def test_the_answer_is_the_same_whether_or_not_they_own_a_home(family_group, house):
    home, p = house
    owner, prop, wing = _owner(family_group)
    one = _ask(p, family_group, home, "yaw")
    two = _ask(p, family_group, home, "cousin")  # owns nothing
    a, b = home_asks.detail(account=p["ama"], ask_id=one.id), home_asks.detail(account=p["ama"], ask_id=two.id)
    assert {k: v for k, v in a.items() if k not in ("id", "asked", "created_at")} == {k: v for k, v in b.items() if k not in ("id", "asked", "created_at")}
    for who in ("yaw", "cousin"):  # asking again: the same words for both
        with pytest.raises(ValidationPlatformError) as err:
            _ask(p, family_group, home, who)
        assert "already asked" in str(err.value.detail if hasattr(err.value, "detail") else err.value)
    # Someone who is not an adult member of the family gets the same plain refusal as an unknown name.
    outsider = _member("stranger", None)
    for name in ("nobody-here", "stranger"):
        with pytest.raises(ValidationPlatformError, match="adult member"):
            _ask(p, family_group, home, name)
    assert [x["username"] for x in home_asks.people_to_ask(home, p["ama"])].count("yaw") == 1
    assert outsider  # silence the linter


@pytest.mark.django_db
def test_who_may_ask_whom(family_group, house):
    home, p = house
    _owner(family_group)
    for who in ("nanny", "cook", "outsider"):
        if who in p:
            with pytest.raises(PermissionDeniedError):
                home_asks.ask(account=p[who], household=home, view=V(p, who, family_group, home), username="yaw", basis="rented")
    with pytest.raises(PermissionDeniedError):  # no information power
        home_asks.ask(account=p["kofi"], household=home, view=V(p, "kofi", family_group, home), username="yaw", basis="rented")
    with pytest.raises(ValidationPlatformError, match="That is you"):
        _ask(p, family_group, home, "ama")
    console = _console(family_group)
    with pytest.raises(PermissionDeniedError):
        home_asks.ask(account=console, household=home, view=hh.View(level="admin"), username="yaw", basis="rented")
    with pytest.raises(ValidationPlatformError, match="adult member"):  # the console is never asked
        _ask(p, family_group, home, "console")
    child = _member("kid", family_group)
    child.person.date_of_birth = datetime.date.today().replace(year=datetime.date.today().year - 10)
    child.person.save()
    with pytest.raises(ValidationPlatformError, match="adult member"):
        _ask(p, family_group, home, "kid")
    assert "console" not in [x["username"] for x in home_asks.people_to_ask(home, p["ama"])]


@pytest.mark.django_db
def test_accepting_links_the_part_and_each_person_sees_only_what_they_may(family_group, house):
    home, p = house
    owner, prop, wing = _owner(family_group)
    made = _ask(p, family_group, home)
    assert _said(owner, "asks if the household")
    assert made.approval.source_object_type == "HomeAsk" and made.approval.assignments.filter(assignee=owner).exists()
    shown = home_asks.detail(account=owner, ask_id=made.id)
    assert shown["household"] == "East Legon house" and shown["can_answer"] and [h["name"] for h in shown["homes"]] == ["Yaw's secret villa"]
    assert set(shown) >= {"basis", "note", "asked_by"} and "homes" in shown
    with pytest.raises(PermissionDeniedError):
        home_asks.accept(account=p["ama"], ask_id=made.id, property_id=prop.id)
    with pytest.raises(ValidationPlatformError):
        home_asks.accept(account=owner, ask_id=made.id, property_id=prop.id, component_id="3f0c9a56-0000-4000-8000-000000000000")
    home_asks.accept(account=owner, ask_id=made.id, property_id=prop.id, component_id=wing.id)
    made.refresh_from_db()
    link = made.link
    assert made.status == "accepted" and link.private_home and link.component_id == wing.id and link.is_primary
    assert _said(p["ama"], "They said yes")
    made.approval.refresh_from_db()
    assert made.approval.status == "approved"

    def row(who):
        view = V(p, who, family_group, home) if who in p else hh.View(level="admin")
        return home_asks.property_entry(link, view, p[who] if who in p else None)

    for who in ("ama", "kofi"):
        r = row(who)
        assert r["name"] == "Your home" and r["property_id"] is None and r["part"] is None and r["private_home"]
        assert "Yaw" not in str(r) and str(prop.id) not in str(r)
    mine = home_asks.property_entry(link, hh.View(level="member"), owner)
    assert mine["name"] == "Yaw's secret villa" and mine["part"] == "Garden wing" and mine["property_id"] == str(prop.id)
    # Through the API, and the history never names the home.
    c = _client("kofi", family_group)
    body = c.get(f"/api/v1/households/{home.id}/").json()
    assert "Yaw" not in str(body) and str(prop.id) not in str(body)
    assert "Yaw" not in str(_client("admin", family_group).get(f"/api/v1/households/{home.id}/history/").json())
    seen = home_asks.property_entry(link, hh.View(level="admin"), _console(family_group))
    assert seen["name"] == "A private home" and seen["property_id"] is None
    with pytest.raises(ValidationPlatformError):
        home_asks.accept(account=owner, ask_id=made.id, property_id=prop.id)


@pytest.mark.django_db
def test_the_approval_row_cannot_be_answered_by_the_old_buttons(family_group, house):
    from apps.platform.approvals import services as approvals

    home, p = house
    owner, prop, wing = _owner(family_group)
    made = _ask(p, family_group, home)
    with pytest.raises(ValidationPlatformError, match="Open the request"):
        approvals.record_decision(request=made.approval, actor=owner, decision="approve")
    c = _client("yaw", family_group)
    queue = c.get("/api/v1/approvals/queue/").json()
    assert any(x["id"] == str(made.approval_id) for x in queue)
    detail = c.get(f"/api/v1/approvals/requests/{made.approval_id}/").json()
    assert detail["record"]["type"] == "HomeAsk" and detail["record"]["id"] == str(made.id)
    other = _client("cousin", family_group).get(f"/api/v1/approvals/requests/{made.approval_id}/")
    assert other.status_code in (403, 404)


@pytest.mark.django_db
def test_decline_withdraw_and_one_waiting_ask(family_group, house):
    home, p = house
    owner, prop, wing = _owner(family_group)
    made = _ask(p, family_group, home)
    home_asks.decline(account=owner, ask_id=made.id, reason="Not now")
    assert _said(p["ama"], "said no")
    assert home_asks.detail(account=p["ama"], ask_id=made.id)["answer_note"] == "Not now"
    assert not home.properties.exists()
    again = _ask(p, family_group, home)  # a new one is allowed once the first is answered
    home_asks.withdraw(account=p["ama"], ask_id=again.id)
    with pytest.raises(PermissionDeniedError):
        home_asks.withdraw(account=owner, ask_id=again.id)
    with pytest.raises(ValidationPlatformError):
        home_asks.decline(account=owner, ask_id=again.id)
    third = _ask(p, family_group, home)
    assert home_asks.detail(account=owner, ask_id=third.id)["can_answer"]
    with pytest.raises(PermissionDeniedError):  # another person asked: not found
        home_asks.detail(account=p["kofi"], ask_id=third.id)


@pytest.mark.django_db
def test_either_side_ends_it_and_the_other_is_told(family_group, house):
    home, p = house
    owner, prop, wing = _owner(family_group)
    made = _ask(p, family_group, home)
    home_asks.accept(account=owner, ask_id=made.id, property_id=prop.id)
    made.refresh_from_db()
    c = _client("ama", family_group)
    assert c.post(f"/api/v1/households/{home.id}/properties/{made.link_id}/moved-out/", {}, format="json").status_code == 200
    assert _said(owner, "has moved out of your home")
    made.refresh_from_db()
    assert made.status == "ended"
    # The owner's side
    two = _ask(p, family_group, home)
    home_asks.accept(account=owner, ask_id=two.id, property_id=prop.id)
    two.refresh_from_db()
    Notification.objects.filter(recipient=p["ama"]).delete()
    hh.end_property_link(account=owner, household=home, link=two.link, by_owner=True)
    assert _said(p["ama"], "has moved out of the home")
    assert HomeAsk.objects.get(id=two.id).status == "ended"
    assert "Yaw" not in str([e.detail for e in home.events.all()])


@pytest.mark.django_db
def test_waiting_asks_close_when_stale_or_the_asker_loses_the_power(family_group, house):
    home, p = house
    owner, prop, wing = _owner(family_group)
    old = _ask(p, family_group, home, "yaw")
    HomeAsk.objects.filter(id=old.id).update(created_at=timezone.now() - datetime.timedelta(days=15))
    assert home_asks.close_stale() == {"home_asks_closed": 1}
    assert HomeAsk.objects.get(id=old.id).status == "closed" and _said(p["ama"], "was closed")
    fresh = _ask(p, family_group, home, "yaw")
    assert home_asks.close_stale() == {"home_asks_closed": 0}
    HouseholdRole.objects.filter(account=p["ama"]).update(revoked_at=timezone.now())
    assert home_asks.close_stale()["home_asks_closed"] == 1
    with pytest.raises(ValidationPlatformError):
        home_asks.accept(account=owner, ask_id=fresh.id, property_id=prop.id)
    # An archived household closes its waiting asks too, and the owner's answer after that fails.
    HouseholdRole.objects.filter(account=p["ama"]).update(revoked_at=None)
    last = _ask(p, family_group, home, "yaw")
    home.status = "archived"
    home.save()
    assert home_asks.close_stale()["home_asks_closed"] == 1 and HomeAsk.objects.get(id=last.id).status == "closed"


@pytest.mark.django_db
def test_a_part_a_household_lives_in_cannot_be_closed_or_moved_and_moving_out_frees_it(family_group, house):
    home, p = house
    owner, prop, wing = _owner(family_group)
    made = _ask(p, family_group, home)
    home_asks.accept(account=owner, ask_id=made.id, property_id=prop.id, component_id=wing.id)
    assert any("household lives" in w for w in parts.in_use(prop, {str(wing.id)}))
    with pytest.raises(ValidationPlatformError, match="household lives"):
        parts.close(account=owner, prop=prop, component=wing)
    from apps.departments.properties import place

    assert any("household lives" in w for w in place.blockers(prop, "delete"))
    made.refresh_from_db()
    hh.end_property_link(account=owner, household=home, link=made.link, by_owner=True)
    parts.close(account=owner, prop=prop, component=wing)


@pytest.mark.django_db
def test_a_repair_in_a_private_home_reaches_the_owner_and_shows_residents_only_progress(family_group, house):
    home, p = house
    owner, prop, wing = _owner(family_group)
    made = _ask(p, family_group, home)
    home_asks.accept(account=owner, ask_id=made.id, property_id=prop.id, component_id=wing.id)
    HouseholdRole.objects.filter(account=p["ama"]).update(powers=["report_maintenance", "manage_information"])
    ops.report_request(account=p["nanny"], household=home, view=V(p, "nanny", family_group, home), description="Tap leaks", location="Kitchen")
    req = HouseholdRequest.objects.get(description="Tap leaks")
    ops.escalate_to_property(account=p["ama"], household=home, view=V(p, "ama", family_group, home), request=req, category="plumbing")
    req.refresh_from_db()
    pr = MaintenanceRequest.objects.get(id=req.property_request_id)
    assert pr.component_id == wing.id and pr.reported_by == p["nanny"]
    assert Notification.objects.filter(recipient=owner, title__icontains="Maintenance reported").exists()
    for who in ("nanny", "ama"):  # the reporter, and a resident: progress words only
        row = next(r for r in overview(home, V(p, who, family_group, home), p[who])["requests"] if r["id"] == str(req.id))
        assert row["property_status"] and "Yaw" not in str(row) and str(prop.id) not in str(row) and row["passed_on"]
    # Staff and guests never open the property side.
    assert _client("nanny", family_group).get(f"/api/v1/properties/{prop.id}/").status_code in (403, 404)
    assert _client("ama", family_group).get(f"/api/v1/properties/{prop.id}/").status_code in (403, 404)


@pytest.mark.django_db
def test_staff_and_guests_never_see_who_lives_where(family_group, house):
    home, p = house
    owner, prop, wing = _owner(family_group)
    home_asks.accept(account=owner, ask_id=_ask(p, family_group, home).id, property_id=prop.id, component_id=wing.id)
    c = _client("cook", family_group)
    body = c.get(f"/api/v1/households/{home.id}/").json()
    assert "members" not in body and "properties" not in body and "home_asks" not in body
    assert "Yaw" not in str(c.get(f"/api/v1/households/{home.id}/operations/").json())
    assert c.get(f"/api/v1/households/{home.id}/home-asks/").status_code == 403
    assert c.get(f"/api/v1/properties/{prop.id}/").status_code in (403, 404)


@pytest.mark.django_db
def test_endpoints_and_the_console(family_group, house):
    home, p = house
    owner, prop, wing = _owner(family_group)
    ama, yaw = _client("ama", family_group), _client("yaw", family_group)
    r = ama.post(f"/api/v1/households/{home.id}/home-asks/", {"username": "yaw", "basis": "shared", "note": "Hi"}, format="json")
    assert r.status_code == 201 and r.json()["can_withdraw"] and r.json()["status"] == "waiting"
    listing = ama.get(f"/api/v1/households/{home.id}/home-asks/").json()
    assert listing["can_ask"] and listing["results"][0]["status"] == "waiting" and listing["pages"] == 1 and listing["people"] and listing["bases"]
    assert ama.get(f"/api/v1/households/{home.id}/").json()["can_ask"] is True
    mine = yaw.get("/api/v1/households/home-asks/").json()
    assert mine["results"][0]["can_answer"] and mine["results"][0]["note"] == "Hi"
    ask_id = r.json()["id"]
    got = yaw.get(f"/api/v1/households/home-asks/{ask_id}/").json()
    assert got["homes"][0]["parts"][0]["name"] == "Garden wing"
    assert _client("kofi", family_group).get(f"/api/v1/households/home-asks/{ask_id}/").status_code == 403
    done = yaw.post(f"/api/v1/households/home-asks/{ask_id}/accept/", {"property_id": str(prop.id), "component_id": str(wing.id)}, format="json")
    assert done.status_code == 200 and done.json()["status"] == "accepted"
    assert HouseholdProperty.objects.get(household=home).private_home
    # The console sees that the household has a private home, not which; it can't ask.
    from apps.platform.identity.models import UserAccount

    console = _console(family_group)
    assert console.is_console_holder and UserAccount.objects.filter(id=console.id).exists()
    entry = home_asks.property_entry(HouseholdProperty.objects.get(household=home), hh.View(level="admin"), console)
    assert entry["name"] == "A private home" and entry["property_id"] is None


def test_accepting_needs_the_passkey_on_the_web_and_the_console_cannot_ask():
    from apps.platform.family_web import actions

    assert actions.exact_words("POST", "/api/v1/households/home-asks/3f0c9a56-0000-4000-8000-000000000000/accept/") == "Let a household live in your home"
    assert actions.needs_fresh("POST", "/api/v1/households/3f0c9a56-0000-4000-8000-000000000000/properties/3f0c9a56-0000-4000-8000-000000000001/moved-out/")


@pytest.mark.django_db
def test_the_console_sees_the_state_but_cannot_ask(family_group, house):
    home, p = house
    _owner(family_group)
    _ask(p, family_group, home)
    console = _console(family_group)
    shown = home_asks.for_household(household=home, view=hh.View(level="admin"), account=console)
    assert shown["can_ask"] is False and shown["people"] == [] and shown["results"][0]["asked"] is None
    assert home_asks.summary_for_household(home, hh.View(level="admin"), console)["can_ask"] is False


@pytest.mark.django_db
def test_taking_the_approval_back_takes_the_ask_back(family_group, house):
    from apps.platform.approvals.services import withdraw_request

    home, p = house
    owner, prop, _wing = _owner(family_group)
    made = _ask(p, family_group, home)
    withdraw_request(request=made.approval, actor=p["ama"])
    made.refresh_from_db()
    made.approval.refresh_from_db()
    assert made.status == "withdrawn" and made.approval.status == "withdrawn"
    with pytest.raises(ValidationPlatformError):
        home_asks.accept(account=owner, ask_id=made.id, property_id=prop.id)
    assert not home.properties.exists()


@pytest.mark.django_db
def test_the_console_is_never_told_who_was_asked(family_group, house):
    from apps.platform.approvals import depth

    home, p = house
    owner, prop, _wing = _owner(family_group)
    console = _console(family_group)
    made = _ask(p, family_group, home)
    home_asks.accept(account=owner, ask_id=made.id, property_id=prop.id)
    from rest_framework.test import APIClient

    c = APIClient()
    c.force_authenticate(console)
    r = c.get("/api/v1/approvals/family/", HTTP_X_FAMILY_GROUP_ID=str(family_group.id))
    assert "Yaw" not in r.content.decode() and "yaw" not in r.content.decode()
    assert depth.PRIVATE_SOURCES == ("PlaceRequest", "HomeAsk")


@pytest.mark.django_db
def test_an_answer_after_the_asker_lost_the_power_closes_it(family_group, house):
    home, p = house
    owner, prop, _wing = _owner(family_group)
    made = _ask(p, family_group, home)
    home.roles.filter(account=p["ama"]).delete()
    with pytest.raises(ValidationPlatformError, match="closed"):
        home_asks.accept(account=owner, ask_id=made.id, property_id=prop.id)
    made.refresh_from_db()
    assert made.status == "closed" and _said(p["ama"], "was closed")


@pytest.mark.django_db
def test_another_organiser_sees_neither_the_note_nor_a_link_they_cannot_open(family_group, house):
    home, p = house
    owner, prop, wing = _owner(family_group)
    hh.grant_role(account=p["admin"], household=home, view=V(p, "admin", family_group, home), grantee=p["kofi"], role="coordinator",
                  powers=["manage_information"])
    made = _ask(p, family_group, home)
    row = home_asks.for_household(household=home, view=V(p, "kofi", family_group, home), account=p["kofi"])["results"][0]
    assert row["note"] == "" and row["asked"] is None
    home_asks.accept(account=owner, ask_id=made.id, property_id=prop.id)
    told = {n.recipient_id: n.source_object_type for n in Notification.objects.filter(title__icontains="They said yes")}
    assert told == {p["ama"].id: "HomeAsk", p["kofi"].id: "Household"}


@pytest.mark.django_db
def test_an_owner_who_linked_it_themselves_ends_it_and_the_organisers_hear(family_group, house):
    home, p = house
    owner, prop, wing = _owner(family_group)
    link = HouseholdProperty.objects.create(household=home, property=prop, basis="shared", private_home=True)
    hh.end_property_link(account=owner, household=home, link=link, by_owner=True)
    assert _said(p["ama"], "has moved out of the home")


@pytest.mark.django_db
def test_whoever_said_yes_is_not_told_once_the_home_is_someone_elses(family_group, house):
    home, p = house
    owner, prop, wing = _owner(family_group)
    made = _ask(p, family_group, home)
    home_asks.accept(account=owner, ask_id=made.id, property_id=prop.id)
    made.refresh_from_db()
    buyer = _member("buyer", family_group)
    type(prop).objects.filter(id=prop.id).update(owner_person=buyer.person)
    hh.end_property_link(account=p["ama"], household=home, view=V(p, "ama", family_group, home),
                         link=HouseholdProperty.objects.get(id=made.link_id))
    assert _said(buyer, "has moved out of your home") and not _said(owner, "has moved out of your home")


@pytest.mark.django_db
def test_a_home_made_private_later_is_no_longer_named_to_the_household(family_group, house):
    home, p = house
    owner, prop, wing = _owner(family_group)
    link = HouseholdProperty.objects.create(household=home, property=prop, basis="shared")  # linked before it became private
    shown = home_asks.property_entry(link, V(p, "kofi", family_group, home), p["kofi"])
    assert shown["property_id"] is None and shown["name"] == "Your home" and "secret" not in str(shown)


@pytest.mark.django_db
def test_the_households_history_never_says_whose_home_it_is(family_group, house):
    from apps.platform.audit.models import AuditRecord

    home, p = house
    owner, prop, wing = _owner(family_group)
    first = _ask(p, family_group, home)
    home_asks.decline(account=owner, ask_id=first.id, reason=5)  # not words: left out
    second = _ask(p, family_group, home)
    home_asks.accept(account=owner, ask_id=second.id, property_id=prop.id)
    hh.end_property_link(account=owner, household=home, link=HouseholdProperty.objects.get(property=prop), by_owner=True)
    told = list(home.events.filter(action__in=["home_linked", "home_declined", "property_moved_out"]))
    assert len(told) == 3 and not any(e.actor_id for e in told)
    assert not AuditRecord.objects.filter(object_type="Household", actor=owner).exists()


@pytest.mark.django_db
def test_the_owner_can_read_that_the_household_moved_out(family_group, house):
    home, p = house
    owner, prop, wing = _owner(family_group)
    made = _ask(p, family_group, home)
    home_asks.accept(account=owner, ask_id=made.id, property_id=prop.id)
    hh.end_property_link(account=p["ama"], household=home, view=V(p, "ama", family_group, home), link=HouseholdProperty.objects.get(property=prop))
    rows = _client("yaw", family_group).get("/api/v1/notifications/").json()
    assert "has moved out of your home" in str(rows)


@pytest.mark.django_db
def test_an_answer_given_while_old_requests_are_closed_stands(family_group, house):
    home, p = house
    owner, prop, wing = _owner(family_group)
    made = _ask(p, family_group, home)
    HomeAsk.objects.filter(id=made.id).update(created_at=timezone.now() - datetime.timedelta(days=15))
    home_asks.accept(account=owner, ask_id=made.id, property_id=prop.id)
    assert home_asks._close_one(made.id, timezone.now()) == 0
    assert HomeAsk.objects.get(id=made.id).status == "accepted"


@pytest.mark.django_db
def test_odd_answers_are_refused_in_words(family_group, house):
    home, p = house
    c = _client("ama", family_group)
    for body in ({"username": 7, "basis": "shared"}, {"username": ["yaw"], "basis": 3, "note": 5}):
        assert c.post(f"/api/v1/households/{home.id}/home-asks/", body, format="json").status_code in (400, 422)
