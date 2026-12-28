"""D02 Stage 2: membership lifecycle, identity privacy, genealogy verification,
corrections, merges, archive, accounts, directory and GEDCOM."""

import datetime

import pytest
from rest_framework.test import APIClient

from apps.platform.authz.models import Permission, Role, RoleAssignment
from apps.departments.families.models import (
    ArchiveItem,
    FamilyMembership,
    FamilyRelationship,
    IdentityMerge,
)
from apps.platform.identity.models import Person, UserAccount

PW = "CorrectHorseBattery1!"


@pytest.fixture
def fam(db, family_group):
    """A family with: ada (manager), kofi (verifier), esi (archive manager),
    yaw (plain member), and an outsider in another family."""
    perms = {}
    for code in ("d02.members.manage", "d02.genealogy.verify", "d02.archive.manage"):
        perms[code] = Permission.objects.get_or_create(code=code, defaults={"name": code, "department": "D02"})[0]
    people = {}
    for name, dob, perm in (("ada", "1980-01-01", "d02.members.manage"), ("kofi", "1975-05-05", "d02.genealogy.verify"),
                            ("esi", "1985-03-03", "d02.archive.manage"), ("yaw", "1990-07-07", None),
                            ("ben", "1982-02-02", "d02.members.manage")):
        p = Person.objects.create(legal_name=f"{name.title()} Mensah", preferred_name=name.title(),
                                  date_of_birth=datetime.date.fromisoformat(dob))
        acc = UserAccount.objects.create_user(username=name, password=PW, person=p)
        FamilyMembership.objects.create(family_group=family_group, person=p, status="active")
        if perm:
            role = Role.objects.create(family_group=family_group, code=f"r-{name}", name=name, department="D02")
            role.permissions.add(perms[perm])
            RoleAssignment.objects.create(account=acc, family_group=family_group, role=role)
        people[name] = acc
    return people


def client_for(account, fg):
    c = APIClient()
    c.force_authenticate(account)
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(fg.id)
    return c


def act(c, action, **data):
    return c.post(f"/api/v1/families/actions/{action}/", data, format="json")


def submit(c, name, **extra):
    r = act(c, "submit-person", legal_name=name, **extra)
    assert r.status_code == 200, r.json()
    return r.json()


def ancestor(c, confirmer, name, **extra):
    """Someone added as deceased waits for a second person, so a second manager confirms them."""
    out = submit(c, name, is_deceased=True, **extra)
    assert out["status"] == "pending"
    r = confirmer.post(f"/api/v1/families/members/{out['membership_id']}/status/", {"status": "active"}, format="json")
    assert r.json()["status"] == "deceased", r.json()
    return out


# --- identity privacy -----------------------------------------------------------------------------


@pytest.mark.django_db
def test_global_identity_is_not_globally_visible(fam, family_group, other_family, other_account):
    FamilyMembership.objects.create(family_group=other_family, person=other_account.person, status="active")
    stranger = APIClient()
    stranger.force_authenticate(other_account)
    listed = stranger.get("/api/v1/identity/people/?q=Mensah").json()
    assert listed == []
    assert stranger.get(f"/api/v1/identity/people/{fam['yaw'].person_id}/").status_code == 403
    assert stranger.get("/api/v1/identity/people/duplicate-candidates/?q=Mensah").json()["candidates"] == []
    # A family member does see their own family.
    yaw = APIClient()
    yaw.force_authenticate(fam["yaw"])
    assert any(p["display_name"] == "Ada" for p in yaw.get("/api/v1/identity/people/?q=Mensah").json())


# --- membership -----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_member_submission_waits_for_manager_and_duplicates_need_confirming(fam, family_group):
    yaw, ada = client_for(fam["yaw"], family_group), client_for(fam["ada"], family_group)
    out = submit(yaw, "Akua Mensah", date_of_birth="2010-02-02")
    assert out["status"] == "pending"
    # The whole family sees them, marked as waiting.
    kofi = client_for(fam["kofi"], family_group)
    for c in (kofi, yaw):
        assert next(r for r in c.get("/api/v1/families/members/").json() if r["display_name"] == "Akua Mensah")["unconfirmed"] is True
    assert kofi.get(f"/api/v1/families/people/{out['person_id']}/").status_code == 200
    # Same name again: flagged as a possible duplicate.
    dup = act(yaw, "submit-person", legal_name="Akua Mensah")
    assert dup.status_code == 400 and dup.json()["error"]["code"] == "possible_duplicate"
    assert act(yaw, "submit-person", legal_name="Akua Mensah", confirm_duplicate=True).status_code == 200
    # Plain members can't decide; managers can, with history kept.
    mid = out["membership_id"]
    assert yaw.post(f"/api/v1/families/members/{mid}/status/", {"status": "active"}, format="json").status_code == 403
    assert ada.post(f"/api/v1/families/members/{mid}/status/", {"status": "active"}, format="json").status_code == 200
    m = FamilyMembership.objects.get(id=mid)
    assert m.status == "active" and m.joined_on and m.events.filter(event_type="status_changed").exists()
    assert fam["yaw"].notifications.filter(title__icontains="approved").exists()


@pytest.mark.django_db
def test_membership_transitions_reasons_and_no_self_decisions(fam, family_group):
    ada = client_for(fam["ada"], family_group)
    yaw_m = FamilyMembership.objects.get(person=fam["yaw"].person)
    ada_m = FamilyMembership.objects.get(person=fam["ada"].person)
    url = f"/api/v1/families/members/{yaw_m.id}/status/"
    assert ada.post(url, {"status": "suspended"}, format="json").status_code == 400  # reason needed
    assert ada.post(url, {"status": "suspended", "reason": "Under review"}, format="json").status_code == 200
    assert ada.post(url, {"status": "pending"}, format="json").status_code == 400  # not a valid transition
    assert ada.post(f"/api/v1/families/members/{ada_m.id}/status/", {"status": "suspended", "reason": "test"},
                    format="json").status_code == 403
    # Suspended members lose access to the family.
    assert client_for(fam["yaw"], family_group).get("/api/v1/families/members/").status_code == 403
    # Deceased: person marked, a death life event created.
    assert ada.post(url, {"status": "active"}, format="json").status_code == 200
    # A living member's death needs a second person.
    reported = ada.post(url, {"status": "deceased", "reason": "Passed away", "date_of_death": "2026-01-02"}, format="json")
    assert reported.status_code == 202 and reported.json()["status"] == "active"
    confirmed = client_for(fam["kofi"], family_group).post(
        f"/api/v1/families/life-status/{reported.json()['report']['id']}/confirm/")
    assert confirmed.status_code == 200, confirmed.content
    p = Person.objects.get(id=fam["yaw"].person_id)
    assert p.is_deceased and p.date_of_death == datetime.date(2026, 1, 2)
    assert p.life_events.filter(event_type="death").exists()
    # "Reactivating" someone who has died keeps them recorded as deceased.
    assert ada.post(url, {"status": "active"}, format="json").json()["status"] == "deceased"


@pytest.mark.django_db
def test_branches_and_existing_person_need_manager(fam, family_group, other_person):
    yaw, ada = client_for(fam["yaw"], family_group), client_for(fam["ada"], family_group)
    assert yaw.post("/api/v1/families/branches/", {"name": "Kumasi"}, format="json").status_code == 403
    assert ada.post("/api/v1/families/branches/", {"name": "Kumasi"}, format="json").status_code == 201
    assert ada.post("/api/v1/families/branches/", {"name": "kumasi"}, format="json").status_code == 400
    assert yaw.post("/api/v1/families/members/add/", {"public_id": other_person.public_id}, format="json").status_code == 403
    assert ada.post("/api/v1/families/members/add/", {"public_id": other_person.public_id}, format="json").status_code == 201
    assert ada.post("/api/v1/families/members/add/", {"public_id": other_person.public_id}, format="json").status_code == 400


# --- profiles -------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_profile_field_privacy_follows_the_person(fam, family_group):
    yaw, ada = client_for(fam["yaw"], family_group), client_for(fam["ada"], family_group)
    act(yaw, "profile-update", occupation="Engineer", residence_town="Accra", privacy={"occupation": "private"})
    seen = ada.get(f"/api/v1/families/people/{fam['yaw'].person_id}/").json()
    assert seen["date_of_birth"] is None and "date_of_birth" in seen["hidden"]  # private by default
    assert seen["occupation"] is None and seen["residence_town"] is None
    mine = yaw.get(f"/api/v1/families/people/{fam['yaw'].person_id}/").json()
    assert mine["occupation"] == "Engineer" and mine["privacy"]["occupation"] == "private"
    act(yaw, "profile-update", privacy={"date_of_birth": "family"})
    assert ada.get(f"/api/v1/families/people/{fam['yaw'].person_id}/").json()["date_of_birth"] == "1990-07-07"
    # Directory filters can't be used to probe private fields.
    assert ada.get("/api/v1/families/members/?occupation=Engineer").json() == []


# --- corrections ----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_legal_corrections_need_a_document_and_another_reviewer(fam, family_group, monkeypatch):
    yaw, kofi, ada = (client_for(fam[n], family_group) for n in ("yaw", "kofi", "ada"))
    akua = submit(ada, "Akua Mensah", date_of_birth="2001-01-01")["person_id"]
    r = act(yaw, "correction-submit", person_id=akua, field="date_of_birth", new_value="2001-02-01",
            reason="Birth certificate shows February")
    assert r.status_code == 200 and r.json()["status"] == "pending"
    cid = r.json()["id"]
    assert act(yaw, "correction-review", id=cid, approve=True).status_code == 403  # submitter
    assert act(ada, "correction-review", id=cid, approve=True).status_code == 403  # manager can't do legal details
    assert act(kofi, "correction-review", id=cid, approve=True).status_code == 400  # needs a document
    monkeypatch.setattr("apps.departments.families.services.can_view_record", lambda **k: True)
    assert act(yaw, "evidence-add", kind="correction", id=cid, document_id="7d1b6a0e-0000-4000-8000-000000000001").status_code == 200
    assert act(kofi, "correction-review", id=cid, approve=True).status_code == 200
    assert str(Person.objects.get(id=akua).date_of_birth) == "2001-02-01"
    # Only the person, submitter and reviewers see correction values.
    esi = client_for(fam["esi"], family_group)
    assert esi.get(f"/api/v1/families/people/{akua}/").json()["corrections"] == []
    # Someone else's personal (non-legal) details can't be "corrected" by others.
    assert act(yaw, "correction-submit", person_id=str(fam["ada"].person_id), field="occupation", new_value="x",
               reason="I think this is right").status_code == 403


@pytest.mark.django_db
def test_legal_name_correction_keeps_old_name(fam, family_group, monkeypatch):
    ada, kofi = client_for(fam["ada"], family_group), client_for(fam["kofi"], family_group)
    pid = submit(ada, "Kwame Mensa")["person_id"]
    monkeypatch.setattr("apps.departments.families.services.can_view_record", lambda **k: True)
    cid = act(ada, "correction-submit", person_id=pid, field="legal_name", new_value="Kwame Mensah", reason="Spelling on records",
              document_id="7d1b6a0e-0000-4000-8000-000000000002").json()["id"]
    assert act(kofi, "correction-review", id=cid, approve=True).status_code == 200
    p = Person.objects.get(id=pid)
    assert p.legal_name == "Kwame Mensah" and p.name_variations.filter(name="Kwame Mensa", name_type="historical").exists()


# --- relationships and verification ---------------------------------------------------------------


@pytest.mark.django_db
def test_relationship_verification_separation_and_evidence(fam, family_group, monkeypatch):
    yaw, kofi = client_for(fam["yaw"], family_group), client_for(fam["kofi"], family_group)
    ada_id, yaw_id = str(fam["ada"].person_id), str(fam["yaw"].person_id)
    r = yaw.post("/api/v1/families/relationships/", {"from_person_id": ada_id, "to_person_id": yaw_id,
                                                      "relationship_type": "adoptive_parent"}, format="json")
    assert r.status_code == 201 and r.json()["verification_status"] == "reported"
    rid = r.json()["id"]
    # Recorded relationships with outsiders are refused.
    outsider = Person.objects.create(legal_name="Not Family")
    assert yaw.post("/api/v1/families/relationships/", {"from_person_id": ada_id, "to_person_id": str(outsider.id),
                                                         "relationship_type": "sibling"}, format="json").status_code == 403
    assert act(kofi, "verify", kind="relationship", id=rid, decision="verify").status_code == 400  # no evidence
    act(yaw, "evidence-add", kind="relationship", id=rid, source="Family Bible entry")
    assert FamilyRelationship.objects.get(id=rid).verification_status == "evidence_submitted"
    assert act(kofi, "verify", kind="relationship", id=rid, decision="verify").status_code == 400  # sensitive: needs a document
    monkeypatch.setattr("apps.departments.families.services.can_view_record", lambda **k: True)
    act(yaw, "evidence-add", kind="relationship", id=rid, document_id="7d1b6a0e-0000-4000-8000-000000000003")
    assert act(yaw, "verify", kind="relationship", id=rid, decision="verify").status_code == 403  # not a verifier
    assert act(kofi, "verify", kind="relationship", id=rid, decision="verify").status_code == 200
    # A dispute, then resolution by the verifier.
    assert act(yaw, "dispute", kind="relationship", id=rid, reason="short").status_code == 400
    assert act(yaw, "dispute", kind="relationship", id=rid, reason="She was my guardian, not adoptive").status_code == 200
    assert act(kofi, "verify", kind="relationship", id=rid, decision="verify").status_code == 400
    assert act(kofi, "verify", kind="relationship", id=rid, decision="resolve_rejected", note="Papers show guardianship").status_code == 200
    hist = kofi.get(f"/api/v1/families/verification/relationship/{rid}/").json()
    assert [h["to"] for h in hist["history"]] == ["reported", "evidence_submitted", "verified", "disputed", "rejected"]
    assert len(hist["evidence"]) == 2


@pytest.mark.django_db
def test_verifier_cannot_verify_own_family_link(fam, family_group):
    kofi = client_for(fam["kofi"], family_group)
    rid = kofi.post("/api/v1/families/relationships/", {"from_person_id": str(fam["kofi"].person_id),
                                                         "to_person_id": str(fam["yaw"].person_id),
                                                         "relationship_type": "biological_parent", "source_notes": "Memory"},
                    format="json").json()["id"]
    assert act(kofi, "verify", kind="relationship", id=rid, decision="verify").status_code == 403


@pytest.mark.django_db
def test_correction_supersedes_and_keeps_history(fam, family_group):
    yaw, kofi = client_for(fam["yaw"], family_group), client_for(fam["kofi"], family_group)
    rid = yaw.post("/api/v1/families/relationships/", {"from_person_id": str(fam["ada"].person_id),
                                                        "to_person_id": str(fam["esi"].person_id),
                                                        "relationship_type": "sibling"}, format="json").json()["id"]
    r = act(yaw, "relationship-correct", id=rid, changes={"relationship_type": "half_sibling"}, reason="Different fathers, per Ada")
    assert r.status_code == 200 and r.json()["relationship_type"] == "half_sibling"
    old = FamilyRelationship.objects.get(id=rid)
    assert old.verification_status == "corrected" and str(old.superseded_by_id) == r.json()["id"]
    current = yaw.get("/api/v1/families/relationships/").json()
    assert [x["relationship_type"] for x in current] == ["half_sibling"]
    assert len(yaw.get("/api/v1/families/relationships/?include_history=true").json()) == 2
    # Sensitive corrections need a verifier.
    r2 = act(yaw, "relationship-correct", id=r.json()["id"], changes={"relationship_type": "spouse"}, reason="Actually married, long ago")
    assert r2.status_code == 403
    assert act(kofi, "relationship-correct", id=r.json()["id"], changes={"relationship_type": "spouse"},
               reason="Actually married, long ago").status_code == 200


@pytest.mark.django_db
def test_a_wrong_link_is_removed_by_its_author_or_a_verifier(fam, family_group):
    yaw, ben, kofi = (client_for(fam[n], family_group) for n in ("yaw", "ben", "kofi"))
    link = {"from_person_id": str(fam["ada"].person_id), "to_person_id": str(fam["esi"].person_id), "relationship_type": "sibling"}
    rid = yaw.post("/api/v1/families/relationships/", link, format="json").json()["id"]
    assert act(ben, "relationship-remove", id=rid, reason="Not mine to remove").status_code == 403
    assert act(yaw, "relationship-remove", id=rid, reason="no").status_code == 400
    assert act(yaw, "relationship-remove", id=rid, reason="Wrong person").status_code == 200
    assert yaw.get("/api/v1/families/relationships/").json() == []
    # Once verified, only a verifier removes it.
    rid = yaw.post("/api/v1/families/relationships/", link, format="json").json()["id"]
    assert act(yaw, "evidence-add", kind="relationship", id=rid, source="Their birth certificates").status_code == 200
    assert act(kofi, "verify", kind="relationship", id=rid, decision="verify").status_code == 200
    assert act(yaw, "relationship-remove", id=rid, reason="Wrong person").status_code == 403
    assert act(kofi, "relationship-remove", id=rid, reason="Wrong person").status_code == 200


@pytest.mark.django_db
def test_genealogy_rules_lineage_and_path(fam, family_group):
    ada, ben = client_for(fam["ada"], family_group), client_for(fam["ben"], family_group)
    gm = ancestor(ada, ben, "Grandma Efua", gender="female")["person_id"]
    gp = ancestor(ada, ben, "Grandpa Kojo", gender="male")["person_id"]
    mum = str(fam["ada"].person_id)
    child = str(fam["yaw"].person_id)
    for a, b in ((gm, mum), (gp, mum), (mum, child)):
        assert ada.post("/api/v1/families/relationships/", {"from_person_id": a, "to_person_id": b,
                                                             "relationship_type": "biological_parent"}, format="json").status_code == 201
    # No cycles, no duplicates, parents born first.
    assert ada.post("/api/v1/families/relationships/", {"from_person_id": child, "to_person_id": gm,
                                                         "relationship_type": "biological_parent"}, format="json").status_code == 400
    assert ada.post("/api/v1/families/relationships/", {"from_person_id": mum, "to_person_id": child,
                                                         "relationship_type": "biological_parent"}, format="json").status_code == 400
    up = ada.get(f"/api/v1/families/lineage/{child}/?direction=up").json()["people"]
    assert {(p["name"], p["generation"]) for p in up} == {("Ada", 1), ("Grandma Efua", 2), ("Grandpa Kojo", 2)}
    down = ada.get(f"/api/v1/families/lineage/{gm}/?direction=down").json()["people"]
    assert [p["name"] for p in down] == ["Ada", "Yaw"]
    path = ada.get(f"/api/v1/families/path/?a={gp}&b={child}").json()
    assert path["found"] and [s["to_is"] for s in path["path"]] == ["child", "child"]
    tree = ada.get("/api/v1/families/tree/").json()
    gens = {p["name"]: p["generation"] for p in tree["people"]}
    assert gens["Grandma Efua"] == 1 and gens["Ada"] == 2 and gens["Yaw"] == 3
    assert ada.get("/api/v1/families/members/?generation=3").json()[0]["display_name"] == "Yaw"


# --- life events ----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_life_event_privacy(fam, family_group):
    yaw, ada, kofi = (client_for(fam[n], family_group) for n in ("yaw", "ada", "kofi"))
    me = str(fam["yaw"].person_id)
    assert yaw.post("/api/v1/families/life-events/", {"event_type": "graduation", "title": "Graduated", "person_id": me},
                    format="json").status_code == 201
    yaw.post("/api/v1/families/life-events/", {"event_type": "custom", "custom_label": "Therapy", "title": "Private matter",
                                                "person_id": me, "privacy": "private"}, format="json")
    yaw.post("/api/v1/families/life-events/", {"event_type": "employment", "title": "New job", "person_id": me,
                                                "privacy": "restricted", "people_ids": [str(fam["esi"].person_id)]}, format="json")
    titles = lambda c: {e["title"] for e in c.get("/api/v1/families/timeline/").json()}  # noqa: E731
    assert titles(yaw) == {"Graduated", "Private matter", "New job"}
    assert titles(ada) == {"Graduated"}
    assert titles(kofi) == {"Graduated", "New job"}  # verifiers see restricted, never private
    assert titles(client_for(fam["esi"], family_group)) == {"Graduated", "New job"}


# --- merges ---------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_merge_needs_two_people_and_moves_family_records(fam, family_group):
    ada, ben, yaw = (client_for(fam[n], family_group) for n in ("ada", "ben", "yaw"))
    a = submit(ada, "Kwesi Mensah", date_of_birth="1950-01-01", is_deceased=True)["person_id"]
    b = submit(ada, "Kwesi Mensah", confirm_duplicate=True, place_of_birth="Cape Coast")["person_id"]
    ada.post("/api/v1/families/relationships/", {"from_person_id": b, "to_person_id": str(fam["yaw"].person_id),
                                                 "relationship_type": "biological_parent"}, format="json")
    pa, pb = Person.objects.get(id=a), Person.objects.get(id=b)
    assert act(yaw, "merge-propose", keep=pa.public_id, duplicate=pb.public_id, reason="Same grandfather twice").status_code == 403
    assert act(ada, "merge-propose", keep=pa.public_id, duplicate=pb.public_id, reason="Same grandfather twice").status_code == 200
    mid = str(IdentityMerge.objects.get().id)
    assert act(ada, "merge-decide", id=mid, approve=True).status_code == 403  # proposer can't approve
    assert act(ben, "merge-decide", id=mid, approve=True).status_code == 200
    pb.refresh_from_db()
    pa.refresh_from_db()
    assert pb.is_archived and pb.merged_into_id == pa.id and pa.place_of_birth == "Cape Coast"
    assert FamilyRelationship.objects.filter(from_person=pa, relationship_type="biological_parent").exists()
    # Accounts and outside references block merging away.
    assert act(ada, "merge-propose", keep=pa.public_id, duplicate=fam["yaw"].person.public_id,
               reason="Testing the account block").status_code == 400


@pytest.mark.django_db
def test_merge_blocked_by_other_departments(fam, family_group):
    from apps.departments.education.models import EducationProfile
    from apps.departments.families.services import outside_references

    ada = client_for(fam["ada"], family_group)
    keep = submit(ada, "Abena Owusu")["person_id"]
    dup = submit(ada, "Abena Owusu", confirm_duplicate=True)["person_id"]
    p = Person.objects.get(id=dup)
    assert outside_references(p) == []
    EducationProfile.objects.create(person=p)
    assert outside_references(p)
    r = act(ada, "merge-propose", keep=Person.objects.get(id=keep).public_id, duplicate=p.public_id, reason="Same person recorded twice")
    assert r.status_code == 400 and "Other departments" in r.json()["error"]["message"]


# --- archive and accounts -------------------------------------------------------------------------


@pytest.mark.django_db
def test_archive_restrictions_and_revisions(fam, family_group):
    yaw, esi, ada = (client_for(fam[n], family_group) for n in ("yaw", "esi", "ada"))
    item = act(ada, "item-add", category="photograph", title="Wedding 1972", tags="wedding, Cape Coast",
               people_ids=[str(fam["yaw"].person_id)], date="1972-01-01", date_precision="year",
               physical_location="Album 3, Kumasi", digitisation_status="digitised").json()
    assert item["tags"] == ["cape coast", "wedding"]
    assert any(i["title"] == "Wedding 1972" for i in client_for(fam["kofi"], family_group).get("/api/v1/families/archive/").json())
    # The depicted person asks for restriction; it applies at once.
    assert act(client_for(fam["kofi"], family_group), "item-restrict", id=item["id"], reason="Not about me at all").status_code == 403
    assert act(yaw, "item-restrict", id=item["id"], reason="I'd rather this stays private").status_code == 200
    kofi = client_for(fam["kofi"], family_group)
    assert kofi.get("/api/v1/families/archive/").json() == []
    assert kofi.get(f"/api/v1/families/archive/{item['id']}/").status_code == 403
    # The contributor can't simply lift it; the archive manager decides.
    assert act(ada, "item-edit", id=item["id"], changes={"restricted": False}).status_code == 403
    req = esi.get("/api/v1/families/overview/").json()["restriction_requests"][0]
    assert act(esi, "restriction-decide", id=req["id"], uphold=False, note="Public wedding photo").status_code == 200
    assert kofi.get(f"/api/v1/families/archive/{item['id']}/").status_code == 200
    # Edits keep a revision.
    act(ada, "item-edit", id=item["id"], changes={"title": "Wedding of Kojo and Efua"})
    assert ArchiveItem.objects.get(id=item["id"]).revisions.count() == 1
    assert act(kofi, "item-edit", id=item["id"], changes={"title": "x"}).status_code == 403
    # Restricted collections are for archive managers to set up.
    assert act(yaw, "collection-create", name="Legal papers", restricted=True).status_code == 403
    assert act(esi, "collection-create", name="Legal papers", restricted=True).status_code == 200


@pytest.mark.django_db
def test_conflicting_accounts_are_kept_side_by_side(fam, family_group):
    yaw, ada = client_for(fam["yaw"], family_group), client_for(fam["ada"], family_group)
    gp = ancestor(ada, client_for(fam["ben"], family_group), "Nana Kwabena")["person_id"]
    act(yaw, "account-add", person_id=gp, title="How he came to Accra", text="He walked from Kumasi in 1931.", narrator="Auntie Esi")
    act(ada, "account-add", person_id=gp, title="How he came to Accra", text="He came by lorry in 1933 with his brother.")
    accounts = yaw.get(f"/api/v1/families/accounts/?person={gp}").json()
    assert len(accounts) == 2
    act(ada, "account-note", id=accounts[0]["id"], kind="correction", text="Records show 1933 rather than 1931.")
    accounts = yaw.get(f"/api/v1/families/accounts/?person={gp}").json()
    assert accounts[0]["text"] == "He walked from Kumasi in 1931." and accounts[0]["notes"][0]["kind"] == "correction"


# --- directory, export, import --------------------------------------------------------------------


@pytest.mark.django_db
def test_csv_export_is_permission_aware_and_safe(fam, family_group):
    yaw, ada = client_for(fam["yaw"], family_group), client_for(fam["ada"], family_group)
    act(yaw, "profile-update", occupation="=HYPERLINK(\"http://x\")", privacy={"occupation": "family"})
    submit(yaw, "Pending Person")
    body = ada.get("/api/v1/families/export/members.csv").content.decode()
    assert "'=HYPERLINK" in body and "Pending Person" in body
    kofi_csv = client_for(fam["kofi"], family_group).get("/api/v1/families/export/members.csv").content.decode()
    assert any("Pending Person" in row and ",pending," in row for row in kofi_csv.splitlines())


@pytest.mark.django_db
def test_gedcom_round_trip_with_duplicate_choice(fam, family_group):
    from django.core.files.uploadedfile import SimpleUploadedFile

    ada, yaw = client_for(fam["ada"], family_group), client_for(fam["ada"], family_group)
    ged = (
        "0 HEAD\n1 CHAR UTF-8\n"
        "0 @I1@ INDI\n1 NAME Kojo /Mensah/\n1 SEX M\n1 BIRT\n2 DATE ABT 1920\n2 PLAC Kumasi\n1 DEAT\n2 DATE 1990\n"
        "0 @I2@ INDI\n1 NAME Efua /Mensah/\n1 SEX F\n1 DEAT Y\n"
        "0 @I3@ INDI\n1 NAME Ada /Mensah/\n1 BIRT\n2 DATE 1 JAN 1980\n"
        "0 @F1@ FAM\n1 HUSB @I1@\n1 WIFE @I2@\n1 CHIL @I3@\n0 TRLR\n"
    )
    yaw_c = client_for(fam["yaw"], family_group)
    up = SimpleUploadedFile("family.ged", ged.encode(), content_type="text/plain")
    assert yaw_c.post("/api/v1/families/import/gedcom/", {"file": up}, format="multipart").status_code == 403
    up = SimpleUploadedFile("family.ged", ged.encode(), content_type="text/plain")
    prev = ada.post("/api/v1/families/import/gedcom/", {"file": up}, format="multipart")
    assert prev.status_code == 201, prev.json()
    people = {p["xref"]: p for p in prev.json()["people"]}
    assert people["@I3@"]["candidates"] and people["@I3@"]["candidates"][0]["name"] == "Ada"
    iid = prev.json()["id"]
    assert act(ada, "gedcom-apply", id=iid).status_code == 400  # Ada's match must be chosen
    done = act(ada, "gedcom-apply", id=iid, matches={"@I3@": str(fam["ada"].person_id)})
    assert done.status_code == 200 and done.json()["result"] == {"created": 2, "linked": 1, "relationships": 3}
    assert act(ada, "gedcom-apply", id=iid, matches={"@I3@": "new"}).status_code == 400  # only once
    kojo = Person.objects.get(legal_name="Kojo Mensah")
    assert kojo.is_deceased and kojo.birth_date_precision == "estimated" and kojo.place_of_birth == "Kumasi"
    assert FamilyRelationship.objects.get(from_person=kojo, to_person=fam["ada"].person).verification_status == "reported"
    # An imported death waits for a second person too: Ben, not Ada who imported it, approves.
    from apps.departments.families.models import FamilyLifeEvent, FamilyMembership

    m = FamilyMembership.objects.get(person=kojo)
    assert m.status == "pending" and not FamilyLifeEvent.objects.filter(person=kojo, event_type="death").exists()
    url = f"/api/v1/families/members/{m.id}/status/"
    assert ada.post(url, {"status": "active"}, format="json").status_code == 403
    assert client_for(fam["ben"], family_group).post(url, {"status": "active"}, format="json").json()["status"] == "deceased"
    assert FamilyLifeEvent.objects.get(person=kojo, event_type="death").date_precision == kojo.death_date_precision
    # Export: living people's private birth dates stay out.
    out = yaw_c.get("/api/v1/families/export/gedcom/").content.decode()
    assert "1 NAME Kojo /Mensah/" in out and "ABT 1920" in out
    assert "1 JAN 1980" not in out  # Ada's birth date is private to her
    assert "1 JAN 1980" in ada.get("/api/v1/families/export/gedcom/").content.decode()


@pytest.mark.django_db
def test_household_filter_does_not_reveal_hidden_households(fam, family_group):
    from apps.departments.households.models import Household

    h = Household.objects.create(family_group=family_group, name="Private house", created_by=fam["ada"])
    yaw = client_for(fam["yaw"], family_group)
    assert yaw.get(f"/api/v1/families/members/?household={h.id}").json() == []


@pytest.mark.django_db
def test_approving_a_deceased_ancestor_records_them_as_deceased(fam, family_group):
    yaw, ada = client_for(fam["yaw"], family_group), client_for(fam["ada"], family_group)
    out = submit(yaw, "Nana Kofi Mensah", is_deceased=True)
    assert out["status"] == "pending"
    r = ada.post(f"/api/v1/families/members/{out['membership_id']}/status/", {"status": "active"}, format="json")
    assert r.json()["status"] == "deceased"


@pytest.mark.django_db
def test_people_waiting_show_on_the_tree_marked(fam, family_group):
    yaw, esi = client_for(fam["yaw"], family_group), client_for(fam["esi"], family_group)
    act(yaw, "submit-person", legal_name="New Baby Mensah",
        relationship={"other_person_id": str(fam["esi"].person_id), "relationship_type": "biological_parent", "direction": "other_to_new"})
    prof = esi.get(f"/api/v1/families/people/{fam['esi'].person_id}/").json()
    assert any("New Baby" in r["to_person_name"] for r in prof["relationships"])
    tree = esi.get("/api/v1/families/tree/").json()
    assert {p["name"] for p in tree["people"] if p["unconfirmed"]} == {"New Baby Mensah"}
    assert len(tree["relationships"]) == 1


@pytest.mark.django_db
def test_directory_rows_carry_username_for_pickers(fam, family_group):
    """Pickers fill username fields from the directory, so each row with an
    account names it, and a person without an account has none."""
    no_account = Person.objects.create(legal_name="Abena Mensah", preferred_name="Abena")
    FamilyMembership.objects.create(family_group=family_group, person=no_account, status="active")
    rows = client_for(fam["yaw"], family_group).get("/api/v1/families/members/?with_generation=false").json()
    by_name = {r["display_name"]: r for r in rows}
    assert by_name["Ada"]["username"] == "ada"
    assert by_name["Ada"]["has_account"] is True
    assert by_name["Abena"]["username"] is None
    assert by_name["Abena"]["has_account"] is False


@pytest.mark.django_db
def test_a_manager_adding_someone_as_deceased_waits_for_a_second_person(fam, family_group):
    """Any record of a death needs a second person, adding someone new included."""
    from apps.departments.families.models import FamilyLifeEvent

    ada, ben = client_for(fam["ada"], family_group), client_for(fam["ben"], family_group)
    out = submit(ada, "Nana Ama Mensah", is_deceased=True, date_of_death="1990-05-01")
    assert out["status"] == "pending"
    url = f"/api/v1/families/members/{out['membership_id']}/status/"
    assert ada.post(url, {"status": "active"}, format="json").status_code == 403
    assert not FamilyLifeEvent.objects.filter(person_id=out["person_id"], event_type="death").exists()
    assert ben.post(url, {"status": "active"}, format="json").json()["status"] == "deceased"
    assert FamilyLifeEvent.objects.filter(person_id=out["person_id"], event_type="death").count() == 1
    # The person who added someone as deceased can still withdraw it.
    other = submit(ada, "Nana Yaa Mensah", is_deceased=True)
    r = ada.post(f"/api/v1/families/members/{other['membership_id']}/status/", {"status": "archived", "reason": "Added by mistake"},
                 format="json")
    assert r.json()["status"] == "archived", r.json()


@pytest.mark.django_db
def test_a_person_link_with_the_public_id_opens_the_person(fam, family_group):
    """person/P-... opens the profile, or says not found."""
    ada = client_for(fam["ada"], family_group)
    public = fam["yaw"].person.public_id
    r = ada.get(f"/api/v1/families/people/{public}/")
    assert r.status_code == 200 and r.json()["id"] == str(fam["yaw"].person_id)
    assert ada.get(f"/api/v1/families/people/{public.lower()}/").status_code == 200
    missing = ada.get("/api/v1/families/people/P-000000000000/")
    assert missing.status_code == 403 and missing.json()["error"]["message"] == "Person not found."


@pytest.mark.django_db
def test_gender_is_male_or_female(fam, family_group):
    ada = client_for(fam["ada"], family_group)
    submit(ada, "Kwame Test", gender="Male")
    submit(ada, "Unsaid Test", gender="")
    assert Person.objects.get(legal_name="Kwame Test").gender == "male"
    assert act(ada, "submit-person", legal_name="Typed Test", gender="mle").status_code == 400
    fix = act(ada, "correction-submit", person_id=str(Person.objects.get(legal_name="Unsaid Test").id), field="gender",
              new_value="femal", reason="It was never recorded")
    assert fix.status_code == 400


@pytest.mark.django_db
def test_the_first_person_is_on_the_tree_at_once(fam, family_group):
    ada = client_for(fam["ada"], family_group)
    new = submit(ada, "Someone New")
    people = ada.get("/api/v1/families/tree/").json()["people"]
    assert "Someone New" in [p["name"] for p in people], new


@pytest.mark.django_db
def test_a_relationship_entered_backwards_can_be_swapped(fam, family_group):
    """PH-013: a parent recorded as their own child's child. Swapping isn't refused because of the record it replaces."""
    yaw = client_for(fam["yaw"], family_group)
    me = str(fam["yaw"].person_id)
    out = act(yaw, "submit-person", legal_name="Adwoa Mensah",
              relationship={"other_person_id": me, "relationship_type": "biological_parent", "direction": "other_to_new"}).json()
    parent = str(Person.objects.get(legal_name="Adwoa Mensah").id)
    assert out["membership_id"]
    old = FamilyRelationship.objects.get(from_person_id=me, to_person_id=parent)
    r = act(yaw, "relationship-correct", id=str(old.id), changes={"from_person_id": parent, "to_person_id": me},
            reason="Entered the wrong way round")
    assert r.status_code == 200, r.json()
    old.refresh_from_db()
    assert old.verification_status == "corrected"
    new = old.superseded_by
    assert (str(new.from_person_id), str(new.to_person_id)) == (parent, me)
    # The check still stands for everything else: the child can't now be made the parent as well.
    back = yaw.post("/api/v1/families/relationships/", {"from_person_id": me, "to_person_id": parent,
                                                         "relationship_type": "biological_parent"}, format="json")
    assert back.status_code == 400
