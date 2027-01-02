"""Furniture and equipment: rooms, parts, moving, templates, room checks, household appliances, values, private places."""

import datetime

import pytest

from apps.departments.households import operations as ops
from apps.departments.households import services as hh
from apps.departments.households.models import Appliance, Household, HouseholdProperty
from apps.departments.properties import items, parts
from apps.departments.properties import services as ps
from apps.departments.properties.models_items import PropertyItem, RoomCheck
from apps.platform.notifications.models import Notification

from .test_property_stage2 import _client, _family_house, _grant, _member, ppl  # noqa: F401  (fixture)


@pytest.fixture
def hotel(ppl, family_group):  # noqa: F811
    prop = _family_house(ppl, family_group, property_type="hotel")
    me = ppl["admin"]
    main = parts.add(account=me, prop=prop, name="Main building", component_type="building")
    floor = parts.add(account=me, prop=prop, name="First floor", component_type="floor", parent_id=main.id)
    rooms = parts.add_many(account=me, prop=prop, component_type="room", count=4, first=1, parent_id=floor.id)
    store = parts.add(account=me, prop=prop, name="Store", component_type="store", parent_id=floor.id)
    return {"prop": prop, "main": main, "floor": floor, "rooms": rooms, "store": store}


def _second_house(ppl, family_group):  # noqa: F811
    prop = ps.propose_property(account=ppl["kofi"], family_group=family_group, name="West Legon Lodge", city="Tema", property_type="hotel")
    ps.review_registration(account=ppl["admin"], prop=prop, decision="approve")
    return prop


def _url(h, path=""):
    return f"/api/v1/properties/{h['prop'].id}/{path}"


def _give(ppl, h, who, actions, *where):  # noqa: F811
    return ps.grant_access(account=ppl["admin"], prop=h["prop"], grantee=ppl[who], actions=actions, purpose="Looks after it", component_ids=[w.id for w in where])


def _add(c, h, name, room=None, **kw):
    r = c.post(_url(h, "items/"), {"name": name, "category": kw.pop("category", "furniture"), "quantity": kw.pop("quantity", 1),
                                   "component_id": str(room.id) if room else None, **kw}, format="json")
    assert r.status_code == 201, r.content
    return r.json()


def _total(prop, name):
    return sum(i.quantity for i in PropertyItem.objects.filter(property=prop, name__iexact=name, gone_on__isnull=True))


# --- the list, and one part only -------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_the_list_is_paged_by_ten_and_searchable(hotel, ppl, family_group):  # noqa: F811
    c = _client("admin", family_group)
    for n in range(13):
        _add(c, hotel, f"Chair {n:02d}", hotel["rooms"][0])
    _add(c, hotel, "Lamp", hotel["rooms"][1], code="L-7")
    page = c.get(_url(hotel, "items/"), {"component": str(hotel["rooms"][0].id)})
    assert page["X-Total-Count"] == "13" and len(page.json()["items"]) == 10
    assert len(c.get(_url(hotel, "items/"), {"component": str(hotel["rooms"][0].id), "page": 2}).json()["items"]) == 3
    assert [i["name"] for i in c.get(_url(hotel, "items/"), {"q": "l-7"}).json()["items"]] == ["Lamp"]
    assert c.get(_url(hotel, "items/"), {"component": "none"}).json()["total"] == 0
    assert c.get(_url(hotel, "items/"), {"component": str(hotel["floor"].id), "inside": "1"}).json()["total"] == 14
    assert c.get(_url(hotel, "items/"), {"component": str(hotel["floor"].id)}).json()["total"] == 0


@pytest.mark.django_db
def test_someone_with_one_part_sees_counts_searches_and_moves_only_there(hotel, ppl, family_group):  # noqa: F811
    boss, r1, r2 = _client("admin", family_group), hotel["rooms"][0], hotel["rooms"][1]
    mine, theirs = _add(boss, hotel, "Desk", r1), _add(boss, hotel, "Secret desk", r2)
    outside = _add(boss, hotel, "Spare desk")
    _give(ppl, hotel, "esi", ["edit"], r1)
    esi = _client("esi", family_group)
    seen = esi.get(_url(hotel, "items/"))
    assert [i["name"] for i in seen.json()["items"]] == ["Desk"] and seen["X-Total-Count"] == "1"
    assert esi.get(_url(hotel, "items/"), {"q": "desk"})["X-Total-Count"] == "1"
    assert esi.get(_url(hotel, "items/"), {"q": "secret"}).json()["items"] == []
    assert esi.get(_url(hotel, "items/"), {"component": "none"}).json()["items"] == []
    assert esi.get(_url(hotel, "items/"), {"component": str(r2.id)}).status_code == 400
    assert esi.get(_url(hotel, "items/"), {"component": str(hotel["floor"].id), "inside": "1"}).status_code == 400
    for other in (theirs, outside):
        assert esi.get(_url(hotel, f"items/{other['id']}/")).status_code == 400
        assert esi.patch(_url(hotel, f"items/{other['id']}/"), {"name": "x"}, format="json").status_code == 400
        assert esi.post(_url(hotel, f"items/{other['id']}/move/"), {"component_id": str(r1.id)}, format="json").status_code == 400
        assert esi.post(_url(hotel, f"items/{other['id']}/gone/"), {"reason": "x"}, format="json").status_code == 400
    assert esi.post(_url(hotel, f"items/{mine['id']}/move/"), {"component_id": str(r2.id)}, format="json").status_code == 400  # not theirs to fill
    assert esi.post(_url(hotel, f"items/{mine['id']}/move/"), {"component_id": None}, format="json").status_code == 400
    assert esi.post(_url(hotel, "items/"), {"name": "Bed", "category": "bedding", "component_id": str(r2.id)}, format="json").status_code == 400
    assert esi.post(_url(hotel, "items/"), {"name": "Bed", "category": "bedding", "component_id": str(r1.id)}, format="json").status_code == 201
    assert esi.get(_url(hotel, "items/"), {"component": str(r1.id)}).json()["can"]["add"] is True
    assert PropertyItem.objects.get(id=theirs["id"]).component_id == r2.id


@pytest.mark.django_db
def test_access_to_a_floor_covers_the_rooms_in_it_and_view_alone_changes_nothing(hotel, ppl, family_group):  # noqa: F811
    boss = _client("admin", family_group)
    a = _add(boss, hotel, "Sofa", hotel["rooms"][2])
    _give(ppl, hotel, "esi", ["view"], hotel["floor"])
    esi = _client("esi", family_group)
    assert esi.get(_url(hotel, "items/"), {"component": str(hotel["floor"].id), "inside": "1"}).json()["total"] == 1
    assert esi.get(_url(hotel, f"items/{a['id']}/")).json()["can"]["change"] is False
    assert esi.patch(_url(hotel, f"items/{a['id']}/"), {"name": "x"}, format="json").status_code == 403
    assert esi.post(_url(hotel, "items/"), {"name": "Bed", "category": "bedding", "component_id": str(hotel["rooms"][2].id)}, format="json").status_code == 403
    _give(ppl, hotel, "yaw", ["maintenance"], hotel["rooms"][2])
    yaw = _client("yaw", family_group)
    assert yaw.patch(_url(hotel, f"items/{a['id']}/"), {"condition": "worn"}, format="json").status_code == 200


@pytest.mark.django_db
def test_a_stranger_in_the_family_and_a_child_see_nothing(hotel, ppl, family_group):  # noqa: F811
    boss = _client("admin", family_group)
    a = _add(boss, hotel, "Sofa", hotel["rooms"][2])
    kid = _member("kid", family_group)
    kid.person.date_of_birth = datetime.date.today() - datetime.timedelta(days=365 * 10)
    kid.person.save()
    for who in ("ama", "kid"):
        c = _client(who, family_group)
        assert c.get(_url(hotel, "items/")).status_code == 403
        assert c.get(_url(hotel, f"items/{a['id']}/")).status_code == 403
        assert c.post(_url(hotel, "items/"), {"name": "x", "category": "other"}, format="json").status_code == 403
        assert c.get(_url(hotel, "room-templates/")).status_code == 403
        assert c.get(_url(hotel, "room-checks/")).status_code == 403
        assert c.get(_url(hotel, "items/appliances/")).status_code == 403


# --- moving ------------------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_moving_part_of_a_quantity_splits_and_the_same_thing_adds_up(hotel, ppl, family_group):  # noqa: F811
    boss, prop = _client("admin", family_group), hotel["prop"]
    r1, r2 = hotel["rooms"][0], hotel["rooms"][1]
    chairs = _add(boss, hotel, "Chair", r1, quantity=10)
    out = boss.post(_url(hotel, f"items/{chairs['id']}/move/"), {"component_id": str(r2.id), "quantity": 4}, format="json").json()
    assert out["item"]["quantity"] == 4 and out["left_behind"]["quantity"] == 6 and out["merged"] is False and _total(prop, "Chair") == 10
    out = boss.post(_url(hotel, f"items/{chairs['id']}/move/"), {"component_id": str(r2.id), "quantity": 6}, format="json").json()
    assert out["merged"] is True and out["item"]["quantity"] == 10 and _total(prop, "Chair") == 10
    assert PropertyItem.objects.filter(property=prop, name="Chair").count() == 1
    again = boss.post(_url(hotel, f"items/{chairs['id']}/move/"), {"component_id": str(r2.id)}, format="json")
    assert again.status_code == 400  # the old row has joined the other one
    broken = _add(boss, hotel, "Chair", r1, condition="broken")
    boss.post(_url(hotel, f"items/{broken['id']}/move/"), {"component_id": str(r2.id)}, format="json")
    assert PropertyItem.objects.filter(property=prop, name="Chair", component=r2).count() == 2 and _total(prop, "Chair") == 11  # not the same thing


@pytest.mark.django_db
def test_two_moves_of_the_same_stack_never_change_the_total(hotel, ppl, family_group):  # noqa: F811
    boss, prop = _client("admin", family_group), hotel["prop"]
    r1, r2, r3 = hotel["rooms"][:3]
    beds = _add(boss, hotel, "Bed", r1, quantity=5)
    first = boss.post(_url(hotel, f"items/{beds['id']}/move/"), {"component_id": str(r2.id), "quantity": 3}, format="json")
    second = boss.post(_url(hotel, f"items/{beds['id']}/move/"), {"component_id": str(r3.id), "quantity": 3}, format="json")  # only 2 are left
    assert first.status_code == 200 and second.status_code == 400 and _total(prop, "Bed") == 5
    third = boss.post(_url(hotel, f"items/{beds['id']}/move/"), {"component_id": str(r3.id), "quantity": 2}, format="json")
    assert third.status_code == 200 and _total(prop, "Bed") == 5
    for bad in (0, -1, "x", 99):
        assert boss.post(_url(hotel, f"items/{PropertyItem.objects.filter(component=r2).first().id}/move/"), {"component_id": str(r1.id), "quantity": bad}, format="json").status_code == 400
    assert _total(prop, "Bed") == 5


@pytest.mark.django_db
def test_things_move_only_into_live_rooms_of_the_same_property(hotel, ppl, family_group):  # noqa: F811
    boss = _client("admin", family_group)
    other = _second_house(ppl, family_group)
    elsewhere = parts.add(account=ppl["admin"], prop=other, name="Hall", component_type="room")
    a = _add(boss, hotel, "Rug", hotel["rooms"][0])
    assert boss.post(_url(hotel, f"items/{a['id']}/move/"), {"component_id": str(elsewhere.id)}, format="json").status_code == 400
    assert boss.post(_url(hotel, f"items/{a['id']}/move/"), {"component_id": str(hotel["rooms"][0].id)}, format="json").status_code == 400
    assert boss.post(_url(hotel, f"items/{a['id']}/move/"), {"component_id": None}, format="json").status_code == 200


@pytest.mark.django_db
def test_gone_keeps_the_history_and_part_of_a_quantity_can_go(hotel, ppl, family_group):  # noqa: F811
    boss, prop = _client("admin", family_group), hotel["prop"]
    a = _add(boss, hotel, "Plate", hotel["rooms"][0], quantity=6)
    assert boss.post(_url(hotel, f"items/{a['id']}/gone/"), {"reason": ""}, format="json").status_code == 400
    out = boss.post(_url(hotel, f"items/{a['id']}/gone/"), {"reason": "Broken", "quantity": 2}, format="json").json()
    assert out["item"]["quantity"] == 4 and out["gone"]["gone_reason"] == "Broken"
    assert boss.post(_url(hotel, f"items/{a['id']}/gone/"), {"reason": "Broken", "quantity": 9}, format="json").status_code == 400
    boss.post(_url(hotel, f"items/{a['id']}/gone/"), {"reason": "Sold"}, format="json")
    assert boss.get(_url(hotel, "items/")).json()["total"] == 0 and boss.get(_url(hotel, "items/"), {"gone": 1}).json()["total"] == 2
    assert boss.patch(_url(hotel, f"items/{a['id']}/"), {"name": "x"}, format="json").status_code == 400
    assert PropertyItem.objects.filter(property=prop).count() == 2


# --- templates and checks ----------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_template_adds_what_is_missing_once_and_all_or_nothing(hotel, ppl, family_group):  # noqa: F811
    boss, prop = _client("admin", family_group), hotel["prop"]
    r1, r2 = hotel["rooms"][:2]
    made = boss.post(_url(hotel, "room-templates/"), {"name": "Double room", "rows": [{"name": "Bed", "category": "bedding", "quantity": 1},
                                                                                      {"name": "Lamp", "category": "electronics", "quantity": 2}]}, format="json")
    assert made.status_code == 201
    tid = made.json()["id"]
    assert boss.post(_url(hotel, "room-templates/"), {"name": "double room", "rows": [{"name": "x", "category": "other"}]}, format="json").status_code == 400
    _add(boss, hotel, "Lamp", r1)
    use = _url(hotel, f"room-templates/{tid}/use/")
    got = boss.post(use, {"component_ids": [str(r1.id), str(r2.id)]}, format="json").json()
    assert got["items_added"] == 5  # a lamp was already in room 1 (whatever kind it was filed under): 1 + 2 lamps, and 2 beds
    assert _total(prop, "Lamp") == 4 and _total(prop, "Bed") == 2
    again = boss.post(use, {"component_ids": [str(r1.id), str(r2.id)]}, format="json").json()
    assert again["items_added"] == 0 and _total(prop, "Lamp") == 4 and _total(prop, "Bed") == 2
    other = _second_house(ppl, family_group)
    foreign = parts.add(account=ppl["admin"], prop=other, name="Hall", component_type="room")
    r3 = hotel["rooms"][2]
    for bad in ([str(r3.id), str(foreign.id)], [str(r3.id), "nonsense"], []):
        assert boss.post(use, {"component_ids": bad}, format="json").status_code == 400
    assert not PropertyItem.objects.filter(component=r3).exists()
    too_many = [str(r3.id)] * 3
    assert boss.post(use, {"component_ids": too_many}, format="json").status_code == 200  # the same room named twice is added once
    assert _total(prop, "Bed") == 3
    assert boss.patch(_url(hotel, f"room-templates/{tid}/"), {"rows": []}, format="json").status_code == 400
    assert boss.delete(_url(hotel, f"room-templates/{tid}/")).status_code == 204


@pytest.mark.django_db
def test_a_part_only_person_uses_templates_only_in_their_own_rooms(hotel, ppl, family_group):  # noqa: F811
    boss, prop = _client("admin", family_group), hotel["prop"]
    tid = boss.post(_url(hotel, "room-templates/"), {"name": "Single", "rows": [{"name": "Bed", "category": "bedding", "quantity": 1}]}, format="json").json()["id"]
    _give(ppl, hotel, "esi", ["edit"], hotel["rooms"][0])
    esi = _client("esi", family_group)
    use = _url(hotel, f"room-templates/{tid}/use/")
    assert esi.post(use, {"component_ids": [str(hotel["rooms"][0].id), str(hotel["rooms"][1].id)]}, format="json").status_code == 400
    assert not PropertyItem.objects.filter(property=prop).exists()
    assert esi.post(use, {"component_ids": [str(hotel["rooms"][0].id)]}, format="json").status_code == 200
    assert esi.post(_url(hotel, "room-templates/"), {"name": "Mine", "rows": [{"name": "x", "category": "other"}]}, format="json").status_code == 403
    assert esi.get(_url(hotel, "room-templates/")).status_code == 200


@pytest.mark.django_db
def test_a_room_check_updates_conditions_tells_maintenance_once_and_deletes_nothing(hotel, ppl, family_group):  # noqa: F811
    boss, prop = _client("admin", family_group), hotel["prop"]
    r1, r2 = hotel["rooms"][:2]
    bed, lamp, tv = (_add(boss, hotel, n, r1) for n in ("Bed", "Lamp", "TV"))
    other = _add(boss, hotel, "Other bed", r2)
    _give(ppl, hotel, "yaw", ["maintenance"], r1)
    start = boss.get(_url(hotel, "room-checks/start/"), {"component": str(r1.id)}).json()
    assert sorted(i["name"] for i in start["items"]) == ["Bed", "Lamp", "TV"] and all("value" not in i for i in start["items"])
    rows = [{"item_id": bed["id"], "found": True, "condition": "worn"}, {"item_id": lamp["id"], "found": True, "condition": "broken"},
            {"item_id": tv["id"], "found": False}]
    told = Notification.objects.filter(recipient=ppl["yaw"]).count()
    done = boss.post(_url(hotel, "room-checks/"), {"component_id": str(r1.id), "rows": rows, "note": "Night check"}, format="json")
    assert done.status_code == 201 and done.json()["problems"] == 2
    assert {PropertyItem.objects.get(id=i["id"]).condition for i in (bed, lamp, tv)} == {"worn", "broken", "missing"}
    assert PropertyItem.objects.filter(property=prop).count() == 4
    assert Notification.objects.filter(recipient=ppl["yaw"]).count() == told + 1
    assert boss.get(_url(hotel, "room-checks/"), {"component": str(r1.id)})["X-Total-Count"] == "1"
    clean = boss.post(_url(hotel, "room-checks/"), {"component_id": str(r1.id), "rows": [{"item_id": bed["id"], "found": True, "condition": "good"}]}, format="json")
    assert clean.status_code == 201 and Notification.objects.filter(recipient=ppl["yaw"]).count() == told + 1


@pytest.mark.django_db
def test_a_check_with_things_that_left_or_belong_elsewhere_is_refused_whole(hotel, ppl, family_group):  # noqa: F811
    boss = _client("admin", family_group)
    r1, r2 = hotel["rooms"][:2]
    stay, left, far = _add(boss, hotel, "Bed", r1), _add(boss, hotel, "Lamp", r1), _add(boss, hotel, "Chair", r2)
    other = _second_house(ppl, family_group)
    alien = PropertyItem.objects.create(property=other, component=parts.add(account=ppl["admin"], prop=other, name="Hall", component_type="room"), name="Vase")
    boss.post(_url(hotel, f"items/{left['id']}/move/"), {"component_id": str(r2.id)}, format="json")
    good = {"item_id": stay["id"], "found": True, "condition": "broken"}
    for bad in (left["id"], far["id"], str(alien.id), "nonsense"):
        r = boss.post(_url(hotel, "room-checks/"), {"component_id": str(r1.id), "rows": [good, {"item_id": bad, "found": True, "condition": "good"}]}, format="json")
        assert r.status_code == 400
    assert boss.post(_url(hotel, "room-checks/"), {"component_id": str(r1.id), "rows": [good, good]}, format="json").status_code == 400
    assert boss.post(_url(hotel, "room-checks/"), {"component_id": str(r1.id), "rows": [{"item_id": stay["id"], "found": True, "condition": "missing"}]}, format="json").status_code == 400
    assert PropertyItem.objects.get(id=stay["id"]).condition == "good" and not RoomCheck.objects.exists()
    _give(ppl, hotel, "esi", ["view"], r1)
    esi = _client("esi", family_group)
    assert esi.post(_url(hotel, "room-checks/"), {"component_id": str(r1.id), "rows": [good]}, format="json").status_code == 403
    assert esi.get(_url(hotel, "room-checks/start/"), {"component": str(r2.id)}).status_code == 400


# --- values and owners -------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_values_are_shown_only_to_the_owner_authority_finance_and_the_things_owner(hotel, ppl, family_group):  # noqa: F811
    boss = _client("admin", family_group)
    room = hotel["rooms"][0]
    house = _add(boss, hotel, "Fridge", room, value="1500.50")
    ama_id = str(ppl["ama"].person_id)
    hers = _add(boss, hotel, "Ama's drum", room, owner_kind="person", owner_person_id=ama_id, value="300")
    assert house["value"] == "1500.50" and hers["value"] == "300.00"
    _give(ppl, hotel, "ama", ["edit"], room)
    _give(ppl, hotel, "esi", ["view", "finance"])
    _give(ppl, hotel, "yaw", ["view", "edit"])
    ama, esi, yaw = _client("ama", family_group), _client("esi", family_group), _client("yaw", family_group)
    mine = {i["name"]: i for i in ama.get(_url(hotel, "items/")).json()["items"]}
    assert "value" not in mine["Fridge"] and mine["Fridge"]["value_shown"] is False and mine["Ama's drum"]["value"] == "300.00"
    assert all("value" in i for i in esi.get(_url(hotel, "items/")).json()["items"])
    assert all("value" not in i for i in yaw.get(_url(hotel, "items/")).json()["items"])
    assert yaw.patch(_url(hotel, f"items/{house['id']}/"), {"value": "1"}, format="json").status_code == 403
    assert ama.patch(_url(hotel, f"items/{hers['id']}/"), {"value": "250"}, format="json").json()["value"] == "250.00"
    assert yaw.post(_url(hotel, "items/"), {"name": "Rug", "category": "decoration", "value": "5", "component_id": str(room.id)}, format="json").status_code == 403


@pytest.mark.django_db
def test_nobody_takes_a_thing_by_changing_who_owns_it(hotel, ppl, family_group):  # noqa: F811
    boss = _client("admin", family_group)
    room = hotel["rooms"][0]
    hers = _add(boss, hotel, "Ama's drum", room, owner_kind="person", owner_person_id=str(ppl["ama"].person_id))
    _give(ppl, hotel, "yaw", ["edit"], room)
    yaw, ama = _client("yaw", family_group), _client("ama", family_group)
    url = _url(hotel, f"items/{hers['id']}/")
    assert yaw.patch(url, {"owner_kind": "property"}, format="json").status_code == 403
    assert yaw.patch(url, {"owner_kind": "person", "owner_person_id": str(ppl["yaw"].person_id)}, format="json").status_code == 403
    assert yaw.patch(url, {"condition": "worn"}, format="json").status_code == 200  # looking after it is fine
    assert PropertyItem.objects.get(id=hers["id"]).owner_person_id == ppl["ama"].person_id
    _give(ppl, hotel, "ama", ["view"], room)
    assert ama.patch(url, {"notes": "Mine"}, format="json").status_code == 200  # the owner, who can see it
    assert ama.patch(url, {"owner_kind": "property"}, format="json").status_code == 200  # the owner gives it away
    plain = _add(boss, hotel, "Sofa", room)
    assert yaw.patch(_url(hotel, f"items/{plain['id']}/"), {"owner_kind": "person", "owner_person_id": str(ppl["yaw"].person_id)}, format="json").status_code == 403
    assert yaw.post(_url(hotel, "items/"), {"name": "Lamp", "category": "other", "component_id": str(room.id), "owner_kind": "person",
                                           "owner_person_id": str(ppl["ama"].person_id)}, format="json").status_code == 403
    assert yaw.post(_url(hotel, "items/"), {"name": "My lamp", "category": "other", "component_id": str(room.id), "owner_kind": "person"}, format="json").status_code == 201
    assert boss.patch(_url(hotel, f"items/{plain['id']}/"), {"owner_kind": "other", "owner_name": "A guest"}, format="json").status_code == 200


# --- closing rooms -----------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_room_with_furniture_is_not_closed_but_the_whole_property_is_not_blocked(hotel, ppl, family_group):  # noqa: F811
    boss, prop, me = _client("admin", family_group), hotel["prop"], ppl["admin"]
    room = hotel["rooms"][3]
    a = _add(boss, hotel, "Wardrobe", room)
    with pytest.raises(Exception, match="There is furniture in it. Move it to the store room or another room first."):
        parts.close(account=me, prop=prop, component=room)
    with pytest.raises(Exception, match="furniture"):
        parts.close(account=me, prop=prop, component=hotel["main"])  # inside it
    assert items.furniture_in_the_way(prop, None) == []
    boss.post(_url(hotel, f"items/{a['id']}/move/"), {"component_id": str(hotel["store"].id)}, format="json")
    parts.close(account=me, prop=prop, component=room)
    boss.post(_url(hotel, f"items/{a['id']}/gone/"), {"reason": "Sold"}, format="json")
    parts.close(account=me, prop=prop, component=hotel["store"])  # a thing that has gone holds nothing


# --- household appliances ----------------------------------------------------------------------------------------------------


@pytest.fixture
def home(hotel, ppl, family_group):  # noqa: F811
    keeper = _member("hkeeper", family_group)
    _grant(keeper, family_group, hh.PERM_ADMIN)
    house = hh.create_household(account=keeper, family_group=family_group, data={"name": "Ama's flat", "category": "family_residence"})
    view = hh.view_of(hh.Ctx(keeper, family_group), house)
    nanny = _member("nanny", family_group)
    hh.add_member(account=keeper, household=house, view=view, person=ppl["ama"].person, occupancy="permanent_resident")
    hh.add_member(account=keeper, household=house, view=view, person=nanny.person, occupancy="caregiver")
    link = HouseholdProperty.objects.create(household=house, property=hotel["prop"], basis="family_owned")
    fridge = ops.add_appliance(account=keeper, household=house, view=view, name="Fridge", warranty_until=datetime.date.today() + datetime.timedelta(days=90))
    return {"house": house, "view": view, "keeper": keeper, "nanny": nanny, "link": link, "fridge": fridge}


@pytest.mark.django_db
def test_a_household_member_brings_an_appliance_and_it_stays_the_households(hotel, home, ppl, family_group):  # noqa: F811
    room = hotel["rooms"][0]
    _give(ppl, hotel, "ama", ["view"], room)
    ama = _client("ama", family_group)
    listed = ama.get(_url(hotel, "items/appliances/")).json()["appliances"]
    assert [(a["name"], a["brought"]) for a in listed] == [("Fridge", False)]
    got = ama.post(_url(hotel, "items/bring/"), {"appliance_id": str(home["fridge"].id), "component_id": str(room.id)}, format="json")
    assert got.status_code == 201 and got.json()["owner"]["kind"] == "household" and got.json()["owner"]["label"] == "Ama's flat"
    assert ama.get(_url(hotel, "items/appliances/")).json()["appliances"][0]["room"] == room.name
    assert items.room_of(home["fridge"], ppl["ama"]) == room.name
    assert items.room_of(home["fridge"], ppl["kofi"]) is None  # cannot see that room
    assert ama.post(_url(hotel, "items/bring/"), {"appliance_id": str(home["fridge"].id)}, format="json").status_code == 400  # twice
    assert ama.patch(_url(hotel, f"items/{got.json()['id']}/"), {"name": "Mine now"}, format="json").status_code == 400
    assert ama.patch(_url(hotel, f"items/{got.json()['id']}/"), {"owner_kind": "property"}, format="json").status_code == 400
    assert ama.patch(_url(hotel, f"items/{got.json()['id']}/"), {"condition": "worn"}, format="json").status_code == 200
    assert Appliance.objects.get(id=home["fridge"].id).household_id == home["house"].id
    boss = _client("admin", family_group)
    assert boss.get(_url(hotel, "items/")).json()["items"][0]["owner"]["label"] == "A household"  # the property's keeper is not in it


@pytest.mark.django_db
def test_only_members_of_a_household_living_here_may_bring_its_appliances(hotel, home, ppl, family_group):  # noqa: F811
    room = hotel["rooms"][0]
    for who in ("yaw", "esi", "nanny"):
        if who == "nanny":
            nanny = home["nanny"]
            from .test_property_stage2 import PASSWORD  # noqa: F401
            ppl["nanny"] = nanny
        _give(ppl, hotel, who, ["view", "edit"])
        c = _client(who, family_group)
        assert c.get(_url(hotel, "items/appliances/")).json()["appliances"] == []
        assert c.post(_url(hotel, "items/bring/"), {"appliance_id": str(home["fridge"].id), "component_id": str(room.id)}, format="json").status_code == 400
    assert not PropertyItem.objects.exists()
    other = _second_house(ppl, family_group)
    house2 = hh.create_household(account=home["keeper"], family_group=family_group, data={"name": "Elsewhere", "category": "individual"})
    v2 = hh.view_of(hh.Ctx(home["keeper"], family_group), house2)
    hh.add_member(account=home["keeper"], household=house2, view=v2, person=ppl["ama"].person, occupancy="permanent_resident")
    HouseholdProperty.objects.create(household=house2, property=other, basis="rented")
    kettle = ops.add_appliance(account=home["keeper"], household=house2, view=v2, name="Kettle")
    _give(ppl, hotel, "ama", ["view", "edit"])
    ama = _client("ama", family_group)
    assert [a["name"] for a in ama.get(_url(hotel, "items/appliances/")).json()["appliances"]] == ["Fridge"]
    assert ama.post(_url(hotel, "items/bring/"), {"appliance_id": str(kettle.id)}, format="json").status_code == 400  # lives at another property


@pytest.mark.django_db
def test_an_appliance_leaves_when_the_household_moves_out_or_it_is_deleted(hotel, home, ppl, family_group):  # noqa: F811
    room = hotel["rooms"][0]
    _give(ppl, hotel, "ama", ["view", "edit"])
    ama = _client("ama", family_group)
    item = ama.post(_url(hotel, "items/bring/"), {"appliance_id": str(home["fridge"].id), "component_id": str(room.id)}, format="json").json()
    parts.close(account=ppl["admin"], prop=hotel["prop"], component=room)  # an appliance never blocks closing
    assert ama.get(_url(hotel, f"items/{item['id']}/")).json()["component"] is None
    hh.end_property_link(account=home["keeper"], household=home["house"], link=home["link"])
    assert ama.get(_url(hotel, "items/")).json()["total"] == 0
    gone = PropertyItem.objects.get(id=item["id"])
    assert gone.gone_on and gone.gone_reason == items.GONE_MOVED_OUT
    assert ama.post(_url(hotel, "items/bring/"), {"appliance_id": str(home["fridge"].id)}, format="json").status_code == 400
    # the other way: the household list drops it
    link2 = HouseholdProperty.objects.create(household=home["house"], property=hotel["prop"], basis="family_owned")
    again = ama.post(_url(hotel, "items/bring/"), {"appliance_id": str(home["fridge"].id), "component_id": str(hotel["rooms"][1].id)}, format="json")
    assert again.status_code == 201 and link2
    Appliance.objects.get(id=home["fridge"].id).delete()
    assert ama.get(_url(hotel, "items/")).json()["total"] == 0
    assert PropertyItem.objects.get(id=again.json()["id"]).gone_reason == items.GONE_REMOVED


# --- private places and the console ------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_private_propertys_things_are_seen_by_nobody_else_the_console_included(ppl, family_group):  # noqa: F811
    prop = ps.propose_property(account=ppl["ama"], family_group=family_group, name="Ama's villa", ownership="individual", property_type="land")
    room = parts.add(account=ppl["ama"], prop=prop, name="Lounge", component_type="room")
    ama, admin = _client("ama", family_group), _client("admin", family_group)
    h = {"prop": prop}
    item = _add(ama, h, "Piano", room, value="9000")
    assert item["value"] == "9000.00"
    for c in (admin, _client("kofi", family_group)):
        assert c.get(_url(h, "items/")).status_code == 403
        assert c.get(_url(h, f"items/{item['id']}/")).status_code == 403
        assert c.post(_url(h, "items/"), {"name": "x", "category": "other"}, format="json").status_code == 403
        assert c.get(_url(h, "room-templates/")).status_code == 403
        assert c.get(_url(h, "room-checks/start/"), {"component": str(room.id)}).status_code == 403
    assert ama.post(_url(h, "room-templates/"), {"name": "Lounge", "rows": [{"name": "Sofa", "category": "furniture", "quantity": 2}]}, format="json").status_code == 201
    ps.grant_access(account=ppl["ama"], prop=prop, grantee=ppl["yaw"], actions=["edit"], purpose="Cleaner", component_ids=[room.id])
    yaw = _client("yaw", family_group)
    assert [i["name"] for i in yaw.get(_url(h, "items/")).json()["items"]] == ["Piano"]
    assert "value" not in yaw.get(_url(h, "items/")).json()["items"][0]


@pytest.mark.django_db
def test_endpoints_refuse_the_unsigned_and_unknown_things(hotel, ppl, family_group):  # noqa: F811
    from rest_framework.test import APIClient

    anon = APIClient()
    for path in ("items/", "items/appliances/", "room-templates/", "room-checks/"):
        assert anon.get(_url(hotel, path)).status_code in (401, 403)
    boss = _client("admin", family_group)
    nothing = "00000000-0000-0000-0000-000000000000"
    assert boss.get(_url(hotel, f"items/{nothing}/")).status_code == 400
    assert boss.post(_url(hotel, f"items/{nothing}/move/"), {}, format="json").status_code == 400
    assert boss.post(_url(hotel, f"items/{nothing}/fly/"), {}, format="json").status_code == 400
    assert boss.post(_url(hotel, f"room-templates/{nothing}/use/"), {"component_ids": ["x"]}, format="json").status_code == 400
    assert boss.patch(_url(hotel, f"room-templates/{nothing}/"), {"name": "x"}, format="json").status_code == 400
    assert boss.post(_url(hotel, "items/bring/"), {"appliance_id": nothing}, format="json").status_code == 400
    assert boss.post(_url(hotel, "room-checks/"), {"component_id": None, "rows": []}, format="json").status_code == 400
    assert boss.post(_url(hotel, "items/"), {"name": "", "category": "furniture"}, format="json").status_code == 400
    assert boss.post(_url(hotel, "items/"), {"name": "x", "category": "spaceship"}, format="json").status_code == 400
    assert boss.post(_url(hotel, "items/"), {"name": "x", "category": "tools", "quantity": 0}, format="json").status_code == 400
    assert boss.get(_url(hotel, "items/"), {"page": "x"}).status_code == 400
