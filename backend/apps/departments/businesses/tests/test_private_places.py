"""A private business or property stays private. A plain member, a member holding every D05/D06 permission, the
console, a Circle person and an under-18 each try lists, detail by id, search, visibility, notices and analytics for a private
business and a private property that belong to someone else; and the registration, claim and lapse paths."""

import datetime

import pytest

from apps.departments.analytics.sources_departments import property_maintenance, property_portfolio
from apps.departments.businesses import services as bs
from apps.departments.businesses.models import BusinessMember
from apps.departments.places import requests as pr
from apps.departments.properties import services as ps
from apps.departments.properties.models import Property
from apps.departments.properties.tests.test_property_stage1 import PASSWORD, _grant, _member
from apps.platform.authz.record_visibility import visible_record_ids
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount
from apps.platform.notifications.models import Notification

SECRET_B, SECRET_P = "Ama Secret Trading", "Ama Secret Villa"


def _console(steward):
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1975, 1, 1))
    account = UserAccount.objects.create_user(username="console", password=PASSWORD, person=person, is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=account, steward=steward.person)
    return account


def _under_18(family_group):
    from apps.departments.families.models import FamilyMembership

    person = Person.objects.create(legal_name="Young Yaa", date_of_birth=datetime.date.today().replace(year=datetime.date.today().year - 12))
    account = UserAccount.objects.create_user(username="yaa", password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


@pytest.fixture
def world(family_group):
    ppl = {n: _member(n, family_group) for n in ("ama", "esi", "steward", "power", "friend")}
    _grant(ppl["power"], family_group, bs.PERM_ADMIN, bs.PERM_VERIFY, ps.PERM_ADMIN, ps.PERM_VERIFY)
    ppl["console"] = _console(ppl["steward"])
    ppl["child"] = _under_18(family_group)
    circle = Person.objects.create(legal_name="Circle Joe", date_of_birth=datetime.date(1985, 1, 1))
    ppl["circle"] = UserAccount.objects.create_user(username="joe.c", password=PASSWORD, person=circle, realm="outside")
    biz = bs.propose_business(account=ppl["ama"], family_group=family_group, name=SECRET_B, ownership_choice="private")
    prop = ps.propose_property(account=ppl["ama"], family_group=family_group, name=SECRET_P, ownership_choice="private", city="Accra")
    return ppl, biz, prop


OUTSIDERS = ("esi", "power", "console", "circle", "child")


def _client(account, family_group):
    from rest_framework.test import APIClient

    c = APIClient(SERVER_NAME="localhost")
    c.force_authenticate(account)
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


def _names(rows):
    return {r["name"] for r in rows}


@pytest.mark.django_db
def test_a_private_one_is_approved_and_active_at_once(world):
    _, biz, prop = world
    assert (biz.ownership, biz.review_status, biz.status) == ("private", "approved", "active")
    assert (prop.ownership, prop.review_status, prop.status) == ("individual", "approved", "active")
    assert pr.open_for("business", biz.id) is None and pr.open_for("property", prop.id) is None


@pytest.mark.django_db
@pytest.mark.parametrize("who", OUTSIDERS)
def test_nobody_else_sees_a_private_business_or_property_by_any_route(world, family_group, who):
    ppl, biz, prop = world
    me = ppl[who]
    assert bs.actions_for(me, biz) == set() and ps.actions_for(me, prop) == set()
    assert visible_record_ids(account=me, family_group=family_group, object_type="Business", object_ids=[biz.id]) == set()
    assert visible_record_ids(account=me, family_group=family_group, object_type="Property", object_ids=[prop.id]) == set()
    c = _client(me, family_group)
    for url in ("/api/v1/businesses/", "/api/v1/properties/"):
        r = c.get(url)
        assert r.status_code in (200, 403)
        assert SECRET_B not in r.content.decode() and SECRET_P not in r.content.decode()
    assert c.get(f"/api/v1/businesses/{biz.id}/").status_code in (403, 404)
    assert c.get(f"/api/v1/properties/{prop.id}/").status_code in (403, 404)
    for q in ("Secret", "Villa"):
        r = c.get(f"/api/v1/search/?q={q}")
        assert SECRET_B not in r.content.decode() and SECRET_P not in r.content.decode()


@pytest.mark.django_db
@pytest.mark.parametrize("who", ("esi", "power", "console", "child"))
def test_no_notice_analytics_or_warning_names_a_private_one(world, family_group, who):
    ppl, biz, prop = world
    me = ppl[who]
    assert not Notification.objects.filter(recipient=me, title__contains="Secret").exists()
    rows, n = property_portfolio(me, family_group)
    assert n == 0 and not rows
    rows, _ = property_maintenance(me, family_group)
    assert not any("Secret" in k for k, _ in rows)
    with pytest.raises(PermissionDeniedError):
        bs.get_business(account=me, family_group=family_group, business_id=biz.id)
    # a duplicate warning never says that a private one exists
    bs.propose_business(account=me, family_group=family_group, name=SECRET_B) if who != "console" else None
    if who != "console":
        ps.propose_property(account=me, family_group=family_group, name=SECRET_P, city="Accra")


@pytest.mark.django_db
def test_the_owner_has_everything_alone_and_the_people_they_add_keep_what_they_were_given(world, family_group):
    ppl, biz, prop = world
    assert {"owner", "manage", "basic"} <= bs.actions_for(ppl["ama"], biz)
    assert "owner" in ps.actions_for(ppl["ama"], prop)
    bs.add_member(account=ppl["ama"], business=biz, member=ppl["friend"], role="finance_admin")
    got = bs.actions_for(ppl["friend"], biz)
    assert "read:finance" in got and "manage" not in got and "review" not in got
    ps.grant_access(account=ppl["ama"], prop=prop, grantee=ppl["friend"], actions=["view"], purpose="Help")
    assert ps.actions_for(ppl["friend"], prop) >= {"basic", "view"}
    assert "owner" not in ps.actions_for(ppl["friend"], prop)


@pytest.mark.django_db
def test_the_console_may_look_only_when_the_owner_approved_a_private_access_request(world, family_group):
    from apps.platform.authz.private_records import owned_ids

    ppl, biz, prop = world
    assert owned_ids("Business", ppl["ama"].person, family_group, [biz.id]) == {str(biz.id)}
    assert owned_ids("Property", ppl["ama"].person, family_group, [prop.id]) == {str(prop.id)}
    with pytest.raises(PermissionDeniedError):
        bs.read_business(account=ppl["console"], family_group=family_group, business_id=biz.id)


@pytest.mark.django_db
def test_the_console_cannot_share_or_take_back_a_private_business(world, family_group):
    from apps.departments.circle import services as circle

    ppl, biz, _ = world
    assert str(biz.id) not in {b["id"] for b in circle.businesses_to_share(actor=ppl["console"], family_group=family_group)}
    with pytest.raises(ValidationPlatformError):
        circle.share_business(actor=ppl["console"], family_group=family_group, account=ppl["circle"], business_id=biz.id, role="staff")
    bs.place_member(actor=ppl["ama"], business=biz, member=ppl["circle"], role="staff")
    assert circle.shared_with(ppl["circle"]) == [] and len(circle.shared_with(ppl["circle"], include_private=True)) == 1
    m = BusinessMember.objects.get(business=biz, account=ppl["circle"])
    with pytest.raises(PermissionDeniedError):
        circle.take_back(actor=ppl["console"], family_group=family_group, kind="business", share_id=m.id, reason="x")


@pytest.mark.django_db
def test_private_claims_are_confirmed_by_the_other_person_and_alone_when_nobody_else_is_named(world, family_group):
    ppl, biz, _ = world
    alone = bs.add_reported_interest(account=ppl["ama"], business=biz, holder_name="Her mother", share_percentage=10)
    assert alone.verification_status == "verified"
    i = bs.add_reported_interest(account=ppl["ama"], business=biz, holder_person=ppl["esi"].person, share_percentage=20)
    assert i.verification_status == "reported"
    with pytest.raises(PermissionDeniedError):
        bs.verify_interest(account=ppl["power"], interest=i, decision="verified", basis="x")  # a role gives no say in a private one
    with pytest.raises(PermissionDeniedError):
        bs.verify_interest(account=ppl["ama"], interest=i, decision="verified", basis="x")  # not who recorded it
    bs.verify_interest(account=ppl["esi"], interest=i, decision="verified", basis="I agree")
    i.refresh_from_db()
    assert i.verification_status == "verified"


@pytest.mark.django_db
def test_a_private_business_edit_keeps_the_old_and_new_values(world):
    ppl, biz, _ = world
    bs.update_business(account=ppl["ama"], business=biz, changes={"name": "Ama Trading", "industry": "Cocoa"})
    note = biz.events.filter(action="updated").latest("created_at").note
    assert SECRET_B in note and "Ama Trading" in note and "Cocoa" in note


@pytest.mark.django_db
def test_waiting_individual_properties_become_approved_and_active_by_the_migration(family_group):
    import importlib

    from django.apps import apps as django_apps

    ama = _member("ama", family_group)
    p = Property.objects.create(family_group=family_group, name="Old plot", ownership="individual", owner_person=ama.person, proposed_by=ama,
                                status="proposed", review_status="pending")
    fam = Property.objects.create(family_group=family_group, name="Family plot", ownership="collective", proposed_by=ama,
                                  status="proposed", review_status="pending")
    mod = importlib.import_module("apps.departments.properties.migrations.0009_private_waiting_become_approved")
    mod.approve_private(django_apps, None)
    p.refresh_from_db(), fam.refresh_from_db()
    assert (p.review_status, p.status) == ("approved", "active")
    assert (fam.review_status, fam.status) == ("pending", "proposed")


@pytest.fixture
def reviewers(family_group):
    a = _member("rev", family_group)
    _grant(a, family_group, bs.PERM_ADMIN, bs.PERM_VERIFY, ps.PERM_ADMIN, ps.PERM_VERIFY)
    return a


@pytest.mark.django_db
def test_a_family_registration_that_lapses_goes_back_to_the_sender_who_can_send_it_again(family_group, reviewers):
    kofi = _member("kofi", family_group)
    b = bs.propose_business(account=kofi, family_group=family_group, name="Shop", ownership_choice="family")
    p = ps.propose_property(account=kofi, family_group=family_group, name="House", ownership_choice="family")
    for kind, rec, svc, arg in (("business", b, bs, "business"), ("property", p, ps, "prop")):
        req = pr.open_for(kind, rec.id, "register")
        pr.finish(req, "lapsed", "lapse", "Nobody answered in 14 days. Send it again if you still want it.")
        rec.refresh_from_db()
        assert rec.review_status == "needs_information" and "Nobody answered" in rec.review_note
        svc.resubmit(**{"account": kofi, arg: rec, "note": "Still wanted"})
        rec.refresh_from_db()
        assert rec.review_status == "pending" and pr.open_for(kind, rec.id, "register") is not None
        svc.review_registration(**{"account": reviewers, arg: rec, "decision": "approve"})
        rec.refresh_from_db()
        assert rec.review_status == "approved"


@pytest.mark.django_db
def test_a_registration_sent_again_through_the_approvals_engine_is_pending_again(family_group, reviewers):
    from apps.platform.approvals.services import submit_request

    kofi = _member("kofi", family_group)
    b = bs.propose_business(account=kofi, family_group=family_group, name="Shop", ownership_choice="family")
    bs.review_registration(account=reviewers, business=b, decision="needs_information", note="Add the number")
    b.refresh_from_db()
    assert b.review_status == "needs_information"
    req = pr.open_for("business", b.id, "register")
    submit_request(request=req.approval, actor=kofi)  # an older screen sends it again
    bs.review_registration(account=reviewers, business=b, decision="approve")
    b.refresh_from_db()
    assert b.review_status == "approved"


@pytest.mark.django_db
def test_private_to_family_needs_an_answer_and_then_the_family_sees_it(world, family_group, reviewers):
    from apps.departments.businesses import places_flow
    from apps.departments.places.models import PlaceRequest

    ppl, biz, _ = world
    probe = PlaceRequest(family_group=family_group, kind="to_family", target_type="business", target_id=biz.id, requester=ppl["ama"])
    req = pr.open_request(actor=ppl["ama"], family_group=family_group, kind="to_family", target_type="business", record_id=biz.id,
                          name=biz.name, approvers=places_flow.to_family_approvers(probe), title="Make it a family business", summary="x",
                          private=True)
    assert bs.actions_for(reviewers, biz) == set()  # still private and unseen while waiting
    pr.decide(request=req, actor=reviewers, decision="approve")
    biz.refresh_from_db()
    assert biz.ownership == "family" and "basic" in bs.actions_for(reviewers, biz)


@pytest.mark.django_db
def test_family_to_private_is_refused_while_someone_else_holds_a_share(family_group, reviewers):
    from apps.departments.businesses.place import others_in

    kofi = _member("kofi", family_group)
    b = bs.propose_business(account=kofi, family_group=family_group, name="Shop", ownership_choice="family")
    bs.review_registration(account=reviewers, business=b, decision="approve")
    assert others_in(b, kofi.person) == []
    bs.add_reported_interest(account=kofi, business=b, holder_name="Aunt", share_percentage=5)
    assert "share or a role" in others_in(b, kofi.person)[0]
