"""A husband or wife shares the other's children; half, adoptive and step-siblings are siblings, the
same from either side, and the details say which parent they share."""

from types import SimpleNamespace

import pytest

from apps.departments.families import kinship
from apps.departments.families.models import FamilyMembership, FamilyRelationship
from apps.platform.identity.models import Person

from .test_d02_stage2 import client_for, fam  # noqa: F401

RT = FamilyRelationship.RelationshipType
G = {"mum": "female", "dad": "male", "ex": "male", "wife2": "female", "ama": "female", "kojo": "male"}
NAMES = {n: n.title() for n in (*G, "x")}


def rel(a, kind, b):
    return SimpleNamespace(id=f"{a}-{b}", from_person_id=a, to_person_id=b, relationship_type=kind, custom_label="")


def birth(a, b):
    return rel(a, RT.BIOLOGICAL_PARENT, b)


def married(a, b):
    return rel(a, RT.SPOUSE, b)


def parents(*rels):
    return {(d.from_person_id, d.to_person_id): d.relationship_type for d in kinship.through_marriage(list(rels))}


def kind(*rels, pair=("ama", "kojo")):
    everything = list(rels) + kinship.worked_out(list(rels))
    return kinship.siblings(everything, G).get(frozenset(pair), (None,))[0]


def test_a_wifes_child_is_the_husbands_too():
    assert parents(married("dad", "mum"), birth("mum", "ama")) == {("dad", "ama"): RT.BIOLOGICAL_PARENT}
    assert parents(married("dad", "mum"), rel("mum", RT.ADOPTIVE_PARENT, "ama")) == {("dad", "ama"): RT.ADOPTIVE_PARENT}


def test_with_another_parent_recorded_the_husband_is_the_step_parent():
    assert parents(married("dad", "mum"), birth("mum", "ama"), birth("ex", "ama")) == {("dad", "ama"): RT.STEP_PARENT}


def test_nothing_is_assumed_when_the_records_dont_say():
    assert parents(rel("dad", RT.FORMER_SPOUSE, "mum"), birth("mum", "ama")) == {}
    assert parents(married("dad", "mum"), married("dad", "wife2"), birth("dad", "ama")) == {}  # which wife?
    assert parents(married("dad", "mum"), birth("mum", "ama"), rel("dad", RT.GUARDIAN, "ama")) == {}
    assert parents(married("dad", "mum"), rel("mum", RT.STEP_PARENT, "ama")) == {}
    half = rel("ama", RT.HALF_SIBLING, "kojo")
    assert parents(married("dad", "mum"), birth("mum", "ama"), birth("mum", "kojo"), half) == {}
    known = parents(married("dad", "mum"), birth("mum", "ama"), birth("mum", "kojo"), birth("dad", "ama"), half)
    assert known == {("dad", "kojo"): RT.STEP_PARENT}


def test_husband_with_two_wives_is_father_of_both_wives_children():
    rels = [married("dad", "mum"), married("dad", "wife2"), birth("mum", "ama"), birth("wife2", "kojo")]
    assert parents(*rels) == {("dad", "ama"): RT.BIOLOGICAL_PARENT, ("dad", "kojo"): RT.BIOLOGICAL_PARENT}
    assert kind(*rels) == RT.PATERNAL_HALF_SIBLING


def test_kinds_of_siblings():
    assert kind(birth("mum", "ama"), birth("dad", "ama"), birth("mum", "kojo"), birth("dad", "kojo")) == RT.SIBLING
    assert kind(birth("mum", "ama"), birth("mum", "kojo")) == RT.SIBLING  # the other parent isn't known to differ
    assert kind(birth("mum", "ama"), birth("dad", "ama"), birth("mum", "kojo"), birth("ex", "kojo")) == RT.MATERNAL_HALF_SIBLING
    assert kind(birth("mum", "ama"), rel("mum", RT.ADOPTIVE_PARENT, "kojo")) == RT.ADOPTIVE_SIBLING
    assert kind(birth("mum", "ama"), rel("mum", RT.STEP_PARENT, "kojo")) == RT.STEP_SIBLING


def test_a_recorded_half_sibling_gets_its_side_from_the_parents_and_reads_the_same_both_ways():
    rels = [birth("mum", "ama"), birth("dad", "ama"), birth("mum", "kojo"), birth("ex", "kojo"), rel("ama", RT.HALF_SIBLING, "kojo")]
    assert kind(*rels) == RT.MATERNAL_HALF_SIBLING

    def seen(me):
        return {x["person_id"]: (x["is"], x["detail"]) for x in kinship.close_family(me, rels, NAMES, G) if x["group"] == "sibling"}

    assert seen("ama") == {"kojo": ("half-brother", "Same mother, Mum")}
    assert seen("kojo") == {"ama": ("half-sister", "Same mother, Mum")}
    alone = kinship.close_family("ama", [rel("kojo", RT.HALF_SIBLING, "ama")], NAMES, G)
    assert alone[0]["detail"] == "Which parent they share isn't recorded"


def test_words_for_close_family():
    rels = [married("dad", "mum"), birth("mum", "ama")]
    rels += kinship.worked_out(rels)
    assert [(x["name"], x["is"], x["detail"]) for x in kinship.close_family("dad", rels, NAMES, G)] == [
        ("Mum", "wife", ""), ("Ama", "daughter", "Through Mum")]
    assert [(x["name"], x["is"], x["relationship_id"]) for x in kinship.close_family("ama", rels, NAMES, G)] == [
        ("Dad", "father", None), ("Mum", "mother", "mum-ama")]


def couple(a, b, *rels):
    everything = list(rels) + kinship.worked_out(list(rels))
    return [(x["is"], x["detail"]) for x in kinship.close_family(a, everything, NAMES, G)
            if x["group"] == "partner" and x["person_id"] == b]


def test_parents_who_never_married_are_partners():
    rels = [birth("dad", "ama"), birth("mum", "ama"), birth("dad", "kojo"), birth("wife2", "kojo"), married("dad", "mum")]
    assert kind(*rels) == RT.PATERNAL_HALF_SIBLING
    assert couple("dad", "mum", *rels) == [("wife", "")]
    assert couple("dad", "wife2", *rels) == [("partner", "Kojo's mother")]
    assert couple("wife2", "dad", *rels) == [("partner", "Kojo's father")]
    assert parents(*rels) == {("mum", "kojo"): RT.STEP_PARENT}  # his wife, not his partner's child's mother


def test_a_partner_is_not_the_parent_of_the_others_child():
    assert parents(rel("dad", RT.PARTNER, "mum"), birth("mum", "ama")) == {}


def test_an_outside_child_is_not_given_to_the_wife():
    for other in (rel("dad", RT.PARTNER, "wife2"), rel("dad", RT.FORMER_PARTNER, "wife2"), rel("dad", RT.FORMER_SPOUSE, "wife2")):
        assert parents(married("dad", "mum"), other, birth("dad", "ama")) == {}
    # He already has a child with someone else, so whose this one is isn't said.
    assert ("mum", "ama") not in parents(married("dad", "mum"), birth("dad", "kojo"), birth("wife2", "kojo"), birth("dad", "ama"))


def test_a_couple_who_parted_stay_parted():
    rels = [married("dad", "mum"), rel("mum", RT.FORMER_SPOUSE, "dad"), birth("mum", "ama")]
    assert parents(*rels) == {} and couple("dad", "mum", *rels)[0][0] == "former wife"
    apart = [rel("dad", RT.FORMER_PARTNER, "mum"), birth("mum", "ama"), birth("dad", "ama")]
    assert couple("dad", "mum", *apart) == [("former partner", "Ama's mother")]


def test_adoption_keeps_both_families_apart():
    adopted = [birth("mum", "ama"), birth("ex", "ama"), rel("wife2", RT.ADOPTIVE_PARENT, "ama"), married("dad", "wife2")]
    assert parents(*adopted) == {}  # the records don't say he adopted her too
    assert couple("mum", "ex", *adopted) == [("partner", "Ama's father")]
    assert couple("mum", "wife2", *adopted) == []
    stepdad = [married("dad", "mum"), birth("mum", "ama"), rel("dad", RT.ADOPTIVE_PARENT, "ama")]
    assert parents(*stepdad) == {} and couple("dad", "mum", *stepdad) == [("wife", "")]


def test_a_disputed_record_is_not_built_on():
    doubtful = birth("mum", "ama")
    doubtful.verification_status = "disputed"
    assert parents(married("dad", "mum"), doubtful) == {}


def test_a_disputed_parent_makes_no_partners_or_siblings():
    claimed = birth("dad", "ama")
    claimed.verification_status = "disputed"
    rels = [claimed, birth("mum", "ama"), birth("dad", "kojo")]
    assert couple("mum", "dad", *rels) == []
    assert kinship.siblings(rels, G) == {}


def test_a_wife_too_young_to_be_the_mother_is_the_stepmother():
    import datetime

    rels, born = [married("dad", "mum"), birth("dad", "ama")], lambda y: datetime.date(y, 1, 1)
    assert [d.relationship_type for d in kinship.through_marriage(rels, {"mum": born(1998), "ama": born(1996)})] == [RT.STEP_PARENT]
    assert [d.relationship_type for d in kinship.through_marriage(rels, {"mum": born(1970), "ama": born(1996)})] == [RT.BIOLOGICAL_PARENT]


@pytest.fixture
def people(family_group):
    out = {}
    for name, gender in (("mum", "female"), ("dad", "male"), ("ama", "female"), ("kojo", "male")):
        out[name] = Person.objects.create(legal_name=f"{name.title()} Boateng", preferred_name=name.title(), gender=gender)
        FamilyMembership.objects.create(family_group=family_group, person=out[name], status="active")
    return out


def _record(c, a, kind_, b):
    return c.post("/api/v1/families/relationships/", {"from_person_id": str(a.id), "to_person_id": str(b.id),
                                                      "relationship_type": kind_}, format="json")


@pytest.mark.django_db
def test_the_tree_and_profile_show_shared_children(fam, family_group, people):  # noqa: F811
    c = client_for(fam["ada"], family_group)
    assert _record(c, people["dad"], "spouse", people["mum"]).status_code == 201
    assert _record(c, people["mum"], "biological_parent", people["ama"]).status_code == 201
    tree = c.get("/api/v1/families/tree/").json()
    assert [(r["from"], r["to"]) for r in tree["relationships"] if r["derived"]] == [(str(people["dad"].id), str(people["ama"].id))]
    prof = c.get(f"/api/v1/families/people/{people['dad'].id}/").json()
    assert [(x["name"], x["is"]) for x in prof["close_family"]] == [("Mum", "wife"), ("Ama", "daughter")]
    assert FamilyRelationship.objects.count() == 2  # nothing was stored


@pytest.mark.django_db
def test_saying_which_side_completes_a_half_sibling(fam, family_group, people):  # noqa: F811
    c = client_for(fam["ada"], family_group)
    assert _record(c, people["ama"], "half_sibling", people["kojo"]).status_code == 201
    r = _record(c, people["kojo"], "maternal_half_sibling", people["ama"])
    assert r.status_code == 201 and r.json()["relationship_type"] == "maternal_half_sibling"
    assert _record(c, people["kojo"], "adoptive_sibling", people["ama"]).status_code == 400
    tree = c.get("/api/v1/families/tree/").json()
    assert [s["type"] for s in tree["siblings"]] == ["maternal_half_sibling"]


@pytest.mark.django_db
def test_partners_who_marry_replace_the_old_record(fam, family_group, people):  # noqa: F811
    ada, kofi = client_for(fam["ada"], family_group), client_for(fam["kofi"], family_group)
    assert _record(ada, people["dad"], "partner", people["mum"]).status_code == 201
    r = _record(kofi, people["mum"], "spouse", people["dad"])
    assert r.status_code == 201 and r.json()["relationship_type"] == "spouse"
    current = ada.get("/api/v1/families/relationships/").json()
    assert [x["relationship_type"] for x in current] == ["spouse"]


@pytest.mark.django_db
def test_an_exported_file_keeps_partners_unmarried(fam, family_group, people):  # noqa: F811
    from apps.departments.families import gedcom

    c = client_for(fam["ada"], family_group)
    _record(c, people["dad"], "partner", people["mum"])
    text = gedcom.export(fam["ada"], family_group)
    parsed, errors = gedcom.parse(text)
    assert not errors and [f["stat"] for f in parsed["families"].values()] == ["not married"]


@pytest.mark.django_db
def test_marrying_again_starts_its_own_dates(fam, family_group, people):  # noqa: F811
    kofi = client_for(fam["kofi"], family_group)
    first = {"from_person_id": str(people["dad"].id), "to_person_id": str(people["mum"].id), "relationship_type": "former_spouse",
             "start_date": "2001-01-01", "end_date": "2015-01-01"}
    assert kofi.post("/api/v1/families/relationships/", first, format="json").status_code == 201
    r = kofi.post("/api/v1/families/relationships/", {**first, "relationship_type": "spouse", "start_date": "2020-01-01", "end_date": ""}, format="json")
    assert r.status_code == 201, r.content
    row = FamilyRelationship.objects.get(id=r.json()["id"])
    assert str(row.start_date) == "2020-01-01" and row.end_date is None
