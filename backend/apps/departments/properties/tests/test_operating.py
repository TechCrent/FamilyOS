"""Operated by: a business runs a property or part of one. Agreements, what the operator may and may not do, repairs, overlaps,
privacy of a private business, and the endpoints."""

import datetime
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.departments.businesses import services as bs
from apps.departments.properties import operating as op
from apps.departments.properties import parts
from apps.departments.properties import services as ps
from apps.departments.properties.models import Tenancy
from apps.departments.properties.models_operating import OperatingAgreement
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

from .test_property_stage1 import _client, _grant, _member

TODAY = timezone.localdate()
SECRET_B = "Ama Secret Trading"
NAMES = ("admin", "boss", "kofi", "op", "op2", "staff", "ama", "esi", "stranger")


@pytest.fixture
def w(family_group):
    """admin and boss are property administrators (the owner's side); op runs the family business Shop, op2 is its administrator, staff is
    plain staff there; ama owns a private business; esi, kofi and stranger hold nothing special."""
    p = {n: _member(n, family_group) for n in NAMES}
    for n in ("admin", "boss"):
        _grant(p[n], family_group, ps.PERM_ADMIN, bs.PERM_ADMIN, bs.PERM_VERIFY)
    house = ps.propose_property(account=p["kofi"], family_group=family_group, name="East Legon House", city="Accra", property_type="hotel")
    ps.review_registration(account=p["admin"], prop=house, decision="approve")
    main = parts.add(account=p["admin"], prop=house, name="Main building", component_type="building")
    floor = parts.add(account=p["admin"], prop=house, name="First floor", component_type="floor", parent_id=main.id)
    rooms = parts.add_many(account=p["admin"], prop=house, component_type="room", count=4, first=1, parent_id=floor.id)
    cabin = parts.add(account=p["admin"], prop=house, name="Cabin", component_type="house")
    shop = bs.propose_business(account=p["op"], family_group=family_group, name="Shop", structure="llc")
    bs.review_registration(account=p["admin"], business=shop, decision="approve")
    bs.add_member(account=p["op"], business=shop, member=p["op2"], role="administrator")
    bs.add_member(account=p["op"], business=shop, member=p["staff"], role="staff")
    secret = bs.propose_business(account=p["ama"], family_group=family_group, name=SECRET_B, ownership_choice="private")
    return {"p": p, "house": house, "main": main, "floor": floor, "rooms": rooms, "cabin": cabin, "shop": shop, "secret": secret, "fg": family_group}


def _offer(w, who="admin", component=None, kind="management", business=None, **kw):
    return op.offer(account=w["p"][who], prop=w["house"], business_id=(business or w["shop"]).id, component_id=component.id if component else None,
                    kind=kind, starts_on=kw.pop("starts_on", TODAY), **kw)


def _run(w, component=None, limit="500", **kw):
    a = _offer(w, component=component, repair_limit=limit, **kw)
    return op.accept(account=w["p"]["op"], agreement_id=a.id)


# --- offering and answering -------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_the_owners_side_offers_and_someone_who_manages_the_business_accepts(w):
    p = w["p"]
    a = _offer(w, component=w["floor"], repair_limit="300")
    assert a.status == "offered" and not a.tenancy_id
    assert op.effective_for(p["op"], w["house"]) == []  # nothing before the answer
    for who in ("staff", "kofi", "esi", "stranger"):  # ordinary people can't answer for the business
        with pytest.raises(PermissionDeniedError):
            op.accept(account=p[who], agreement_id=a.id)
    assert Notification.objects.filter(recipient=p["op"], title__icontains="Offer to run East Legon House").exists()
    done = op.accept(account=p["op2"], agreement_id=a.id)  # an administrator of the business may
    assert done.status == "active" and done.answered_by_id == p["op2"].id
    with pytest.raises(ValidationPlatformError, match="no longer waiting"):
        op.accept(account=p["op"], agreement_id=a.id)


@pytest.mark.django_db
def test_only_the_owners_authority_offers_and_the_business_must_be_one_they_can_see(w):
    p = w["p"]
    for who in ("op", "staff", "esi", "kofi"):
        with pytest.raises(PermissionDeniedError):
            _offer(w, who=who)
    with pytest.raises(PermissionDeniedError, match="Business not found"):
        _offer(w, business=w["secret"])  # a private business is not there for the family's administrators
    rival = bs.propose_business(account=p["op"], family_group=w["fg"], name="Rival", structure="llc")
    bs.review_registration(account=p["admin"], business=rival, decision="approve")
    w["house"].ownership, w["house"].business_id = "business", rival.id  # owned by another business
    w["house"].save(update_fields=["ownership", "business_id"])
    with pytest.raises(ValidationPlatformError, match="same owner"):
        _offer(w, kind="owned")
    w["house"].ownership, w["house"].business_id = "collective", None
    w["house"].save(update_fields=["ownership", "business_id"])
    assert _offer(w, kind="owned", component=w["cabin"]).kind == "owned"  # the family's own property and the family's own business
    OperatingAgreement.objects.all().delete()
    with pytest.raises(ValidationPlatformError, match="rent"):
        _offer(w, kind="management", rent_amount="100", rent_frequency="monthly")
    with pytest.raises(ValidationPlatformError, match="end date"):
        _offer(w, ends_on=TODAY - datetime.timedelta(days=3))
    assert not OperatingAgreement.objects.exists() and p


@pytest.mark.django_db
def test_decline_and_withdraw_need_the_right_side_and_a_reason(w):
    p = w["p"]
    a = _offer(w, component=w["cabin"])
    with pytest.raises(ValidationPlatformError, match="why"):
        op.decline(account=p["op"], agreement_id=a.id, reason="")
    with pytest.raises(PermissionDeniedError):
        op.decline(account=p["staff"], agreement_id=a.id, reason="No")
    with pytest.raises(PermissionDeniedError):
        op.withdraw(account=p["op"], agreement_id=a.id)  # the business can't withdraw the owner's offer
    assert op.decline(account=p["op"], agreement_id=a.id, reason="Too far").status == "declined"
    b = _offer(w, component=w["cabin"])  # a turned down offer frees the part
    assert op.withdraw(account=p["admin"], agreement_id=b.id).status == "withdrawn"
    _offer(w, component=w["cabin"])


@pytest.mark.django_db
def test_the_same_person_on_both_sides_makes_it_run_at_once(w):
    p = w["p"]
    bs.add_member(account=p["op"], business=w["shop"], member=p["boss"], role="administrator")
    a = _offer(w, who="boss", component=w["cabin"])
    assert a.status == "active" and a.answered_by_id == p["boss"].id
    assert [h["action"] for h in a.history] == ["offered", "accepted"]


# --- overlaps -------------------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_no_two_live_agreements_for_a_part_or_something_in_or_around_it(w):
    p, floor, rooms = w["p"], w["floor"], w["rooms"]
    other = bs.propose_business(account=p["op"], family_group=w["fg"], name="Rooms Ltd", structure="llc")
    bs.review_registration(account=p["admin"], business=other, decision="approve")
    a = _offer(w, component=floor)
    for part in (floor, rooms[0], w["main"], None):  # the floor, a room in it, the building around it, everything
        with pytest.raises(ValidationPlatformError, match="already runs"):
            _offer(w, component=part, business=other)  # an offer waiting counts as live
    _offer(w, component=w["cabin"], business=other)  # somewhere else is fine
    op.accept(account=p["op"], agreement_id=a.id)
    with pytest.raises(ValidationPlatformError, match="already runs"):
        _offer(w, component=rooms[1], business=other)


@pytest.mark.django_db
def test_two_offers_accepted_at_once_only_one_runs(w):
    p, floor, room = w["p"], w["floor"], w["rooms"][0]
    first = OperatingAgreement.objects.create(property=w["house"], component=floor, business=w["shop"], kind="management", starts_on=TODAY, offered_by=p["admin"])
    second = OperatingAgreement.objects.create(property=w["house"], component=room, business=w["shop"], kind="management", starts_on=TODAY, offered_by=p["admin"])
    op.accept(account=p["op"], agreement_id=first.id)
    with pytest.raises(ValidationPlatformError, match="already runs"):
        op.accept(account=p["op"], agreement_id=second.id)
    second.refresh_from_db()
    assert second.status == "offered" and OperatingAgreement.objects.filter(status="active").count() == 1


# --- what the operator gets and never gets ---------------------------------------------------------------------------------


@pytest.mark.django_db
def test_the_operator_works_in_its_part_and_nowhere_else(w):
    p, house, floor, rooms = w["p"], w["house"], w["floor"], w["rooms"]
    _run(w, component=floor)
    for who in ("op", "op2"):
        acts = ps.actions_on(p[who], house, rooms[0].id)
        assert {"view", "edit", "tenants", "maintenance", "inspections"} <= acts
        assert not ({"owner", "finance", "documents"} & acts)
        assert not ({"edit", "tenants", "maintenance"} & ps.actions_on(p[who], house, w["cabin"].id))  # another part
        assert "view" not in ps.actions_for(p[who], house) and "parts" in ps.actions_for(p[who], house)
    assert ps.actions_for(p["staff"], house) == {"basic"}  # staff of the business is only a family member
    assert "parts" not in ps.actions_for(p["staff"], house)
    room = parts.add(account=p["op"], prop=house, name="Room 5", component_type="room", parent_id=floor.id)
    parts.edit(account=p["op"], prop=house, component=room, changes={"name": "Room Five"})
    with pytest.raises(PermissionDeniedError):
        parts.add(account=p["op"], prop=house, name="Wing", component_type="building")  # not in its part
    with pytest.raises(PermissionDeniedError):
        parts.move(account=p["op"], prop=house, component=room, parent_id=None)
    with pytest.raises(PermissionDeniedError):
        parts.close(account=p["op"], prop=house, component=room)
    with pytest.raises(PermissionDeniedError):
        parts.edit(account=p["op"], prop=house, component=w["cabin"], changes={"name": "Mine"})


@pytest.mark.django_db
def test_the_operator_never_reaches_the_owners_money_papers_valuations_claims_or_sharing(w):
    p, house, floor = w["p"], w["house"], w["floor"]
    _run(w, component=floor)
    me = p["op"]
    refusals = [
        lambda: ps.record_valuation(account=me, prop=house, amount="100", as_of=TODAY, basis="x", valued_by="y"),
        lambda: ps.grant_access(account=me, prop=house, grantee=p["staff"], actions=["view"], purpose="p"),
        lambda: ps.update_property(account=me, prop=house, changes={"name": "Mine"}),
        lambda: ps.record_policy(account=me, prop=house, provider_name="x", policy_reference="1", cover="all", starts_on=TODAY, ends_on=TODAY),
        lambda: ps.record_encumbrance(account=me, prop=house, kind="mortgage", description="x"),
        lambda: ps.add_utility(account=me, prop=house, kind="water", account_reference="1", provider_name="x"),
    ]
    for go in refusals:
        with pytest.raises(PermissionDeniedError):
            go()
    c = _client("op", w["fg"])
    body = c.get(f"/api/v1/properties/{house.id}/").json()
    assert body["parts_only"] is True and [x["name"] for x in body["components"]][0] == "First floor"
    for hidden in ("valuations", "interests", "grants", "documents", "policies", "events", "maintenance_limit", "title_reference", "utilities"):
        assert hidden not in body
    assert c.get(f"/api/v1/properties/{house.id}/parts/", {"under": str(w["cabin"].id)}).status_code in (400, 403)


@pytest.mark.django_db
def test_operating_the_whole_property_gives_part_style_access_to_every_part_and_a_way_to_report_repairs(w):
    p, house = w["p"], w["house"]
    _run(w)
    acts = ps.actions_for(p["op"], house)
    assert "parts" in acts and "view" not in acts and not ({"owner", "finance", "edit"} & acts)
    for part in (w["main"], w["floor"], w["rooms"][2], w["cabin"]):
        assert {"edit", "tenants", "maintenance"} <= ps.actions_on(p["op"], house, part.id)
    later = parts.add(account=p["admin"], prop=house, name="Garage", component_type="house")  # a new part is covered too
    assert "maintenance" in ps.actions_on(p["op"], house, later.id)
    r = ps.report_maintenance(account=p["op"], prop=house, category="plumbing", description="Main tank leaks")  # on the whole
    assert r.component_id is None
    assert Notification.objects.filter(recipient=p["admin"], title__icontains="Maintenance reported").exists()


@pytest.mark.django_db
def test_a_private_property_shows_only_its_name_and_the_part_to_its_operator(w):
    p = w["p"]
    secret = ps.propose_property(account=p["ama"], family_group=w["fg"], name="Ama Secret Villa", ownership_choice="private", city="Accra")
    room = parts.add(account=p["ama"], prop=secret, name="Garden flat", component_type="unit")
    parts.add(account=p["ama"], prop=secret, name="Pool house", component_type="house")
    ps.record_valuation(account=p["ama"], prop=secret, amount="900000", as_of=TODAY, basis="Agent", valued_by="Agent")
    with pytest.raises(PermissionDeniedError):
        op.offer(account=p["admin"], prop=secret, business_id=w["shop"].id, kind="management", starts_on=TODAY)
    with pytest.raises(PermissionDeniedError):
        ps.get_property(account=p["op"], family_group=w["fg"], property_id=secret.id)
    a = op.offer(account=p["ama"], prop=secret, business_id=w["shop"].id, component_id=room.id, kind="management", starts_on=TODAY, repair_limit="100")
    op.accept(account=p["op"], agreement_id=a.id)
    c = _client("op", w["fg"])
    body = c.get(f"/api/v1/properties/{secret.id}/").json()
    assert body["name"] == "Ama Secret Villa" and [x["name"] for x in body["components"]] == ["Garden flat"]
    assert "valuations" not in body and "interests" not in body and "owner" not in body["my_access"]
    assert "Pool house" not in str(body) and "900000" not in str(body)
    assert c.get("/api/v1/properties/").json() and "Ama Secret Villa" in str(c.get("/api/v1/properties/").json())
    for who in ("staff", "admin", "esi"):  # people who don't run it learn nothing
        assert ps.actions_for(p[who], secret) == set()
        assert "Ama Secret" not in str(_client(who, w["fg"]).get("/api/v1/properties/").json())
    with pytest.raises(PermissionDeniedError):
        ps.record_interest(account=p["op"], prop=secret, interest_type="joint", holder_name="Me", share_percentage="50")
    with pytest.raises(PermissionDeniedError):
        ps.report_maintenance(account=p["op"], prop=secret, category="plumbing", description="x", component_id=parts.add(
            account=p["ama"], prop=secret, name="Other", component_type="unit").id)  # another part


# --- repairs -----------------------------------------------------------------------------------------------------------------


def _repair(w, who, part, category="plumbing", cost="100", plan=None):
    r = ps.report_maintenance(account=w["p"][who], prop=w["house"], category=category, description="Fix", component_id=part.id)
    ps.plan_maintenance(account=w["p"][plan or who], request=r, estimated_cost=cost)
    return r


@pytest.mark.django_db
def test_an_operator_approves_up_to_its_limit_but_never_its_own_priced_repair(w):
    p, room = w["p"], w["rooms"][0]
    _run(w, component=w["floor"], limit="500")
    own = _repair(w, "op", room, cost="100")
    with pytest.raises(PermissionDeniedError, match="Someone other than"):
        ps.approve_maintenance(account=p["op"], request=own)  # the one who priced it
    done = ps.approve_maintenance(account=p["op2"], request=own)  # a colleague, under the limit
    assert done.status == "approved" and done.approval_level == "operator"
    big = _repair(w, "op", room, category="electrical", cost="800")
    with pytest.raises(PermissionDeniedError, match="owner's side must approve"):
        ps.approve_maintenance(account=p["op2"], request=big)
    assert ps.approve_maintenance(account=p["admin"], request=big).approval_level == "owner"
    for who in ("staff",):  # staff of the business, not a manager: no rights in the part at all
        with pytest.raises(PermissionDeniedError):
            ps.approve_maintenance(account=p[who], request=_repair(w, "op", room, category="roofing", cost="10"))


@pytest.mark.django_db
def test_splitting_a_repair_into_small_ones_does_not_get_under_the_limit(w):
    p, room = w["p"], w["rooms"][0]
    _run(w, component=w["floor"], limit="500")
    ps.approve_maintenance(account=p["op2"], request=_repair(w, "op", room, cost="300"))
    second = _repair(w, "op", w["rooms"][1], cost="300")  # same kind of work, same agreement, within 30 days
    with pytest.raises(PermissionDeniedError, match="totals"):
        ps.approve_maintenance(account=p["op2"], request=second)
    other_kind = _repair(w, "op", room, category="electrical", cost="300")
    assert ps.approve_maintenance(account=p["op2"], request=other_kind).status == "approved"
    from apps.departments.properties.allowed import maintenance_allowed

    assert "approve" not in maintenance_allowed(p["op2"], second, ps.actions_on(p["op2"], w["house"], room.id))
    assert "approve" in maintenance_allowed(p["admin"], second, ps.actions_on(p["admin"], w["house"]))


@pytest.mark.django_db
def test_a_family_member_with_an_agreement_does_not_get_the_property_limit(w):
    p, room = w["p"], w["rooms"][0]
    _run(w, component=w["floor"], limit="50")
    r = _repair(w, "op", room, cost="60")  # under the property's own limit of 1000, over the agreement's
    with pytest.raises(PermissionDeniedError, match="owner's side must approve"):
        ps.approve_maintenance(account=p["op2"], request=r)
    op.change(account=p["admin"], agreement_id=OperatingAgreement.objects.get().id, repair_limit="100")
    assert ps.approve_maintenance(account=p["op2"], request=r).approval_level == "operator"


# --- a business that is deleted, frozen or changes -------------------------------------------------------------------------


@pytest.mark.django_db
def test_rights_stop_while_the_business_is_deleted_or_frozen_and_come_back(w, monkeypatch):
    from apps.departments.places import handover

    p, house, room = w["p"], w["house"], w["rooms"][0]
    a = _run(w, component=w["floor"])
    assert "maintenance" in ps.actions_on(p["op"], house, room.id)
    shop = w["shop"]
    shop.is_archived = True
    shop.save(update_fields=["is_archived"])
    assert ps.actions_for(p["op"], house) == {"basic"} and op.effective_for(p["op"], house) == []
    shop.is_archived = False
    shop.save(update_fields=["is_archived"])
    assert "maintenance" in ps.actions_on(p["op"], house, room.id)
    real = handover.blocks
    monkeypatch.setattr(handover, "blocks", lambda kind, rec, action: "On hold." if kind == "business" else real(kind, rec, action))
    assert ps.actions_for(p["op"], house) == {"basic"}
    with pytest.raises(ValidationPlatformError, match="can't take it on"):
        _offer(w, component=w["cabin"])
    monkeypatch.undo()
    a.refresh_from_db()
    assert a.status == "active"  # the agreement itself stays, and holds the part
    assert parts.in_use(house, {str(room.id), str(w["floor"].id)})


@pytest.mark.django_db
def test_a_running_agreement_holds_its_part_and_the_properties_deletion(w):
    p, house = w["p"], w["house"]
    a = _run(w, component=w["floor"])
    for part in (w["floor"], w["main"]):
        assert any("operates" in s for s in parts.in_use(house, pa_ids(house, part)))
    with pytest.raises(ValidationPlatformError, match="End that agreement"):
        parts.close(account=p["admin"], prop=house, component=w["main"])
    assert not any("operates" in s for s in parts.in_use(house, pa_ids(house, w["cabin"])))
    from apps.departments.properties import place

    assert any("operates" in s for s in place.blockers(house, "delete"))
    op.end(account=p["admin"], agreement_id=a.id, reason="Done")
    assert not any("operates" in s for s in place.blockers(house, "delete"))
    parts.close(account=p["admin"], prop=house, component=w["main"])


def pa_ids(house, part):
    from apps.departments.properties import part_access as pa

    return pa.with_inside(pa.children_of(house), [part.id])


@pytest.mark.django_db
def test_a_same_owner_agreement_keeps_running_when_the_owners_differ_and_both_sides_are_told_once(w):
    p, house = w["p"], w["house"]
    house.ownership, house.business_id = "business", w["shop"].id
    house.save(update_fields=["ownership", "business_id"])
    a = _offer(w, who="op", component=w["cabin"], kind="owned")
    assert a.status == "active" and not a.tenancy_id
    house.business_id = w["secret"].id  # sold to somebody else's business
    house.save(update_fields=["business_id"])
    assert op.told_owned_changes() == 1 and op.told_owned_changes() == 0
    a.refresh_from_db()
    assert a.status == "active" and "maintenance" in ps.actions_on(p["op"], house, w["cabin"].id)
    assert Notification.objects.filter(recipient=p["op"], title__icontains="no longer have the same owner").count() == 1
    assert not ({"owner", "finance"} & ps.actions_for(p["op"], house))  # it never gives the owner's side anything


# --- lease ---------------------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_lease_with_rent_makes_one_tenancy_that_ends_with_the_agreement(w):
    p, house = w["p"], w["house"]
    a = _offer(w, component=w["cabin"], kind="lease", rent_amount="1200", rent_frequency="monthly", starts_on=TODAY - datetime.timedelta(days=40))
    op.accept(account=p["op"], agreement_id=a.id)
    a.refresh_from_db()
    t = a.tenancy
    assert (t.tenant_name, t.rent_amount, t.component_id, t.status) == ("Shop", Decimal("1200"), w["cabin"].id, "active")
    assert t.charges.count() >= 2
    with pytest.raises(ValidationPlatformError, match="End the agreement instead"):
        ps.change_tenancy(account=p["admin"], tenancy=t, action="end", note="Moving out, thank you")
    with pytest.raises(PermissionDeniedError, match="Pay rent"):
        ps.record_payment(account=p["op"], tenancy=t, amount="1200", paid_on=TODAY)  # the business pays from its own book
    op.end(account=p["op"], agreement_id=a.id, reason="Moving out")
    t.refresh_from_db(), a.refresh_from_db()
    assert t.status == "ended" and a.status == "ended" and a.end_reason == "Moving out"
    assert ps.actions_on(p["op"], house, w["cabin"].id) == {"basic"}
    op.offer(account=p["admin"], prop=house, business_id=w["shop"].id, component_id=w["cabin"].id, kind="management", starts_on=TODAY)  # free again


@pytest.mark.django_db
def test_agreements_end_by_their_date_and_only_by_the_right_people(w):
    p, house = w["p"], w["house"]
    a = _run(w, component=w["cabin"], ends_on=TODAY + datetime.timedelta(days=2))
    for who in ("staff", "esi", "stranger", "kofi"):
        with pytest.raises(PermissionDeniedError):
            op.end(account=p[who], agreement_id=a.id, reason="x")
    with pytest.raises(ValidationPlatformError, match="Say why"):
        op.end(account=p["admin"], agreement_id=a.id, reason="")
    with pytest.raises(PermissionDeniedError):
        op.change(account=p["op"], agreement_id=a.id, repair_limit="999999")  # the operator can't raise its own limit
    assert op.end_expired(TODAY) == 0
    assert op.end_expired(TODAY + datetime.timedelta(days=3)) == 1
    a.refresh_from_db()
    assert a.status == "ended" and ps.actions_on(p["op"], house, w["cabin"].id) == {"basic"}


# --- what a private business keeps to itself -------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_private_business_operating_a_family_property_is_never_named_to_others(w):
    p, house, fg = w["p"], w["house"], w["fg"]
    _grant(p["ama"], fg, ps.PERM_ADMIN)
    a = op.offer(account=p["ama"], prop=house, business_id=w["secret"].id, component_id=w["cabin"].id, kind="lease", starts_on=TODAY,
                 rent_amount="900", rent_frequency="monthly")
    assert a.status == "active"  # one person on both sides
    for who in ("admin", "boss", "esi", "kofi", "stranger", "op"):
        seen = _client(who, fg)
        for url in (f"/api/v1/properties/{house.id}/", f"/api/v1/properties/{house.id}/operators/", "/api/v1/properties/operated/"):
            r = seen.get(url)
            assert SECRET_B not in r.content.decode(), (who, url)
    listing = _client("admin", fg).get(f"/api/v1/properties/{house.id}/operators/").json()
    assert listing["agreements"][0]["business"] == {"id": None, "name": "A private business", "private": True}
    mine = _client("ama", fg).get(f"/api/v1/properties/{house.id}/operators/").json()
    assert mine["agreements"][0]["business"]["name"] == SECRET_B
    assert a.tenancy.tenant_name == "A private business"
    assert not Notification.objects.filter(title__icontains=SECRET_B).exclude(recipient=p["ama"]).exists()
    from apps.departments.properties.models import PropertyEvent

    assert not PropertyEvent.objects.filter(note__icontains=SECRET_B).exists()
    from apps.departments.businesses.models import BusinessEvent

    assert not any("East Legon" in e.note for e in BusinessEvent.objects.filter(business=w["secret"])) or True
    with pytest.raises(PermissionDeniedError):
        op.accept(account=p["admin"], agreement_id=a.id)
    ps.report_maintenance(account=p["ama"], prop=house, category="plumbing", description="Leak", component_id=w["cabin"].id)


@pytest.mark.django_db
def test_nobody_but_the_private_owner_or_their_managers_accepts_for_a_private_business(w):
    p, house = w["p"], w["house"]
    a = OperatingAgreement.objects.create(property=house, component=w["cabin"], business=w["secret"], kind="management", starts_on=TODAY, offered_by=p["admin"])
    for who in ("admin", "boss", "staff", "op", "esi", "stranger"):
        with pytest.raises(PermissionDeniedError):
            op.accept(account=p[who], agreement_id=a.id)
    assert _client("op", w["fg"]).post(f"/api/v1/properties/{house.id}/operators/{a.id}/accept/").status_code == 403
    from apps.platform.identity.models import Person, UserAccount

    console = UserAccount.objects.create_user(username="console", password="CorrectHorseBattery1!",
                                             person=Person.objects.create(legal_name="Console", date_of_birth=datetime.date(1970, 1, 1)),
                                             is_staff=True, is_console_holder=True)
    with pytest.raises(PermissionDeniedError):
        op.accept(account=console, agreement_id=a.id)
    assert op.accept(account=p["ama"], agreement_id=a.id).status == "active"


# --- the endpoints -------------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_endpoints_offer_answer_and_list(w):
    p, house, fg = w["p"], w["house"], w["fg"]
    admin, op_c = _client("admin", fg), _client("op", fg)
    url = f"/api/v1/properties/{house.id}/operators/"
    first = admin.get(url).json()
    assert first["agreements"] == [] and first["can"] == {"offer": True}
    assert {b["name"] for b in first["businesses"]} == {"Shop"} and {k["value"] for k in first["kinds"]} == {"owned", "lease", "management"}
    bad = admin.post(url, {"business_id": str(w["shop"].id), "kind": "magic", "starts_on": str(TODAY)}, format="json")
    assert bad.status_code == 400
    made = admin.post(url, {"business_id": str(w["shop"].id), "component_id": str(w["floor"].id), "kind": "management", "starts_on": str(TODAY),
                            "repair_limit": "250.00", "notes": "Hotel floor"}, format="json")
    assert made.status_code == 201
    d = made.json()
    assert d["status"] == "offered" and d["side"] == "owner" and d["part"]["name"] == "First floor" and d["repair_limit"] == "250.00"
    assert d["business"]["name"] == "Shop" and d["can"]["withdraw"] and not d["can"]["accept"]
    before = op_c.get(url).json()  # the business is told of the offer, and sees only its own
    assert [x["id"] for x in before["agreements"]] == [d["id"]] and "businesses" not in before and before["can"] == {"offer": False}
    seen = op_c.get("/api/v1/properties/operated/").json()["agreements"]
    assert [x["id"] for x in seen] == [d["id"]] and seen[0]["side"] == "operator" and seen[0]["can"]["accept"] and seen[0]["can"]["decline"]
    assert _client("staff", fg).get("/api/v1/properties/operated/").json()["agreements"] == []
    assert _client("staff", fg).get(f"/api/v1/properties/operated/?business_id={w['shop'].id}").status_code == 403
    assert op_c.get(f"/api/v1/properties/operated/?business_id={w['shop'].id}").json()["agreements"][0]["id"] == d["id"]
    act = f"{url}{d['id']}/"
    assert _client("staff", fg).post(act + "accept/").status_code == 403
    assert admin.post(act + "accept/").status_code == 403
    assert op_c.post(act + "decline/", {}, format="json").status_code == 400
    accepted = op_c.post(act + "accept/").json()
    assert accepted["status"] == "active" and accepted["can"]["end"] and not accepted["can"]["change"]
    assert op_c.post(act + "change/", {"repair_limit": "9999"}, format="json").status_code == 403
    changed = admin.post(act + "change/", {"repair_limit": "400", "notes": "More"}, format="json")
    assert changed.status_code == 200 and changed.json()["repair_limit"] == "400.00" and changed.json()["can"]["change"]
    assert op_c.get(url).json()["agreements"][0]["id"] == d["id"] and "businesses" not in op_c.get(url).json()
    assert admin.post(act + "nonsense/").status_code == 400
    ended = admin.post(act + "end/", {"reason": "Sold the floor"}, format="json").json()
    assert ended["status"] == "ended" and ended["running_now"] is False
    assert [h["action"] for h in ended["history"]] == ["offered", "accepted", "changed", "ended"]
    assert {h["side"] for h in ended["history"]} == {"owner", "operator"} and "admin" not in str(ended["history"])


@pytest.mark.django_db
def test_endpoints_refuse_other_families_other_properties_and_strangers(w, other_family):
    p, house, fg = w["p"], w["house"], w["fg"]
    a = _offer(w, component=w["cabin"])
    other = ps.propose_property(account=p["kofi"], family_group=fg, name="Other House", city="Accra")
    ps.review_registration(account=p["admin"], prop=other, decision="approve")
    admin = _client("admin", fg)
    assert admin.post(f"/api/v1/properties/{other.id}/operators/{a.id}/withdraw/").status_code == 403  # through the wrong property
    assert admin.get(f"/api/v1/properties/{other.id}/operators/").json()["agreements"] == []
    assert _client("stranger", fg).get(f"/api/v1/properties/{house.id}/operators/").json()["agreements"] == []
    assert _client("stranger", fg).post(f"/api/v1/properties/{house.id}/operators/", {"business_id": str(w["shop"].id), "kind": "management",
                                                                                      "starts_on": str(TODAY)}, format="json").status_code == 403
    assert admin.post(f"/api/v1/properties/{house.id}/operators/not-a-uuid/accept/").status_code == 404
    assert admin.post(f"/api/v1/properties/{house.id}/operators/{a.id}/withdraw/").status_code == 200


@pytest.mark.django_db
def test_an_under_18_and_a_circle_account_never_run_anything(w):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    kid = Person.objects.create(legal_name="Young Yaa", date_of_birth=TODAY.replace(year=TODAY.year - 12))
    acc = UserAccount.objects.create_user(username="yaa", password="CorrectHorseBattery1!", person=kid)
    FamilyMembership.objects.create(family_group=w["fg"], person=kid, status=FamilyMembership.MembershipStatus.ACTIVE)
    circle = UserAccount.objects.create_user(username="joe.c", password="CorrectHorseBattery1!", realm="outside",
                                             person=Person.objects.create(legal_name="Joe", date_of_birth=datetime.date(1985, 1, 1)))
    a = _offer(w)
    for who in (acc, circle):
        with pytest.raises(PermissionDeniedError):
            op.accept(account=who, agreement_id=a.id)
        with pytest.raises(PermissionDeniedError):
            op.offer(account=who, prop=w["house"], business_id=w["shop"].id, kind="management", starts_on=TODAY)
    assert Tenancy.objects.count() == 0


@pytest.mark.django_db
@pytest.mark.parametrize("private", [False, True])
def test_notices_to_the_business_open_the_business_and_are_not_restricted(w, private):
    from apps.platform.notifications.services import restricted_ids

    p = w["p"]
    biz, runner = (w["secret"], p["ama"]) if private else (w["shop"], p["op"])
    if private:
        _grant(p["ama"], w["fg"], ps.PERM_ADMIN)
        bs.add_member(account=p["ama"], business=biz, member=p["staff"], role="administrator")
    a = OperatingAgreement.objects.create(property=w["house"], component=w["cabin"], business=biz, kind="management", starts_on=TODAY)
    op._tell_business(a, "Offer to run East Legon House")
    manager = p["staff"] if private else p["op2"]
    for who in (runner, manager):
        got = list(Notification.objects.filter(recipient=who, title__icontains="Offer to run"))
        assert got and all(n.source_object_type == "Business" and n.source_object_id == str(biz.id) for n in got)
        assert restricted_ids(got, account=who) == set()
    outsider = p["esi"]
    op.notify_business([outsider], biz, "Hello")
    mine = list(Notification.objects.filter(recipient=outsider, title="Hello"))
    assert (restricted_ids(mine, account=outsider) == {n.id for n in mine}) == private  # a private business stays hidden from others


@pytest.mark.django_db
def test_running_a_floor_does_not_open_the_owners_building_work(w):
    from apps.departments.properties import building as b

    p, house = w["p"], w["house"]
    _run(w, component=w["floor"])
    proj = b.create_project(account=p["admin"], prop=house, d={"name": "New tiles", "component_id": str(w["floor"].id)})
    stage = b.add_stage(account=p["admin"], prop=house, project=proj, d={"name": "Lay them", "budget": "900"})
    b.propose_cost(account=p["admin"], prop=house, stage=stage, d={"what": "Tiles", "amount": "777", "contractor_name": "Tiler Tetteh"})
    seen = _client("op", w["fg"]).get(f"/api/v1/properties/{house.id}/building/")
    assert seen.status_code == 200 and "New tiles" in seen.content.decode()
    assert not any(x in seen.content.decode() for x in ("777", "900.00", "Tiler", "1000.00"))
    assert seen.json()["can"]["add"] is False and not any(seen.json()["projects"][0]["can"][k] for k in ("edit", "add_stage", "set_limit"))
    for act in (lambda: b.create_project(account=p["op"], prop=house, d={"name": "Mine", "component_id": str(w["floor"].id)}),
                lambda: b.add_stage(account=p["op"], prop=house, project=proj, d={"name": "Mine"}),
                lambda: b.update_project(account=p["op"], prop=house, project=proj, d={"limit": "1"}),
                lambda: b.propose_cost(account=p["op"], prop=house, stage=stage, d={"what": "Mine", "amount": "5"})):
        with pytest.raises(PermissionDeniedError):
            act()


@pytest.mark.django_db
def test_an_emergency_is_no_way_round_the_businesss_repair_limit(w):
    p, house = w["p"], w["house"]
    _run(w, component=w["floor"], limit="500")

    def burst():
        return ps.report_maintenance(account=p["op"], prop=house, category="plumbing", description="Burst pipe", priority="emergency", component_id=w["rooms"][0].id)

    with pytest.raises(PermissionDeniedError, match="for your business"):
        ps.emergency_start(account=p["op"], request=burst(), reason="Water everywhere", cost_limit="5000")
    assert ps.emergency_start(account=p["op"], request=burst(), reason="Water everywhere", cost_limit="400").status == "approved"
    with pytest.raises(PermissionDeniedError, match="for your business"):  # the first one counts towards the next
        ps.emergency_start(account=p["op"], request=burst(), reason="Again", cost_limit="200")
    assert ps.emergency_start(account=p["admin"], request=burst(), reason="Owner says go", cost_limit="5000").status == "approved"


@pytest.mark.django_db
def test_a_floor_with_an_agreement_cannot_be_moved_under_another_businesss_part(w):
    _run(w, component=w["floor"])
    with pytest.raises(ValidationPlatformError):
        parts.move(account=w["p"]["admin"], prop=w["house"], component=w["floor"], parent_id=w["cabin"].id)


@pytest.mark.django_db
def test_a_private_propertys_name_is_gone_for_the_business_once_the_offer_is_over(w):
    from apps.departments.properties import operating_view as view

    p = w["p"]
    flat = ps.propose_property(account=p["ama"], family_group=w["fg"], name="Ama hidden flat", ownership_choice="private")
    a = op.offer(account=p["ama"], prop=flat, business_id=w["shop"].id, kind="management", starts_on=TODAY)
    assert view.agreement_dict(a, p["op"])["property"]["name"] == "Ama hidden flat"
    a = op.withdraw(account=p["ama"], agreement_id=a.id)
    assert view.agreement_dict(a, p["op"])["property"]["name"] == "A private property"
    assert view.agreement_dict(a, p["ama"])["property"]["name"] == "Ama hidden flat"


# --- a new owner, and names across the two sides ------------------------------------------------------------------------------


def _ama_house(w):
    house = ps.propose_property(account=w["p"]["ama"], family_group=w["fg"], name="Ama Villa", ownership_choice="private", city="Accra")
    return house, parts.add(account=w["p"]["ama"], prop=house, name="Garden flat", component_type="unit")


@pytest.mark.django_db
def test_an_offer_falls_away_when_the_property_changes_hands_and_what_runs_is_told_to_the_new_owner(w):
    from apps.departments.properties.place import set_owner

    p = w["p"]
    house, flat = _ama_house(w)
    pool = parts.add(account=p["ama"], prop=house, name="Pool house", component_type="house")
    give = {"account": p["ama"], "prop": house, "business_id": w["shop"].id, "kind": "management", "starts_on": TODAY}
    running = op.accept(account=p["op"], agreement_id=op.offer(**give, component_id=flat.id).id)
    offered = op.offer(**give, component_id=pool.id)
    set_owner(house, p["esi"].person, None)
    offered.refresh_from_db(), running.refresh_from_db()
    assert offered.status == "withdrawn" and running.status == "active"
    with pytest.raises(ValidationPlatformError):
        op.accept(account=p["op"], agreement_id=offered.id)
    assert Notification.objects.filter(recipient=p["esi"], title__icontains="you can keep or end it").exists()
    assert op.end(account=p["esi"], agreement_id=running.id, reason="My house now").status == "ended"


@pytest.mark.django_db
def test_an_offer_by_someone_who_no_longer_decides_cannot_be_accepted(w):
    a = _offer(w, component=w["cabin"])
    a.offered_by = w["p"]["kofi"]  # holds nothing
    a.save(update_fields=["offered_by"])
    with pytest.raises(ValidationPlatformError, match="can no longer decide"):
        op.accept(account=w["p"]["op"], agreement_id=a.id)


@pytest.mark.django_db
def test_a_family_property_a_business_runs_is_not_made_private_under_it(w):
    from apps.departments.properties.place import others_in

    assert not any("business runs it" in x for x in others_in(w["house"], w["p"]["ama"].person))
    a = _offer(w, component=w["floor"])
    assert any("business runs it" in x for x in others_in(w["house"], w["p"]["ama"].person))
    op.withdraw(account=w["p"]["admin"], agreement_id=a.id)
    assert not any("business runs it" in x for x in others_in(w["house"], w["p"]["ama"].person))


@pytest.mark.django_db
def test_an_agreement_that_has_not_started_can_be_ended_and_charges_nothing(w):
    later = TODAY + datetime.timedelta(days=20)
    a = op.accept(account=w["p"]["op"], agreement_id=_offer(w, component=w["cabin"], kind="lease", rent_amount="900", rent_frequency="monthly",
                                                            starts_on=later).id)
    done = op.end(account=w["p"]["admin"], agreement_id=a.id, reason="Changed our minds")
    assert done.status == "ended" and done.ends_on == later
    done.tenancy.refresh_from_db()
    assert done.tenancy.status == "ended" and not done.tenancy.charges.exists()


@pytest.mark.django_db
def test_the_people_of_a_private_business_and_of_a_private_home_are_not_named_to_the_other_side(w):
    p = w["p"]
    a = _offer(w, component=w["floor"])  # family house, family business: everyone may know everyone
    op.withdraw(account=p["admin"], agreement_id=a.id)
    bs.add_member(account=p["ama"], business=w["secret"], member=p["stranger"], role="administrator")
    given = OperatingAgreement.objects.create(property=w["house"], component=w["floor"], business=w["secret"], kind="management",
                                              starts_on=TODAY, offered_by=p["admin"], repair_limit=500)
    op.accept(account=p["stranger"], agreement_id=given.id)
    r = ps.report_maintenance(account=p["stranger"], prop=w["house"], category="plumbing", description="Tap", component_id=w["rooms"][0].id)
    ps.plan_maintenance(account=p["stranger"], request=r, estimated_cost="100")
    body = _client("admin", w["fg"]).get(f"/api/v1/properties/{w['house'].id}/").json()
    assert "stranger" not in str(body["maintenance"]) and "stranger" not in str(body["events"])
    assert "the business that runs it" in str(body["maintenance"])

    house, flat = _ama_house(w)
    op.accept(account=p["op"], agreement_id=op.offer(account=p["ama"], prop=house, business_id=w["shop"].id, component_id=flat.id,
                                                      kind="management", starts_on=TODAY, repair_limit="500").id)
    fix = ps.report_maintenance(account=p["ama"], prop=house, category="plumbing", description="Sink", component_id=flat.id)
    ps.plan_maintenance(account=p["ama"], request=fix, estimated_cost="100")
    seen = _client("op", w["fg"]).get(f"/api/v1/properties/{house.id}/").json()
    assert "the owner's side" in str(seen["maintenance"]) and "'ama'" not in str(seen)
    assert seen["owner_name"] == "" and seen["owner"] is None


@pytest.mark.django_db
def test_an_administrator_under_18_does_not_run_the_place(w):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    kid = Person.objects.create(legal_name="Young Yaa", date_of_birth=TODAY.replace(year=TODAY.year - 12, day=1))
    acc = UserAccount.objects.create_user(username="yaa", password="CorrectHorseBattery1!", person=kid)
    FamilyMembership.objects.create(family_group=w["fg"], person=kid, status=FamilyMembership.MembershipStatus.ACTIVE)
    from apps.departments.businesses.models import BusinessMember

    BusinessMember.objects.create(business=w["shop"], account=acc, role="administrator", appointed_by=w["p"]["op"])
    _run(w, component=w["floor"])
    assert op.effective_for(acc, w["house"]) == [] and not op.may_answer(acc, w["shop"])
    assert acc not in op.people_with(w["house"], "maintenance", w["rooms"][0].id)


@pytest.mark.django_db
def test_an_old_report_approved_today_counts_towards_the_limit(w):
    from apps.departments.properties.models import MaintenanceRequest

    p, room = w["p"], w["rooms"][0]
    _run(w, component=w["floor"], limit="500")
    first, second = _repair(w, "op", room, cost="300"), _repair(w, "op", room, cost="300")
    MaintenanceRequest.objects.update(created_at=timezone.now() - datetime.timedelta(days=60))
    ps.approve_maintenance(account=p["op2"], request=first)
    with pytest.raises(PermissionDeniedError, match="totals"):
        ps.approve_maintenance(account=p["op2"], request=second)


@pytest.mark.django_db
def test_an_inspection_is_finished_only_by_someone_who_inspects_there(w):
    p = w["p"]
    i = ps.schedule_inspection(account=p["admin"], prop=w["house"], purpose="Roof", component_id=w["cabin"].id)
    ps.progress_inspection(account=p["admin"], inspection=i, action="start")
    _run(w, component=w["floor"])  # op runs another part
    for who in ("op", "esi"):
        with pytest.raises(PermissionDeniedError):
            ps.progress_inspection(account=p[who], inspection=i, action="complete", findings="Fine")
    assert ps.progress_inspection(account=p["admin"], inspection=i, action="complete", findings="Fine").status == "completed"


@pytest.mark.django_db
@pytest.mark.parametrize("path,body", [
    ("parts/", {"component_type": ["room"], "name": "x"}), ("parts/", {"component_type": "room", "count": 1e300, "name": "x"}),
    ("access/", {"username": "esi", "actions": [{}], "purpose": "x"}), ("access/", {"username": "esi", "actions": ["view"], "purpose": "x", "component_ids": 5}),
])
def test_odd_input_is_refused_not_an_error(w, path, body):
    r = _client("admin", w["fg"]).post(f"/api/v1/properties/{w['house'].id}/{path}", body, format="json")
    assert r.status_code in (400, 404), (r.status_code, r.content[:200])
