"""D03 Stage 2: ownership-based access, sharing, representation, interactions,
reminders, trusted responsibilities, sensitive records, handover and maps."""

import datetime

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.platform.authz.models import DelegatedAuthority, DelegatedAuthorityScope, Permission, Role, RoleAssignment
from apps.departments.families.models import FamilyMembership
from apps.platform.identity.models import Person, UserAccount
from apps.departments.social.models import RelationshipReminder, SocialRelationship, TrustedResponsibility

PW = "CorrectHorseBattery1!"
ALL = ["d03.family.manage", "d03.responsibilities.authorise", "d03.handover.release", "d02.members.manage"]


@pytest.fixture
def fam(db, family_group):
    """ada (owner of things), kofi (member), esi (relationship manager), ben
    (authoriser and handover releaser), boss (holds every permission)."""
    perms = {c: Permission.objects.get_or_create(code=c, defaults={"name": c, "department": "D03"})[0] for c in ALL}
    out = {}
    for name, codes in (("ada", []), ("kofi", []), ("esi", ["d03.family.manage"]),
                        ("ben", ["d03.responsibilities.authorise", "d03.handover.release"]), ("boss", ALL)):
        p = Person.objects.create(legal_name=f"{name.title()} Owusu", preferred_name=name.title(), date_of_birth=datetime.date(1980, 1, 1))
        acc = UserAccount.objects.create_user(username=name, password=PW, person=p)
        FamilyMembership.objects.create(family_group=family_group, person=p, status="active")
        if codes:
            role = Role.objects.create(family_group=family_group, code=f"r-{name}", name=name, department="D03")
            role.permissions.add(*[perms[c] for c in codes])
            RoleAssignment.objects.create(account=acc, family_group=family_group, role=role)
        out[name] = acc
    return out


def cl(account, fg):
    c = APIClient()
    c.force_authenticate(account)
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(fg.id)
    return c


def act(c, action, **data):
    return c.post(f"/api/v1/social/actions/{action}/", data, format="json")


def new(c, **data):
    r = c.post("/api/v1/social/relationships/", {"relationship_category": "friend", **data}, format="json")
    assert r.status_code == 201, r.json()
    return r.json()


def ids(c, path="/api/v1/social/relationships/"):
    return {r["id"] for r in c.get(path).json()}


@pytest.mark.django_db
def test_personal_records_private_even_from_administrators(fam, family_group):
    ada, kofi, boss = (cl(fam[n], family_group) for n in ("ada", "kofi", "boss"))
    rel = new(ada, counterpart_name="Yaw Boateng", private_notes="Owes me a favour")
    assert rel["id"] in ids(ada)
    assert rel["id"] not in ids(kofi) and rel["id"] not in ids(boss)
    assert boss.get(f"/api/v1/social/relationships/{rel['id']}/").status_code == 403
    # Only the owner records their own personal relationships.
    assert ada.get(f"/api/v1/social/relationships/{rel['id']}/").json()["private_notes"] == "Owes me a favour"


@pytest.mark.django_db
def test_sharing_one_record_and_not_its_notes(fam, family_group):
    ada, kofi = cl(fam["ada"], family_group), cl(fam["kofi"], family_group)
    rel = new(ada, counterpart_name="Yaw Boateng", private_notes="secret")
    other = new(ada, counterpart_name="Someone Else")
    ada.post(f"/api/v1/social/relationships/{rel['id']}/interactions/", {"summary": "Lunch", "private_note": "He looked unwell"}, format="json")
    assert act(kofi, "share", id=rel["id"], username="ada").status_code == 403
    assert act(ada, "share", id=rel["id"], username="kofi").status_code == 200
    seen = kofi.get(f"/api/v1/social/relationships/{rel['id']}/").json()
    assert "private_notes" not in seen and seen["interactions"] == []
    assert other["id"] not in ids(kofi)  # sharing one never exposes the rest
    act(ada, "share", id=rel["id"], username="kofi", include_interactions=True)
    seen = kofi.get(f"/api/v1/social/relationships/{rel['id']}/").json()
    assert seen["interactions"][0]["summary"] == "Lunch" and seen["interactions"][0]["private_note"] is None
    share_id = ada.get(f"/api/v1/social/relationships/{rel['id']}/").json()["shares"][0]["id"]
    act(ada, "unshare", id=rel["id"], share_id=share_id)
    assert rel["id"] not in ids(kofi)
    # Only the owner can edit; a sharee can't.
    assert act(kofi, "update", id=rel["id"], changes={"description": "x"}).status_code == 403


@pytest.mark.django_db
def test_duplicates_need_confirming_but_distinct_roles_are_allowed(fam, family_group):
    ada = cl(fam["ada"], family_group)
    new(ada, counterpart_name="Yaw Boateng")
    dup = ada.post("/api/v1/social/relationships/", {"counterpart_name": "yaw  boateng", "relationship_category": "friend"}, format="json")
    assert dup.status_code == 400 and dup.json()["error"]["code"] == "possible_duplicate"
    new(ada, counterpart_name="Yaw Boateng", relationship_category="business_associate")
    keep = new(ada, counterpart_name="Yaw Boateng", relationship_category="friend", confirm_duplicate=True)
    others = [r for r in ada.get("/api/v1/social/relationships/?category=friend").json() if r["id"] != keep["id"]]
    assert act(ada, "merge", keep=keep["id"], duplicate=others[0]["id"], reason="Same friend twice").status_code == 200
    assert len(ada.get("/api/v1/social/relationships/?category=friend").json()) == 1


@pytest.mark.django_db
def test_family_relationships_follow_family_permissions(fam, family_group):
    ada, esi, kofi = (cl(fam[n], family_group) for n in ("ada", "esi", "kofi"))
    r = ada.post("/api/v1/social/relationships/", {"scope": "family", "counterpart_name": "The Mensahs", "relationship_category": "connected_family",
                                                    "counterpart_kind": "family"}, format="json")
    assert r.status_code == 403
    fr = new(esi, scope="family", counterpart_name="The Mensahs", relationship_category="connected_family", counterpart_kind="family")
    hidden = new(esi, scope="institutional", counterpart_name="Ridge Church", relationship_category="institution", counterpart_kind="institution",
                 institution_type="religious", visibility="managers", associated_people_ids=[str(fam["kofi"].person_id)])
    assert fr["id"] in ids(ada) and hidden["id"] not in ids(ada)
    assert hidden["id"] in ids(kofi)  # involved people see it
    assert act(ada, "update", id=fr["id"], changes={"description": "x"}).status_code == 403
    # Representatives of an institution are kept as history, not overwritten.
    act(esi, "representative", id=hidden["id"], name="Rev. Asare", role="Minister", starts_on="2020-01-01")
    first = esi.get(f"/api/v1/social/relationships/{hidden['id']}/").json()["representatives"][0]["id"]
    act(esi, "representative", id=hidden["id"], name="Rev. Owusu", role="Minister", starts_on="2025-01-01", replaces_id=first)
    reps = esi.get(f"/api/v1/social/relationships/{hidden['id']}/").json()["representatives"]
    assert [(x["name"], x["ends_on"]) for x in reps] == [("Rev. Owusu", None), ("Rev. Asare", "2025-01-01")]


@pytest.mark.django_db
def test_business_relationships_follow_the_business(fam, family_group):
    from apps.departments.businesses.models import Business, BusinessMember

    b = Business.objects.create(family_group=family_group, name="Owusu Farms", review_status="approved", proposed_by=fam["kofi"])
    BusinessMember.objects.create(business=b, account=fam["kofi"], role="owner")
    kofi, ada, boss = (cl(fam[n], family_group) for n in ("kofi", "ada", "boss"))
    assert ada.post("/api/v1/social/relationships/", {"scope": "business", "business_id": str(b.id), "counterpart_name": "AgroSupply",
                                                       "relationship_category": "supplier"}, format="json").status_code == 403
    sup = new(kofi, scope="business", business_id=str(b.id), counterpart_name="AgroSupply", relationship_category="supplier",
              counterpart_kind="organisation")
    assert sup["id"] in ids(kofi)
    assert sup["id"] not in ids(ada) and sup["id"] not in ids(boss)


@pytest.mark.django_db
def test_representative_manages_within_scope_and_is_attributed(fam, family_group):
    child = Person.objects.create(legal_name="Kojo Owusu", date_of_birth=datetime.date(2015, 5, 5))
    FamilyMembership.objects.create(family_group=family_group, person=child, status="active")
    d = DelegatedAuthority.objects.create(family_group=family_group, represented=child, representative=fam["ada"].person,
                                          basis="parental_authority", status="approved", granted_by=fam["ada"])
    DelegatedAuthorityScope.objects.create(delegation=d, department="D03", resource_type="relationship", permitted_actions=["manage", "view"])
    ada, kofi = cl(fam["ada"], family_group), cl(fam["kofi"], family_group)
    assert kofi.post("/api/v1/social/relationships/", {"counterpart_name": "School friend", "relationship_category": "friend",
                                                        "on_behalf_of": str(child.id)}, format="json").status_code == 403
    rel = new(ada, counterpart_name="School friend", on_behalf_of=str(child.id), private_notes="ignored")
    detail = ada.get(f"/api/v1/social/relationships/{rel['id']}/").json()
    assert detail["owner"] == "Kojo Owusu" and detail["representing"] and "private_notes" not in detail
    assert detail["history"][0]["on_behalf_of"] == "Kojo Owusu" and detail["history"][0]["by"] == "ada"
    assert SocialRelationship.objects.get(id=rel["id"]).private_notes == ""
    # Representation doesn't include sharing or handover.
    assert act(ada, "share", id=rel["id"], username="kofi").status_code == 403
    d.status = "revoked"
    d.save()
    assert rel["id"] not in ids(ada)


@pytest.mark.django_db
def test_interactions_history_and_follow_up_task(fam, family_group):
    ada = cl(fam["ada"], family_group)
    rel = new(ada, counterpart_name="Mr Asante", relationship_category="adviser")
    r = ada.post(f"/api/v1/social/relationships/{rel['id']}/interactions/", {
        "kind": "consultation", "title": "Pension advice", "summary": "Discussed options", "follow_up": "Send payslips",
        "create_task": True, "occurred_on": "2026-11-01"}, format="json")
    assert r.status_code == 201 and r.json()["follow_up_task_id"]
    from apps.departments.tasks.models import Task

    assert Task.objects.get(id=r.json()["follow_up_task_id"]).assignee == fam["ada"]
    act(ada, "interaction-correct", id=r.json()["id"], changes={"summary": "Discussed two options"})
    i = ada.get(f"/api/v1/social/relationships/{rel['id']}/").json()["interactions"][0]
    assert i["summary"] == "Discussed two options" and i["corrected"]
    act(ada, "update", id=rel["id"], changes={"status": "former"})
    act(ada, "update", id=rel["id"], changes={"status": "active"})
    hist = ada.get(f"/api/v1/social/relationships/{rel['id']}/").json()["history"]
    assert hist[-1]["changes"].get("re_established") and len(ada.get("/api/v1/social/timeline/").json()) == 1


@pytest.mark.django_db
def test_reminders_repeat_and_notify_without_details(fam, family_group):
    from apps.departments.social.services import social_daily

    ada = cl(fam["ada"], family_group)
    rel = new(ada, counterpart_name="Auntie Efua")
    r = act(ada, "reminder", id=rel["id"], title="Call Auntie Efua", due_on=str(timezone.localdate()), repeat="monthly", kind="call").json()
    assert act(ada, "reminder", id=rel["id"], title="x", due_on="2026-01-01", assigned_to="kofi").status_code == 400  # can't see it
    social_daily()
    note = fam["ada"].notifications.get(title="A relationship reminder is due")
    assert note.locked_preview == "Reminder"
    act(ada, "reminder-done", id=r["id"])
    nxt = RelationshipReminder.objects.filter(completed_at__isnull=True).get()
    assert nxt.due_on > timezone.localdate()


@pytest.mark.django_db
def test_trusted_responsibility_lifecycle(fam, family_group):
    from apps.departments.social.services import social_daily

    ada, kofi, ben = (cl(fam[n], family_group) for n in ("ada", "kofi", "ben"))
    r = act(ada, "responsibility", category="key_custody", scope="Hold the spare keys for the East Legon house",
            responsible_username="kofi", related_type="property", related_label="East Legon house",
            expires_on=str(timezone.localdate() + datetime.timedelta(days=10)), may_delegate=True).json()
    assert r["status"] == "proposed" and r["not_legal_authority"]
    assert act(kofi, "responsibility-authorise", id=r["id"]).status_code == 403
    assert act(ben, "responsibility-authorise", id=r["id"]).json()["status"] == "authorised"
    assert act(kofi, "responsibility-accept", id=r["id"]).json()["status"] == "active"
    assert act(kofi, "responsibility-incident", id=r["id"], description="Lost one key at the market").status_code == 200
    assert act(kofi, "responsibility-delegate", id=r["id"], responsible_username="esi", scope="Hold one key while I travel").status_code == 200
    social_daily()
    assert fam["kofi"].notifications.filter(title="A responsibility expires soon").exists()
    assert act(ben, "responsibility-renew", id=r["id"], expires_on=str(timezone.localdate() + datetime.timedelta(days=60))).status_code == 200
    assert act(ben, "responsibility-revoke", id=r["id"]).status_code == 400  # reason needed
    assert act(ben, "responsibility-revoke", id=r["id"], note="Moved abroad").json()["status"] == "revoked"
    # Expiry.
    r2 = act(ada, "responsibility", category="document_custody", scope="Keep the original land title safe", responsible_username="kofi",
             expires_on=str(timezone.localdate())).json()
    act(ben, "responsibility-authorise", id=r2["id"])
    act(kofi, "responsibility-accept", id=r2["id"])
    social_daily(timezone.localdate() + datetime.timedelta(days=1))
    assert TrustedResponsibility.objects.get(id=r2["id"]).status == "expired"
    # Others in the family don't see responsibilities they're not part of.
    assert cl(fam["esi"], family_group).get("/api/v1/social/responsibilities/").json()[0]["reference"].startswith("TR-")
    assert all(x["id"] not in (r["id"], r2["id"]) for x in cl(fam["esi"], family_group).get("/api/v1/social/responsibilities/").json())


@pytest.mark.django_db
def test_personal_responsibility_is_authorised_by_its_owner(fam, family_group):
    ada, kofi = cl(fam["ada"], family_group), cl(fam["kofi"], family_group)
    r = act(ada, "responsibility", category="emergency_contact", scope="Be my emergency contact while I travel", responsible_username="kofi",
            personal=True).json()
    assert act(ada, "responsibility-authorise", id=r["id"]).json()["status"] == "authorised"
    assert act(kofi, "responsibility-decline", id=r["id"], note="Not this month").json()["status"] == "declined"


@pytest.mark.django_db
def test_sensitive_records_need_explicit_access(fam, family_group):
    from apps.platform.authz.record_visibility import can_view_record

    ada, kofi, boss = (cl(fam[n], family_group) for n in ("ada", "kofi", "boss"))
    assert act(ada, "sensitive", subject="Dispute with contractor", category="business_dispute", description="He took the deposit and left",
               purpose="Record for any later claim").status_code == 400  # classification required
    rid = act(ada, "sensitive", subject="Dispute with contractor", category="business_dispute", classification="firsthand",
              description="He took the deposit and left", purpose="Record for any later claim").json()["id"]
    assert boss.get(f"/api/v1/social/sensitive/{rid}/").status_code == 403
    assert boss.get("/api/v1/social/sensitive/").json() == []
    assert not can_view_record(account=fam["boss"], family_group=family_group, object_type="SensitiveRecord", object_id=rid)
    act(ada, "sensitive-move", id=rid, step="submit")
    act(ada, "sensitive-grant", id=rid, username="kofi", can_review=True)
    assert kofi.get(f"/api/v1/social/sensitive/{rid}/").status_code == 200
    assert kofi.get(f"/api/v1/social/sensitive/{rid}/export/").status_code == 403
    act(kofi, "sensitive-move", id=rid, step="start_review")
    assert act(ada, "sensitive-move", id=rid, step="confirm", note="I saw it").status_code == 403  # not the author
    assert act(kofi, "sensitive-move", id=rid, step="confirm", note="Receipts match").status_code == 200
    detail = ada.get(f"/api/v1/social/sensitive/{rid}/").json()
    assert detail["status"] == "confirmed" and {x["by"] for x in detail["access_log"]} == {"ada", "kofi"}
    access_id = detail["access"][0]["id"]
    act(ada, "sensitive-revoke", id=rid, access_id=access_id)
    assert kofi.get(f"/api/v1/social/sensitive/{rid}/").status_code == 403


@pytest.mark.django_db
def test_handover_releases_only_designated_parts(fam, family_group):
    ada, kofi, ben, esi = (cl(fam[n], family_group) for n in ("ada", "kofi", "ben", "esi"))
    rel = new(ada, counterpart_name="Lawyer Mensah", relationship_category="adviser", private_notes="Charges too much",
              location="Accra")
    ada.post(f"/api/v1/social/relationships/{rel['id']}/interactions/", {"summary": "Will drafted", "private_note": "Nervous"}, format="json")
    new(ada, counterpart_name="Old flame")
    assert act(ada, "handover", id=rel["id"], recipient="kofi", parts=["basic", "interactions"], condition="death",
               instructions="Ask him for the will").status_code == 200
    dash = ada.get("/api/v1/social/handover/").json()
    assert len(dash["designated"]) == 1 and [u["name"] for u in dash["undesignated"]] == ["Old flame"]
    hid = dash["designated"][0]["id"]
    # Releasers see that it exists, not what's in it.
    pending = ben.get("/api/v1/social/handover/").json()["awaiting_release"]
    assert pending[0]["recipient"] == "kofi" and "with" not in pending[0]
    assert act(kofi, "handover-release", id=hid, evidence="Death certificate seen").status_code == 403
    assert act(ben, "handover-release", id=hid, evidence="Death certificate seen").status_code == 400  # death not recorded
    p = fam["ada"].person
    p.is_deceased = True
    p.save()
    assert act(ben, "handover-release", id=hid, evidence="Death certificate seen at the funeral").status_code == 200
    got = kofi.get("/api/v1/social/handover/").json()["received"][0]["released"]
    assert got["basic"]["name"] == "Lawyer Mensah" and got["interactions"][0]["summary"] == "Will drafted"
    assert "private_notes" not in got and "instructions" not in got and "Nervous" not in str(got)
    assert esi.get("/api/v1/social/handover/").json()["received"] == []
    # The rest of the network stays private to the recipient.
    assert rel["id"] not in ids(kofi)


@pytest.mark.django_db
def test_maps_never_reveal_private_connections(fam, family_group):
    ada, kofi, esi = (cl(fam[n], family_group) for n in ("ada", "kofi", "esi"))
    secret = new(ada, counterpart_name="Mr X", counterpart_person_id=str(fam["esi"].person_id))
    new(kofi, counterpart_name="Esi", counterpart_person_id=str(fam["esi"].person_id))
    m = kofi.get("/api/v1/social/map/?kind=all").json()
    assert all(link["id"] != secret["id"] for link in m["links"]) and m["mutual"] == []
    path = kofi.get(f"/api/v1/social/map/?a=p:{fam['kofi'].person_id}&b=p:{fam['ada'].person_id}").json()["path"]
    assert path is None
    act(ada, "share", id=secret["id"], username="kofi")
    m = kofi.get("/api/v1/social/map/?kind=all").json()
    assert m["mutual"][0]["node"] == "Esi"
    path = kofi.get(f"/api/v1/social/map/?a=p:{fam['kofi'].person_id}&b=p:{fam['ada'].person_id}").json()["path"]
    assert [s["to"] for s in path] == ["Esi", "Ada"]


@pytest.mark.django_db
def test_export_is_safe_and_import_checks_duplicates(fam, family_group):
    ada, kofi = cl(fam["ada"], family_group), cl(fam["kofi"], family_group)
    new(ada, counterpart_name="=cmd|' /C calc'!A0")
    body = ada.get("/api/v1/social/export/").content.decode()
    assert "'=cmd" in body
    assert "cmd" not in kofi.get("/api/v1/social/export/").content.decode()
    csv_text = "name,category,start_date\nAma Pokua,friend,2001-02-03\nBad Row,,\n=cmd|' /C calc'!A0,friend,\nDate Wrong,friend,03/02/2001\n"
    prev = act(ada, "import", csv=csv_text).json()
    assert prev["ok"] == ["Ama Pokua"] and len(prev["errors"]) == 2 and len(prev["duplicates"]) == 1 and prev["created"] == 0
    assert act(ada, "import", csv=csv_text, apply=True).json()["created"] == 1
    assert any(r["counterpart_name"] == "Ama Pokua" for r in ada.get("/api/v1/social/relationships/").json())


@pytest.mark.django_db
def test_a_proposer_never_authorises_their_own_family_responsibility(fam, family_group):
    """Someone with the authorise power can't approve a family responsibility they proposed."""
    ben, boss = cl(fam["ben"], family_group), cl(fam["boss"], family_group)
    r = act(ben, "responsibility", category="document_custody", scope="Keep the family deeds", responsible_username="kofi").json()
    assert act(ben, "responsibility-authorise", id=r["id"]).status_code == 403
    assert TrustedResponsibility.objects.get(id=r["id"]).status != "authorised"
    assert act(boss, "responsibility-authorise", id=r["id"]).json()["status"] == "authorised"
