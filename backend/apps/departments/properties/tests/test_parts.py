"""The parts of a property, and access to one part only."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.properties import parts
from apps.departments.properties import services as ps
from apps.platform.common.exceptions import ValidationPlatformError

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
