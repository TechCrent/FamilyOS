"""The parts of a property, and access to one part only."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.properties import part_access as pa
from apps.departments.properties import parts
from apps.departments.properties import services as ps
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .test_property_stage2 import _client, _family_house, ppl  # noqa: F401  (fixture)

TODAY = timezone.localdate


@pytest.fixture
def hotel(ppl, family_group):  # noqa: F811
    prop = _family_house(ppl, family_group, property_type="hotel")
    me = ppl["admin"]
    main = parts.add(account=me, prop=prop, name="Main building", component_type="building")
    floor = parts.add(account=me, prop=prop, name="First floor", component_type="floor", parent_id=main.id)
    rooms = parts.add_many(account=me, prop=prop, component_type="room", count=12, first=1, parent_id=floor.id)
    cabin = parts.add(account=me, prop=prop, name="Cabin", component_type="house")
    return {"prop": prop, "main": main, "floor": floor, "rooms": rooms, "cabin": cabin}


def _give(ppl, hotel, who, actions, *where):  # noqa: F811
    return ps.grant_access(account=ppl["admin"], prop=hotel["prop"], grantee=ppl[who], actions=actions, purpose="Looks after it",
                           component_ids=[w.id for w in where])


@pytest.mark.django_db
def test_a_property_opens_one_level_at_a_time_in_the_order_people_expect(hotel, ppl, family_group):  # noqa: F811
    c = _client("admin", family_group)
    url = f"/api/v1/properties/{hotel['prop'].id}/parts/"
    top = c.get(url).json()
    assert [(p["name"], p["inside"]) for p in top["parts"]] == [("Cabin", 0), ("Main building", 1)]
    floor = c.get(url, {"under": str(hotel["floor"].id)}).json()
    assert [p["name"] for p in floor["parts"]] == [f"Room {n}" for n in range(1, 13)]  # Room 2 before Room 10
    assert [p["name"] for p in floor["path"]] == ["Main building"]
    assert floor["can"] == {"add": True, "edit": True, "move": True, "close": True}
    assert {t["value"] for t in floor["types"]} == {"unit", "room", "facility", "store"}


@pytest.mark.django_db
def test_many_rooms_are_added_together_or_not_at_all(hotel, ppl):  # noqa: F811
    prop, me = hotel["prop"], ppl["admin"]
    with pytest.raises(ValidationPlatformError, match="already a Room 12"):
        parts.add_many(account=me, prop=prop, component_type="room", count=5, first=12, parent_id=hotel["floor"].id)
    assert prop.components.filter(component_type="room").count() == 12
    with pytest.raises(ValidationPlatformError):
        parts.add_many(account=me, prop=prop, component_type="room", count=61, parent_id=hotel["cabin"].id)
    with pytest.raises(ValidationPlatformError, match="can't go inside"):
        parts.add(account=me, prop=prop, name="Attic", component_type="floor", parent_id=hotel["rooms"][0].id)


@pytest.mark.django_db
def test_a_part_in_use_is_not_moved_or_closed(hotel, ppl):  # noqa: F811
    prop, me, room = hotel["prop"], ppl["admin"], hotel["rooms"][0]
    stay = ps.add_occupancy(account=me, prop=prop, category="family", starts_on=TODAY(), occupant_name="Ama", component_id=room.id)
    for act in (lambda: parts.move(account=me, prop=prop, component=room, parent_id=hotel["cabin"].id),
                lambda: parts.close(account=me, prop=prop, component=room),
                lambda: parts.close(account=me, prop=prop, component=hotel["main"])):  # closing the building would close the room
        with pytest.raises(ValidationPlatformError, match="lives there"):
            act()
    ps.end_occupancy(account=me, occupancy=stay, ends_on=TODAY() - datetime.timedelta(days=1))
    ps.report_maintenance(account=me, prop=prop, category="plumbing", description="Leak", component_id=room.id)
    with pytest.raises(ValidationPlatformError, match="repair"):
        parts.close(account=me, prop=prop, component=room)


@pytest.mark.django_db
def test_moving_keeps_what_was_recorded_and_never_makes_a_loop(hotel, ppl):  # noqa: F811
    prop, me, room = hotel["prop"], ppl["admin"], hotel["rooms"][3]
    old = ps.add_occupancy(account=me, prop=prop, category="family", starts_on=TODAY() - datetime.timedelta(days=9), occupant_name="Ama", component_id=room.id)
    ps.end_occupancy(account=me, occupancy=old, ends_on=TODAY() - datetime.timedelta(days=1))
    parts.move(account=me, prop=prop, component=room, parent_id=hotel["cabin"].id)
    old.refresh_from_db(), room.refresh_from_db()
    assert room.parent_id == hotel["cabin"].id and old.component_id == room.id
    with pytest.raises(ValidationPlatformError):
        parts.move(account=me, prop=prop, component=hotel["main"], parent_id=hotel["floor"].id)


@pytest.mark.django_db
def test_closing_a_building_closes_its_rooms(hotel, ppl):  # noqa: F811
    parts.close(account=ppl["admin"], prop=hotel["prop"], component=hotel["main"], reason="Pulled down")
    assert [c.name for c in hotel["prop"].components.filter(is_archived=False)] == ["Cabin"]


@pytest.mark.django_db
def test_access_to_one_floor_covers_its_rooms_and_nothing_else(hotel, ppl, family_group):  # noqa: F811
    prop, me = hotel["prop"], ppl["admin"]
    ps.create_tenancy(account=me, prop=prop, tenant_name="Cabin tenant", rent_amount="900", frequency="monthly", starts_on=TODAY(), component_id=hotel["cabin"].id)
    ps.record_valuation(account=me, prop=prop, amount="5000000", as_of=TODAY(), basis="Survey", valued_by="Kwesi")
    ps.report_maintenance(account=me, prop=prop, category="plumbing", description="Cabin roof", component_id=hotel["cabin"].id)
    in_room = ps.report_maintenance(account=me, prop=prop, category="plumbing", description="Room tap", component_id=hotel["rooms"][0].id)
    _give(ppl, hotel, "ama", ["maintenance", "tenants"], hotel["floor"])
    c = _client("ama", family_group)
    d = c.get(f"/api/v1/properties/{prop.id}/").json()
    assert d["parts_only"] and [m["description"] for m in d["maintenance"]] == ["Room tap"] and d["tenancies"] == []
    assert not {"valuations", "interests", "title_reference", "maintenance_limit", "documents", "grants", "events", "encumbrances"} & set(d)
    assert "5000000" not in str(d) and "Cabin" not in str(d)
    seen = c.get(f"/api/v1/properties/{prop.id}/parts/").json()
    assert [p["name"] for p in seen["parts"]] == ["First floor"] and seen["path"] == []
    assert c.get(f"/api/v1/properties/{prop.id}/parts/", {"under": str(hotel["cabin"].id)}).status_code == 400
    # She works there...
    ps.plan_maintenance(account=ppl["ama"], request=in_room, estimated_cost="100")
    ps.add_occupancy(account=ppl["ama"], prop=prop, category="caretaker", starts_on=TODAY(), occupant_name="Yaw", component_id=hotel["rooms"][1].id)
    # ...and nowhere else, nor on the whole property.
    for where in (hotel["cabin"].id, None):
        with pytest.raises(PermissionDeniedError):
            ps.add_occupancy(account=ppl["ama"], prop=prop, category="caretaker", starts_on=TODAY(), occupant_name="Yaw", component_id=where)
    with pytest.raises(PermissionDeniedError):
        ps.update_property(account=ppl["ama"], prop=prop, changes={"name": "Mine"})
    assert c.get(f"/api/v1/documents/records/Property/{prop.id}/").status_code in (403, 404)


@pytest.mark.django_db
def test_money_and_papers_are_never_given_for_one_part(hotel, ppl):  # noqa: F811
    for action in ("finance", "documents"):
        with pytest.raises(ValidationPlatformError, match="whole property"):
            _give(ppl, hotel, "ama", [action], hotel["floor"])


@pytest.mark.django_db
def test_an_older_grant_for_a_part_no_longer_opens_the_whole_property(hotel, ppl):  # noqa: F811
    g = _give(ppl, hotel, "ama", ["view"], hotel["floor"])
    g.actions = ["view", "finance", "documents", "edit"]
    g.save()
    assert ps.actions_for(ppl["ama"], hotel["prop"]) == {"basic", "parts"}
    assert pa.rights_on(ppl["ama"], hotel["prop"], hotel["rooms"][0].id) == {"view", "edit"}


@pytest.mark.django_db
def test_someone_with_one_floor_adds_rooms_there_but_moves_nothing(hotel, ppl):  # noqa: F811
    prop = hotel["prop"]
    _give(ppl, hotel, "ama", ["edit"], hotel["floor"])
    parts.add(account=ppl["ama"], prop=prop, name="Linen", component_type="store", parent_id=hotel["floor"].id)
    for act in (lambda: parts.add(account=ppl["ama"], prop=prop, name="Annex", component_type="building"),
                lambda: parts.move(account=ppl["ama"], prop=prop, component=hotel["rooms"][0], parent_id=hotel["cabin"].id),
                lambda: parts.close(account=ppl["ama"], prop=prop, component=hotel["rooms"][0])):
        with pytest.raises(PermissionDeniedError):
            act()


@pytest.mark.django_db
def test_ended_access_and_closed_parts_open_nothing(hotel, ppl):  # noqa: F811
    prop = hotel["prop"]
    g = _give(ppl, hotel, "ama", ["maintenance"], hotel["cabin"])
    parts.close(account=ppl["admin"], prop=prop, component=hotel["cabin"])
    assert pa.part_rights(ppl["ama"], prop) == {}
    ps.revoke_access(account=ppl["admin"], prop=prop, grant=g, reason="Finished")
    assert "parts" not in ps.actions_for(ppl["ama"], prop)


@pytest.mark.django_db
def test_a_helper_on_one_part_of_a_private_home_learns_nothing_about_the_rest(ppl, family_group):  # noqa: F811
    prop = ps.propose_property(account=ppl["ama"], family_group=family_group, name="Ama's house", ownership="individual")
    yard = parts.add(account=ppl["ama"], prop=prop, name="Yard", component_type="facility")
    parts.add(account=ppl["ama"], prop=prop, name="Secret room", component_type="room")
    ps.grant_access(account=ppl["ama"], prop=prop, grantee=ppl["kofi"], actions=["maintenance"], purpose="Garden", component_ids=[yard.id])
    d = _client("kofi", family_group).get(f"/api/v1/properties/{prop.id}/").json()
    assert [c["name"] for c in d["components"]] == ["Yard"] and "Secret" not in str(d)
    with pytest.raises(PermissionDeniedError):
        ps.report_maintenance(account=ppl["kofi"], prop=prop, category="plumbing", description="x")
    ps.report_maintenance(account=ppl["kofi"], prop=prop, category="plumbing", description="Tap", component_id=yard.id)
    assert ps.actions_for(ppl["admin"], prop) == set()  # nobody else, whatever their role
