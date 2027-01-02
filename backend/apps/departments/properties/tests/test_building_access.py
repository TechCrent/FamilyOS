"""Building work over HTTP, and who sees what: amounts, parts, ordinary members, the console, and private properties."""

import pytest

from apps.departments.finance import area_money as am
from apps.departments.finance.models import Transaction
from apps.departments.places.models import PlaceRequest
from apps.departments.properties import building as b
from apps.departments.properties import building_money as bm
from apps.departments.properties import parts
from apps.departments.properties import services as ps
from apps.departments.properties.models import PropertyEvent
from apps.platform.notifications.models import Notification

from .building_setup import (TODAY, agreed_cost, build_family, client, console, cost, family_house, give, house_book, manage, project, stage)

pytestmark = pytest.mark.django_db


def _url(prop, tail=""):
    return f"/api/v1/properties/{prop.id}/building/{tail}"


@pytest.fixture
def w(family_group):
    p = build_family(family_group)
    prop = family_house(p, family_group)
    give(p, prop, "kofi", ["edit", "view"])
    give(p, prop, "esi", ["finance", "view"])
    give(p, prop, "yaw", ["view"])
    book, bank = house_book(p, family_group, prop, keeper=p["esi"])
    manage(book, p["esi"], p["boss"])
    return {"p": p, "prop": prop, "book": book, "bank": bank, "fg": family_group}


def test_the_whole_flow_over_http_with_the_shapes_screens_are_built_from(w):
    p, prop, bank, fg = w["p"], w["prop"], w["bank"], w["fg"]
    kofi, esi, ama = client("kofi", fg), client("esi", fg), client("ama", fg)
    r = kofi.post(_url(prop), {"name": "New wing", "notes": "Two floors"}, format="json")
    assert r.status_code == 201
    proj = r.json()
    assert proj["status"] == "planned" and proj["limit"] == "1000.00" and proj["can"]["add_stage"] and proj["stages"] == []
    r = kofi.post(_url(prop, f"{proj['id']}/stages/"), {"name": "Foundation", "budget": "5000"}, format="json")
    assert r.status_code == 201
    st = r.json()["stages"][0]
    assert st["budget"] == "5000.00" and st["can"]["add_cost"] and r.json()["this"]["stage_id"] == st["id"]
    r = kofi.post(_url(prop, f"stages/{st['id']}/costs/"), {"what": "Digging", "amount": "600", "contractor_name": "Kofi Mensah"}, format="json")
    assert r.status_code == 201
    c1 = r.json()["stages"][0]["costs"][0]
    assert c1["status"] == "agreed" and r.json()["this"]["cost_id"] == c1["id"] and c1["can"]["ask"] and not c1["can"]["pay"]
    r = kofi.post(_url(prop, f"stages/{st['id']}/costs/"), {"what": "More digging", "amount": "600", "contractor_name": "kofi mensah"}, format="json")
    waiting = [c for c in r.json()["stages"][0]["costs"] if c["status"] == "waiting"][0]
    assert waiting["over_limit"] and waiting["request"]["kind"] == "build_cost" and waiting["can"]["withdraw"]
    # the editor asks for money; the one with the money access pays it
    r = kofi.post(_url(prop, f"costs/{c1['id']}/pay/"), {"amount": "250"}, format="json")
    assert r.status_code == 201
    asked = r.json()["stages"][0]["costs"][0]["payments"][0]
    assert asked["state"] == "asked" and r.json()["stages"][0]["costs"][0]["left"] is None  # amounts of money paid stay hidden from an editor
    shown = esi.get(_url(prop, proj["id"] + "/")).json()
    row = shown["stages"][0]["costs"][0]
    assert row["left"] == "350.00" and row["asked"] == "250.00" and row["payments"][0]["can"] == {"pay": True, "decline": True, "withdraw": False, "undo": False}
    assert shown["pay_accounts"] == [{"id": str(bank.id), "name": "Bank", "currency": "GHS", "waiting_for": None}]
    r = esi.post(_url(prop, f"payments/{asked['id']}/pay/"), {"account_id": str(bank.id)}, format="json")
    assert r.status_code == 200
    paid = r.json()["stages"][0]["costs"][0]
    assert (paid["paid"], paid["asked"], paid["left"]) == ("250.00", "0.00", "350.00") and paid["payments"][0]["state"] == "paid"
    assert paid["payments"][0]["can"]["undo"] and r.json()["figures"]["paid"] == "250.00"
    r = esi.post(_url(prop, f"payments/{asked['id']}/undo/"), {"reason": "Wrong day"}, format="json")
    assert r.json()["stages"][0]["costs"][0]["payments"][0]["state"] == "undone"
    assert esi.post(_url(prop, f"costs/{c1['id']}/pay/"), {"amount": "9999"}, format="json").status_code == 400
    listing = esi.get(_url(prop))
    assert listing.status_code == 200 and listing["X-Total-Count"] == "1"
    body = listing.json()
    assert body["total"] == 1 and body["page_size"] == 10 and body["spent"] == [] and body["currency"] == "GHS"
    assert body["can"] == {"add": False, "set_limit": False, "link": True}
    assert ama.get(_url(prop)).json()["projects"] == []  # an ordinary member sees there is a property, nothing more


def test_ten_a_page_and_a_status_filter(w):
    p, prop, fg = w["p"], w["prop"], w["fg"]
    for n in range(12):
        project(p, prop, name=f"Project {n:02d}")
    c = client("kofi", fg)
    first = c.get(_url(prop))
    assert first["X-Total-Count"] == "12" and len(first.json()["projects"]) == 10
    assert len(c.get(_url(prop), {"page": 2}).json()["projects"]) == 2
    assert c.get(_url(prop), {"status": "going"}).json()["total"] == 0


def test_someone_who_only_views_sees_the_work_without_any_money_in_it(w):
    p, prop, fg = w["p"], w["prop"], w["fg"]
    proj = project(p, prop)
    st = stage(p, prop, proj, budget="5000")
    agreed_cost(p, prop, st, amount="800")
    shown = client("yaw", fg).get(_url(prop, f"{proj.id}/")).json()
    assert shown["name"] == "New wing" and shown["limit"] is None and shown["figures"] is None and shown["history"] == []
    assert shown["stages"][0]["budget"] is None and shown["stages"][0]["costs"] == [] and shown["stages"][0]["figures"] is None
    assert not any(x in str(shown) for x in ("800", "5000", "Digging", "Kofi Mensah"))
    assert shown["can"]["edit"] is False and shown["can"]["add_stage"] is False


def test_someone_with_one_part_only_sees_that_parts_work_and_nothing_of_the_rest(w):
    p, prop, fg = w["p"], w["prop"], w["fg"]
    wing_a = parts.add(account=p["boss"], prop=prop, name="Wing A", component_type="building")
    wing_b = parts.add(account=p["boss"], prop=prop, name="Wing B", component_type="building")
    mine = project(p, prop, name="Wing A works", component_id=str(wing_a.id), who="boss")
    theirs = project(p, prop, name="Wing B works", component_id=str(wing_b.id), who="boss")
    whole = project(p, prop, name="Whole works", who="boss")
    st_b, st_w = stage(p, prop, theirs, who="boss", budget="777"), stage(p, prop, whole, who="boss", budget="888")
    agreed_cost(p, prop, st_b, who="boss", amount="321")
    st_a = stage(p, prop, mine, who="boss", budget="100")
    give(p, prop, "ama", ["view"], wing_a)
    ama = client("ama", fg)
    body = ama.get(_url(prop)).json()
    assert [x["name"] for x in body["projects"]] == ["Wing A works"] and body["total"] == 1
    assert body["projects"][0]["limit"] is None and body["projects"][0]["stages"][0]["budget"] is None
    assert ama.get(_url(prop, f"{theirs.id}/")).status_code in (403, 404)
    assert ama.get(_url(prop, f"{whole.id}/")).status_code in (403, 404)
    # As amounts are written: a bare "321" can turn up by chance inside a time or an id.
    assert not [x for x in ("321.00", "777.00", "888.00") if x in str(body)]
    # a part editor plans their part, sees its money plan, but nobody else's, and can't touch the rest
    give(p, prop, "ama", ["edit"], wing_a)
    yaw = client("ama", fg)
    r = yaw.post(_url(prop, f"stages/{st_a.id}/costs/"), {"what": "Bricks", "amount": "40", "contractor_name": "Yaw"}, format="json")
    assert r.status_code == 201 and r.json()["stages"][0]["budget"] == "100.00"
    assert yaw.post(_url(prop, f"stages/{st_b.id}/costs/"), {"what": "Bricks", "amount": "40"}, format="json").status_code in (403, 404)
    assert yaw.post(_url(prop, f"stages/{st_w.id}/costs/"), {"what": "Bricks", "amount": "40"}, format="json").status_code in (403, 404)
    assert [x["name"] for x in yaw.get(_url(prop)).json()["projects"]] == ["Wing A works"]
    assert yaw.get(_url(prop)).json()["can"]["add"] is True


def test_a_member_with_no_access_and_someone_from_another_family_cannot_use_it(w, other_family):
    p, prop, fg = w["p"], w["prop"], w["fg"]
    proj = project(p, prop)
    ama = client("ama", fg)
    assert ama.post(_url(prop), {"name": "Mine"}, format="json").status_code == 403
    assert ama.post(_url(prop, f"{proj.id}/stages/"), {"name": "Mine"}, format="json").status_code in (403, 404)
    assert ama.patch(_url(prop, f"{proj.id}/"), {"name": "x"}, format="json").status_code in (403, 404)


def test_the_console_may_propose_and_see_a_family_property_but_never_pays(w):
    p, prop, fg = w["p"], w["prop"], w["fg"]
    con = console(p["boss"])
    proj = project(p, prop, who="kofi")
    st = stage(p, prop, proj, who="kofi")
    c = agreed_cost(p, prop, st, amount="800")
    from apps.departments.properties import views_building as vb

    assert len(vb.listing(con, prop, ps.actions_for(con, prop), {})[0]["projects"]) == 1
    out = bm.pay_cost(account=con, prop=prop, cost=c, d={"amount": "100", "date": str(TODAY)})
    assert out.status == "asked"
    assert not Transaction.objects.filter(source_type="building").exists()
    assert con.id


# --- private -------------------------------------------------------------------------------------------------------------------


@pytest.fixture
def private(family_group):
    p = build_family(family_group)
    prop = ps.propose_property(account=p["ama"], family_group=family_group, name="Ama's Secret Plot", ownership="individual", property_type="land")
    book = am.set_book(actor=p["ama"], family=family_group, kind="property", area_id=prop.id, create=True, name="Ama book")
    from apps.departments.finance import services as fin

    bank = fin.add_account(actor=p["ama"], entity=book, name="Ama bank", currency="GHS", opening_balance="90000")
    prop.refresh_from_db()
    return {"p": p, "prop": prop, "book": book, "bank": bank, "fg": family_group}


def test_a_private_property_costs_are_the_owners_alone_and_nobody_is_asked(private):
    p, prop, bank = private["p"], private["prop"], private["bank"]
    proj = project(p, prop, who="ama", name="Secret house")
    st = stage(p, prop, proj, who="ama", name="Walls")
    big = cost(p, prop, st, who="ama", amount="50000", contractor_name="Secret Builder")
    assert big.status == "agreed" and big.over_limit is False and big.reason == "owner alone"
    assert not PlaceRequest.objects.filter(kind__in=("build_cost", "build_limit")).exists()
    one = bm.pay_cost(account=p["ama"], prop=prop, cost=big, d={"amount": "20000", "date": str(TODAY), "account_id": str(bank.id)})
    assert one.status == "paid"
    # limit changes are at once for the owner too
    _, asked = b.update_project(account=p["ama"], prop=prop, project=proj, d={"limit": "1000000"})
    assert asked is None


def test_nothing_of_a_private_propertys_building_reaches_anyone_else(private):
    p, prop, bank, fg = private["p"], private["prop"], private["bank"], private["fg"]
    proj = project(p, prop, who="ama", name="Secret house")
    st = stage(p, prop, proj, who="ama", name="Walls")
    big = cost(p, prop, st, who="ama", amount="50000", contractor_name="Secret Builder")
    bm.pay_cost(account=p["ama"], prop=prop, cost=big, d={"amount": "20000", "date": str(TODAY), "account_id": str(bank.id)})
    for who in ("kofi", "boss", "yaw"):
        c = client(who, fg)
        assert c.get(_url(prop)).status_code in (403, 404), who
        assert c.post(_url(prop), {"name": "Mine"}, format="json").status_code in (403, 404), who
        assert c.get(_url(prop, f"{proj.id}/")).status_code in (403, 404), who
    con = console(p["boss"])
    assert ps.actions_for(con, prop) == set()
    assert Notification.objects.exclude(recipient=p["ama"]).filter(title__icontains="building").count() == 0
    secrets = ("Secret house", "Secret Builder", "50000", "20000", "50,000", "20,000")
    for e in PropertyEvent.objects.filter(property=prop):  # the history is read by whoever may view the property: no amounts or contractors
        assert not any(s in e.note for s in secrets[1:]), e.note
    tx = Transaction.objects.get(source_type="building")
    assert not any(s in tx.description for s in secrets + ("Ama's Secret Plot",))
    from apps.platform.audit.models import AuditRecord as AuditLog

    for row in AuditLog.objects.all():
        assert not any(s in row.summary for s in ("Secret house", "Secret Builder", "Secret Plot")), row.summary  # Finance's own line for money in a book keeps its amount, as for any record
    assert Notification.objects.filter(title__icontains="Secret").exclude(recipient=p["ama"]).count() == 0


def test_a_grantee_on_a_private_property_plans_but_does_not_agree_costs(private):
    p, prop, fg = private["p"], private["prop"], private["fg"]
    ps.grant_access(account=p["ama"], prop=prop, grantee=p["kofi"], actions=["edit", "view"], purpose="Helps")
    proj = project(p, prop, who="kofi", name="Plan only")
    st = stage(p, prop, proj, who="kofi")
    with pytest.raises(Exception, match="owner"):
        cost(p, prop, st, who="kofi", amount="10")
    assert client("kofi", fg).get(_url(prop)).json()["projects"][0]["stages"][0]["can"]["add_cost"] is False
