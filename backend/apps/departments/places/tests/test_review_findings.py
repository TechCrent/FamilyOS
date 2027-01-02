"""What the security review of private and family places found, each as it would really happen."""

import datetime
import importlib

import pytest
from django.apps import apps as django_apps
from django.utils import timezone

from apps.departments.businesses import services as bs
from apps.departments.businesses.models import Business, BusinessMember
from apps.departments.finance import area_money
from apps.departments.finance import changes as fin_changes
from apps.departments.finance import services as fin
from apps.departments.finance.models import FinancialAccessGrant, FinancialEntity
from apps.departments.places import asking, handover, successors
from apps.departments.places import requests as pr
from apps.departments.places.daily import places_daily
from apps.departments.places.models import Handover, PlaceRequest
from apps.departments.properties import services as ps
from apps.departments.properties.models import Property
from apps.platform.approvals import escalation
from apps.platform.approvals.models import ApprovalRequest
from apps.platform.common.exceptions import PermissionDeniedError
from apps.platform.notifications.models import Notification

from .test_handover import stand_in  # noqa: F401

SECRET = "Ada Secret Shop"


def _reviewer(account, family_group):
    from apps.departments.properties.tests.test_property_stage1 import _grant

    _grant(account, family_group, bs.PERM_ADMIN, bs.PERM_VERIFY, ps.PERM_ADMIN, ps.PERM_VERIFY)


@pytest.fixture
def shop(folks, family_group):
    return bs.propose_business(account=folks["ada"], family_group=family_group, name=SECRET, ownership_choice="private")


@pytest.fixture
def book(folks, family_group, shop):
    b = area_money.set_book(actor=folks["ada"], family=family_group, kind="business", area_id=shop.id, create=True)  # no fund rights needed
    shop.refresh_from_db()
    return b


@pytest.mark.django_db
def test_an_unanswered_private_request_never_tells_the_console(folks, family_group, shop):
    i = bs.add_reported_interest(account=folks["ada"], business=shop, holder_person=folks["esi"].person, share_percentage=20)
    req = pr.open_for("business_interest", i.id, "claim")
    assert req.private
    Notification.objects.all().delete()
    now = timezone.now()
    ApprovalRequest.objects.filter(id=req.approval_id).update(created_at=now - datetime.timedelta(days=6))
    assert not req.approval.assignments.filter(assignee=folks["console"]).exists()
    for days in (0, 2, 4):
        escalation.escalate_waiting(now + datetime.timedelta(days=days))
    assert not Notification.objects.filter(recipient=folks["console"]).exists()
    assert Notification.objects.filter(recipient=folks["esi"]).exists()


@pytest.mark.django_db
def test_a_private_business_has_private_money_its_owner_changes_alone(folks, family_group, shop, book):
    assert book.is_personal and book.owner_person_id == folks["ada"].person_id and book.entity_type == "business"
    assert area_money.group_of(book) == "businesses"
    assert not fin.access_of(folks["console"], book).summary and book not in fin.visible_entities(account=folks["kofi"], family_group=family_group)
    till = fin.add_account(actor=folks["ada"], entity=book, name="Till", account_type="cash")
    c = fin_changes.ask(actor=folks["ada"], family_group=family_group, kind="delete", target_type="account", target_id=till.id, reason="Not needed")
    assert c.status == "done" and c.approval_id is None and c.private_book
    assert not Notification.objects.filter(recipient=folks["console"]).exists()
    assert not fin_changes.may_restore(folks["console"], c) and fin_changes.may_restore(folks["ada"], c)


@pytest.mark.django_db
def test_its_book_freezes_and_goes_with_it(folks, family_group, shop, book):
    FinancialAccessGrant.objects.create(entity=book, account=folks["yaw"], access_level="manage")
    successors.set_line(account=folks["ada"], family_group=family_group, person_ids=[str(folks["kofi"].person_id)])
    handover.begin(family_group, folks["ada"].person, "left")
    assert not fin.access_of(folks["yaw"], book).manage
    Handover.objects.update(starts_at=timezone.now() - datetime.timedelta(hours=1))
    places_daily()
    handover.accept(account=folks["kofi"], handover_id=Handover.objects.get().id)
    book.refresh_from_db()
    assert fin.access_of(folks["kofi"], book).owner and not fin.access_of(folks["ada"], book).summary


@pytest.mark.django_db
def test_family_and_private_money_follow_the_business(folks, family_group, shop, book):
    _reviewer(folks["esi"], family_group)
    req = asking.ask(actor=folks["ada"], family_group=family_group, kind="to_family", target_type="business", target_id=shop.id, reason="We share it")
    pr.decide(request=req, actor=folks["esi"], decision="approve")
    shop.refresh_from_db(), book.refresh_from_db()
    assert shop.ownership == "family" and not book.is_personal and fin.access_of(folks["ada"], book).manage
    # Back to private: not while somebody else can see its money.
    g = FinancialAccessGrant.objects.create(entity=book, account=folks["yaw"], access_level="view")
    assert not asking.options(actor=folks["ada"], family_group=family_group, kind="to_private", target_type="business", target_id=shop.id)["allowed"]
    g.is_archived = True
    g.save()
    assert asking.options(actor=folks["ada"], family_group=family_group, kind="to_private", target_type="business", target_id=shop.id)["allowed"]


@pytest.mark.django_db
def test_an_answer_that_comes_during_a_hold_changes_nothing(folks, family_group, shop):
    _reviewer(folks["esi"], family_group)
    req = asking.ask(actor=folks["ada"], family_group=family_group, kind="to_family", target_type="business", target_id=shop.id, reason="We share it")
    handover.begin(family_group, folks["ada"].person, "illness")
    pr.decide(request=req, actor=folks["esi"], decision="approve")
    shop.refresh_from_db(), req.refresh_from_db()
    assert shop.ownership == "private" and req.status == PlaceRequest.Status.LAPSED


@pytest.mark.django_db
def test_at_18_the_young_person_runs_it_and_the_guardian_no_longer_does(folks, family_group, monkeypatch):
    kid, esi = folks["kid"], folks["esi"]
    monkeypatch.setattr("apps.departments.finance.services.is_guardian_of", lambda a, child, fg: a.id == esi.id and child.id == kid.person_id)
    b = bs.propose_business(account=esi, family_group=family_group, name="Kid's stall", ownership_choice="private", owner_person=kid.person)
    assert "owner" in bs.actions_for(esi, b) and "manage" not in bs.actions_for(kid, b)
    places_daily()
    assert "owner" in bs.actions_for(esi, b)  # still a child: nothing moves
    kid.person.date_of_birth = datetime.date.today().replace(year=datetime.date.today().year - 19)
    kid.person.save()
    places_daily()
    b = Business.objects.get(id=b.id)
    assert "owner" in bs.actions_for(kid, b) and bs.actions_for(esi, b) == set()
    # Somebody they add as an owner themselves stays.
    bs.add_member(account=kid, business=b, member=folks["yaw"], role="owner")
    places_daily()
    assert BusinessMember.objects.filter(business=b, account=folks["yaw"], ended_at__isnull=True).exists()


@pytest.mark.django_db
def test_a_child_registers_nothing_private_and_names_nobody(folks, family_group):
    with pytest.raises(PermissionDeniedError):
        bs.propose_business(account=folks["kid"], family_group=family_group, name="Stall", ownership_choice="private")
    with pytest.raises(PermissionDeniedError):
        successors.set_line(account=folks["kid"], family_group=family_group, person_ids=[str(folks["esi"].person_id)])


@pytest.mark.django_db
def test_with_no_other_adult_the_console_chooses_alone(folks, family_group, shop):
    handover.begin(family_group, folks["ada"].person, "left")
    from apps.departments.families.models import FamilyMembership

    keep = {folks["ada"].person_id, folks["nana"].person_id}
    FamilyMembership.objects.filter(family_group=family_group).exclude(person_id__in=keep).update(status="inactive")
    Handover.objects.update(starts_at=timezone.now() - datetime.timedelta(hours=1))
    places_daily()
    h = Handover.objects.get()
    assert h.status == Handover.Status.CHOOSING
    handover.choose(account=folks["console"], handover_id=h.id, person_id=str(folks["nana"].person_id))
    shop.refresh_from_db()
    assert shop.owner_person_id == folks["nana"].person_id


@pytest.mark.django_db
def test_only_whoever_runs_it_makes_it_private_and_not_over_another_owner(folks, family_group):
    _reviewer(folks["esi"], family_group)
    b = bs.propose_business(account=folks["kofi"], family_group=family_group, name="Family shop", ownership_choice="family")
    bs.review_registration(account=folks["esi"], business=b, decision="approve")
    with pytest.raises(PermissionDeniedError):  # nana holds the console but doesn't run this one
        asking.options(actor=folks["nana"], family_group=family_group, kind="to_private", target_type="business", target_id=b.id)
    bs.add_member(account=folks["kofi"], business=b, member=folks["yaw"], role="owner")
    assert not asking.options(actor=folks["kofi"], family_group=family_group, kind="to_private", target_type="business", target_id=b.id)["allowed"]


@pytest.mark.django_db
def test_an_older_business_is_marked_as_family_at_once(folks, family_group):
    b = bs.propose_business(account=folks["kofi"], family_group=family_group, name="Old shop")
    Business.objects.filter(id=b.id).update(review_status="approved", status="active")
    PlaceRequest.objects.all().delete()
    done = asking.ask(actor=folks["kofi"], family_group=family_group, kind="to_family", target_type="business", target_id=b.id)
    b.refresh_from_db()
    assert b.ownership == "family" and done.status == PlaceRequest.Status.DONE


@pytest.mark.django_db
def test_the_migration_gives_owners_only_to_books_made_for_a_private_property(folks, family_group):
    ada = folks["ada"].person

    def entity(kind):
        return FinancialEntity.objects.create(family_group=family_group, name=kind, entity_type=kind, status="active")

    own, fund, fam = entity("property"), entity("family_fund"), entity("property")
    for n, (e, o) in enumerate(((own, "individual"), (fund, "individual"), (fam, "collective"))):
        Property.objects.create(family_group=family_group, name=f"P{n}", ownership=o, owner_person=ada, status="active", review_status="approved",
                                finance_entity_id=e.id)
    importlib.import_module("apps.departments.places.migrations.0002_private_books_have_owners").run(django_apps, None)
    for e in (own, fund, fam):
        e.refresh_from_db()
    assert (own.owner_person, fund.owner_person, fam.owner_person) == (ada, None, None)


@pytest.mark.django_db
def test_text_that_is_not_text_is_refused_in_plain_words(folks, family_group, shop):
    from rest_framework.test import APIClient

    c = APIClient(SERVER_NAME="localhost")
    c.force_authenticate(folks["ada"])
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    for body in ({"kind": ["delete"], "target_type": {"a": 1}, "target_id": 5}, {"kind": "to_family", "target_type": "business", "target_id": str(shop.id), "reason": ["x"]}):
        assert c.post("/api/v1/places/requests/", body, format="json").status_code in (400, 403)




@pytest.mark.django_db
def test_the_console_shows_and_answers_what_its_holder_is_asked_but_never_a_private_one(folks, family_group, shop):
    from apps.platform.approvals.depth import waiting_for

    console, nana = folks["console"], folks["nana"]  # nana holds the console
    _reviewer(nana, family_group)
    Notification.objects.all().delete()
    b = bs.propose_business(account=folks["kofi"], family_group=family_group, name="Family shop", ownership_choice="family")
    req = pr.open_for("business", b.id)
    for a in (console, nana):
        assert waiting_for(a, family_group).filter(id=req.approval_id).exists()
    told = Notification.objects.filter(recipient__in=[console, nana], source_object_id=str(req.approval_id))
    assert told.count() == 1  # one person, one notice
    pr.reassign(req)
    assert req.approval.assignments.filter(is_active=True, assignee=console).exists()
    bs.review_registration(account=console, business=b, decision="approve")  # the button the console shows works
    b.refresh_from_db()
    assert b.review_status == "approved" and not waiting_for(nana, family_group).filter(id=req.approval_id).exists()
    i = bs.add_reported_interest(account=folks["ada"], business=shop, holder_person=nana.person, share_percentage=20)
    private = pr.open_for("business_interest", i.id, "claim")
    assert waiting_for(nana, family_group).filter(id=private.approval_id).exists()
    assert not waiting_for(console, family_group).filter(id=private.approval_id).exists()


@pytest.mark.django_db
def test_nobody_adds_a_mortgage_to_a_property_on_hold(folks, family_group):
    flat = Property.objects.create(family_group=family_group, name="Flat", ownership="individual", owner_person=folks["ada"].person,
                                   review_status="approved", status="active")
    ps.grant_access(account=folks["ada"], prop=flat, grantee=folks["esi"], actions=["view"], purpose="Helps")
    handover.begin(family_group, folks["ada"].person, "death")
    with pytest.raises(PermissionDeniedError, match="on hold"):
        ps.record_encumbrance(account=folks["esi"], prop=flat, kind="mortgage", description="A loan")
    # A leak can't wait: a repair may still be reported.
    assert ps.report_maintenance(account=folks["esi"], prop=flat, category="plumbing", description="Burst pipe")


@pytest.mark.django_db
def test_a_caretaker_is_not_replaced_when_the_owner_recovers_at_that_moment(folks, family_group, monkeypatch):
    flat = Property.objects.create(family_group=family_group, name="Flat", ownership="individual", owner_person=folks["ada"].person,
                                   review_status="approved", status="active")
    h = handover.begin(family_group, folks["ada"].person, "illness")[0]
    Handover.objects.filter(id=h.id).update(status="caretaker", to_person=folks["kofi"].person)
    real = successors.eligible

    def recovers_meanwhile(person, family):
        if person.id == folks["kofi"].person_id:
            Handover.objects.filter(id=h.id).update(status="cancelled")
            return False
        return real(person, family)

    monkeypatch.setattr(successors, "eligible", recovers_meanwhile)
    handover.advance()
    h.refresh_from_db()
    assert h.status == "cancelled" and h.offered_to is None and flat.pk
