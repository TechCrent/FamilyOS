"""What a hold, a caretaker, a guardian and a child owner may do with a real private business and property."""

import datetime
from decimal import Decimal

import pytest

from apps.departments.businesses import places_flow
from apps.departments.businesses import services as bs
from apps.departments.places import asking, handover, successors
from apps.departments.places import requests as pr
from apps.departments.places.models import Handover
from apps.departments.properties import services as ps
from apps.departments.properties.allowed import maintenance_allowed, payment_allowed
from apps.departments.properties.presenters import detail
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .test_handover import stand_in  # noqa: F401

TODAY = datetime.date.today()


@pytest.fixture
def owned(folks, family_group):
    ada, kofi = folks["ada"], folks["kofi"]
    shop = bs.propose_business(account=ada, family_group=family_group, name="Ada's shop", ownership_choice="private")
    flat = ps.propose_property(account=ada, family_group=family_group, name="Ada's flat", ownership_choice="private")
    ps.grant_access(account=ada, prop=flat, grantee=folks["yaw"], actions=["tenants", "maintenance"], purpose="Helps")
    successors.set_line(account=ada, family_group=family_group, person_ids=[str(kofi.person_id)])
    return shop, flat


def _ill(folks, family_group):
    for h in handover.begin(family_group, folks["ada"].person, "illness"):
        assert h.status == Handover.Status.OFFERED


@pytest.mark.django_db
def test_on_hold_everybody_only_looks(folks, family_group, owned):
    shop, flat = owned
    _ill(folks, family_group)
    assert ps.actions_for(folks["yaw"], flat) == {"basic", "view"}
    assert ps.actions_for(folks["ada"], flat) == {"basic", "view"}
    assert all(a == "basic" or a.startswith("read:") for a in bs.actions_for(folks["ada"], shop))
    assert ps.actions_for(folks["kofi"], flat) == set()  # offered, not accepted yet
    for kind, rec in (("business", shop), ("property", flat)):
        with pytest.raises(ValidationPlatformError):
            asking.options(actor=folks["ada"], family_group=family_group, kind="delete", target_type=kind, target_id=rec.id)


@pytest.mark.django_db
def test_a_caretaker_keeps_rent_and_repairs_going_alone_but_never_owns_shares_or_deletes(folks, family_group, owned):
    shop, flat = owned
    kofi = folks["kofi"]
    _ill(folks, family_group)
    for h in Handover.objects.all():
        handover.accept(account=kofi, handover_id=h.id)
    acts = ps.actions_for(kofi, flat)
    assert {"tenants", "finance", "maintenance"} <= acts and "owner" not in acts
    acts_b = bs.actions_for(kofi, shop)
    assert "edit:contracts" in acts_b and not {"manage", "owner", "edit:ownership", "edit:governance", "edit:registry"} & acts_b
    # Rent they took themselves, and a repair over the limit: nobody else is there to say yes.
    t = ps.create_tenancy(account=kofi, prop=flat, tenant_name="Tenant", rent_amount="500", frequency="monthly", starts_on=TODAY)
    ps.change_tenancy(account=kofi, tenancy=t, action="activate")
    p = ps.record_payment(account=kofi, tenancy=t, amount="500", paid_on=TODAY)
    assert payment_allowed(kofi, p, acts) == ["accept", "reject"]
    assert "caretaker alone" in ps.verify_payment(account=kofi, payment=p, accept=True).verify_note
    r = ps.report_maintenance(account=kofi, prop=flat, category="plumbing", description="Leak")
    ps.plan_maintenance(account=kofi, request=r, estimated_cost="9000")
    r.refresh_from_db()
    assert "approve" in maintenance_allowed(kofi, r, acts)
    assert ps.approve_maintenance(account=kofi, request=r).approved_cost == Decimal("9000")
    assert r.approval_level == "caretaker"
    with pytest.raises(PermissionDeniedError):
        ps.grant_access(account=kofi, prop=flat, grantee=folks["esi"], actions=["view"], purpose="x")
    with pytest.raises(PermissionDeniedError):
        asking.options(actor=kofi, family_group=family_group, kind="delete", target_type="property", target_id=flat.id)
    # Recovered: the owner has everything back and the caretaker nothing.
    handover.end(family_group, folks["ada"].person, ["illness"])
    assert "owner" in ps.actions_for(folks["ada"], flat) and ps.actions_for(kofi, flat) == set() and bs.actions_for(kofi, shop) == set()


@pytest.mark.django_db
def test_a_child_owner_sees_no_amounts_and_the_guardian_runs_it_alone(folks, family_group, monkeypatch):
    kid, esi = folks["kid"], folks["esi"]
    monkeypatch.setattr("apps.departments.finance.services.is_guardian_of", lambda a, child, fg: a.id == esi.id and child.id == kid.person_id)
    plot = ps.propose_property(account=esi, family_group=family_group, name="Kid's plot", ownership_choice="private", owner_person=kid.person)
    seen = detail(plot, ps.actions_for(kid, plot), kid)
    assert seen["name"] == "Kid's plot" and "valuations" not in seen and "tenancies" not in seen
    t = ps.create_tenancy(account=esi, prop=plot, tenant_name="Tenant", rent_amount="500", frequency="monthly", starts_on=TODAY)
    ps.change_tenancy(account=esi, tenancy=t, action="activate")
    p = ps.record_payment(account=esi, tenancy=t, amount="500", paid_on=TODAY)
    assert "guardian alone" in ps.verify_payment(account=esi, payment=p, accept=True).verify_note


@pytest.mark.django_db
def test_approving_what_was_sent_back_never_rejects_it(folks, family_group):
    b = bs.propose_business(account=folks["ada"], family_group=family_group, name="Family shop", ownership_choice="family")
    reviewer = folks["console"]
    places_flow.decide_registration(b, reviewer, "needs_information", "Add the number")
    b.refresh_from_db()
    assert b.review_status == "needs_information"
    with pytest.raises(ValidationPlatformError):
        places_flow.decide_registration(b, reviewer, "approve", "")
    b.refresh_from_db()
    assert b.review_status == "needs_information" and pr.open_for("business", b.id, "register") is not None
    places_flow.decide_registration(b, reviewer, "reject", "No")
    b.refresh_from_db()
    assert b.review_status == "rejected"


@pytest.mark.django_db
def test_moved_out_ends_the_link_once_and_checks_the_date(folks, family_group, owned):
    from apps.departments.households.models import Household, HouseholdProperty
    from apps.departments.properties.place_fields import moved_out

    _, flat = owned
    ada = folks["ada"]
    home = Household.objects.create(family_group=family_group, name="Ada's home", created_by=ada)
    link = HouseholdProperty.objects.create(household=home, property=flat, starts_on=TODAY - datetime.timedelta(days=9))
    acts = ps.actions_for(ada, flat)
    for bad in ("nonsense", str(TODAY + datetime.timedelta(days=3))):
        with pytest.raises(ValidationPlatformError):
            moved_out(account=ada, prop=flat, acts=acts, ended_on=bad)
    with pytest.raises(PermissionDeniedError):
        moved_out(account=folks["yaw"], prop=flat, acts=ps.actions_for(folks["yaw"], flat), ended_on=str(TODAY))
    moved_out(account=ada, prop=flat, acts=acts, ended_on=str(TODAY))
    link.refresh_from_db()
    assert link.ended_on == TODAY


@pytest.mark.django_db
def test_removing_a_circle_person_ends_their_place_in_a_private_business(folks, family_group, owned):
    from apps.departments.businesses.models import BusinessMember
    from apps.departments.circle.services import end_private_shares, shared_with

    shop, _ = owned
    m = BusinessMember.objects.create(business=shop, account=folks["ama"], role="staff", appointed_by=folks["ada"])
    assert shared_with(folks["ama"]) == []  # the console is never told
    end_private_shares(folks["console"], folks["ama"])
    m.refresh_from_db()
    assert m.ended_at is not None
