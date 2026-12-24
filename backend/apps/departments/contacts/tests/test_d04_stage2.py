"""D04 Stage 2: ownership and field-level access, verification history,
sharing, collections, search that can't leak, identities, import/export."""

import datetime

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.platform.authz.models import Permission, Role, RoleAssignment
from apps.departments.contacts.models import ContactChannel, ContactRecord
from apps.departments.families.models import FamilyMembership
from apps.platform.identity.models import Person, UserAccount

PW = "CorrectHorseBattery1!"


@pytest.fixture
def fam(db, family_group):
    """ada (member), kofi (member), esi (contact manager + reviewer), ben (sees sensitive)."""
    perms = {c: Permission.objects.get_or_create(code=c, defaults={"name": c, "department": "D04"})[0]
             for c in ("d04.contacts.manage", "d04.contacts.view_sensitive", "d04.identities.review")}
    out = {}
    for name, codes in (("ada", []), ("kofi", []), ("esi", ["d04.contacts.manage", "d04.identities.review"]),
                        ("ben", ["d04.contacts.view_sensitive"])):
        p = Person.objects.create(legal_name=f"{name.title()} Asare", preferred_name=name.title(), date_of_birth=datetime.date(1985, 1, 1))
        acc = UserAccount.objects.create_user(username=name, password=PW, person=p)
        FamilyMembership.objects.create(family_group=family_group, person=p, status="active")
        if codes:
            role = Role.objects.create(family_group=family_group, code=f"r-{name}", name=name, department="D04")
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
    return c.post(f"/api/v1/contacts/actions/{action}/", data, format="json")


def new(c, **data):
    r = c.post("/api/v1/contacts/", data, format="json")
    assert r.status_code == 201, r.json()
    return r.json()


def names(c, q=""):
    return {r["display_name"] for r in c.get(f"/api/v1/contacts/{q}").json()}


@pytest.mark.django_db
def test_family_contacts_basic_for_all_sensitive_by_permission(fam, family_group):
    ada, esi, ben = (cl(fam[n], family_group) for n in ("ada", "esi", "ben"))
    assert ada.post("/api/v1/contacts/", {"ownership_type": "family", "display_name": "Dr Owusu"}, format="json").status_code == 403
    doc = new(esi, ownership_type="family", display_name="Dr Owusu", categories=["medical"], shared_notes="Family GP", private_notes="Owed GHS 200",
              channels=[{"channel_type": "landline", "value": "+233 30 222 1111"}, {"channel_type": "personal_mobile", "value": "+233 24 555 0000"}],
              addresses=[{"category": "office", "line1": "Ring Road", "city": "Accra"}, {"category": "residential", "line1": "12 Palm St", "city": "Tema"}])
    seen = ada.get(f"/api/v1/contacts/{doc['id']}/").json()
    assert [c["value"] for c in seen["channels"]] == ["+233 30 222 1111"]
    assert [a["city"] for a in seen["addresses"]] == ["Accra"] and seen["hidden_sensitive"]
    assert "private_notes" not in seen and seen["shared_notes"] == "Family GP"
    full = ben.get(f"/api/v1/contacts/{doc['id']}/").json()
    assert len(full["channels"]) == 2 and len(full["addresses"]) == 2 and full["private_notes"] == "Owed GHS 200"
    # Search can't be used to find hidden details.
    assert names(ada, "?q=555 0000") == set() and names(ada, "?q=Tema") == set()
    assert names(ben, "?q=555 0000") == {"Dr Owusu"}
    # Families configure what counts as sensitive.
    assert act(ada, "classification", channels=[], addresses=[]).status_code == 403
    act(esi, "classification", channels=["landline"], addresses=[])
    act(esi, "channel", id=doc["id"], channel_type="landline", value="+233 30 999 8888")
    assert all(c["value"] != "+233 30 999 8888" for c in ada.get(f"/api/v1/contacts/{doc['id']}/").json()["channels"])


@pytest.mark.django_db
def test_personal_contacts_private_and_shared_by_section(fam, family_group):
    ada, kofi, esi = (cl(fam[n], family_group) for n in ("ada", "kofi", "esi"))
    c = new(ada, display_name="Lawyer Mensah", private_notes="Slow", channels=[{"channel_type": "work_email", "value": "m@example.com"}],
            addresses=[{"category": "residential", "line1": "4 Lake Rd", "city": "Accra"}])
    assert "Lawyer Mensah" not in names(kofi) and "Lawyer Mensah" not in names(esi)
    assert esi.get(f"/api/v1/contacts/{c['id']}/").status_code == 403
    act(ada, "share", id=c["id"], username="kofi", sections=["channels"])
    seen = kofi.get(f"/api/v1/contacts/{c['id']}/").json()
    assert seen["channels"][0]["value"] == "m@example.com" and seen["addresses"] == [] and "private_notes" not in seen
    assert act(kofi, "channel", id=c["id"], channel_type="mobile", value="+233 20 000 1111").status_code == 403
    share_id = ada.get(f"/api/v1/contacts/{c['id']}/").json()["shares"][0]["id"]
    act(ada, "unshare", id=c["id"], share_id=share_id)
    assert "Lawyer Mensah" not in names(kofi)


@pytest.mark.django_db
def test_duplicate_warnings_only_from_what_you_can_see(fam, family_group):
    ada, kofi = cl(fam["ada"], family_group), cl(fam["kofi"], family_group)
    new(ada, display_name="Plumber Kojo", channels=[{"channel_type": "mobile", "value": "024 111 2222"}])
    # Kofi's identical contact isn't flagged against Ada's private one.
    assert kofi.post("/api/v1/contacts/", {"display_name": "Plumber Kojo"}, format="json").status_code == 201
    dup = ada.post("/api/v1/contacts/", {"display_name": "Kojo the plumber", "channels": [{"channel_type": "mobile", "value": "+233 24 111 2222"}]},
                   format="json")
    assert dup.status_code == 400 and dup.json()["error"]["code"] == "possible_duplicate" and "Plumber Kojo" in dup.json()["error"]["message"]


@pytest.mark.django_db
def test_suggested_details_wait_for_verification_and_history_is_kept(fam, family_group):
    ada, esi = cl(fam["ada"], family_group), cl(fam["esi"], family_group)
    law = new(esi, ownership_type="family", display_name="Family Lawyer", channels=[{"channel_type": "landline", "value": "+233 30 111 1111"}])
    old_id = law["channels"][0]["id"]
    r = act(ada, "channel", id=law["id"], channel_type="landline", value="+233 30 777 7777", replaces_id=old_id, source="His new card",
            reason="Office moved")
    assert r.status_code == 200
    assert [c["value"] for c in ada.get(f"/api/v1/contacts/{law['id']}/").json()["channels"]] == ["+233 30 111 1111", "+233 30 777 7777"]
    assert ContactChannel.objects.get(value="+233 30 777 7777").status == "proposed"
    assert fam["esi"].notifications.filter(title="A contact detail was suggested").exists()
    prop = esi.get("/api/v1/contacts/overview/").json()["maintenance"]["proposals"][0]
    assert act(esi, "channel-decide", channel_id=prop["channel_id"], decision="accept").status_code == 200
    assert act(esi, "channel-decide", channel_id=prop["channel_id"], decision="verify").status_code == 200
    detail = esi.get(f"/api/v1/contacts/{law['id']}/").json()
    current = [c for c in detail["channels"] if c["status"] == "current"]
    assert [c["value"] for c in current] == ["+233 30 777 7777"] and current[0]["verification_status"] == "verified"
    assert any(c["status"] == "outdated" and c["value"] == "+233 30 111 1111" for c in detail["channels"])
    assert [h["action"] for h in detail["history"]][:3] == ["created", "channel_proposed", "channel_accept"]
    # Ordinary members don't see the outdated number.
    assert [c["value"] for c in ada.get(f"/api/v1/contacts/{law['id']}/").json()["channels"]] == ["+233 30 777 7777"]


@pytest.mark.django_db
def test_collections_point_at_contacts_and_respect_access(fam, family_group):
    ada, kofi, esi = (cl(fam[n], family_group) for n in ("ada", "kofi", "esi"))
    doc = new(esi, ownership_type="family", display_name="Dr Owusu")
    mine = new(ada, display_name="My dentist")
    assert act(ada, "collection", name="Doctors", family=True).status_code == 403
    cid = act(esi, "collection", name="Doctors", family=True).json()["id"]
    act(esi, "collection-add", collection_id=cid, id=doc["id"])
    assert act(ada, "collection-add", collection_id=cid, id=mine["id"]).status_code == 403
    pid = act(ada, "collection", name="My health").json()["id"]
    act(ada, "collection-add", collection_id=pid, id=mine["id"])
    act(ada, "collection-add", collection_id=pid, id=doc["id"])
    kofi_cols = {c["name"]: c for c in kofi.get("/api/v1/contacts/overview/").json()["collections"]}
    assert "My health" not in kofi_cols and [x["name"] for x in kofi_cols["Doctors"]["contacts"]] == ["Dr Owusu"]
    assert names(ada, f"?collection={pid}") == {"My dentist", "Dr Owusu"}
    assert names(kofi, f"?collection={pid}") == set()


@pytest.mark.django_db
def test_identity_reuse_review_merge_and_undo(fam, family_group):
    esi, ada = cl(fam["esi"], family_group), cl(fam["ada"], family_group)
    a = new(esi, ownership_type="family", display_name="Ghana Water Co", identity_type="business",
            channels=[{"channel_type": "landline", "value": "+233 30 300 3000"}])
    b = new(esi, ownership_type="institutional", display_name="GWCL", identity_type="business", confirm_duplicate=True,
            channels=[{"channel_type": "landline", "value": "030 300 3000"}])
    assert ada.get("/api/v1/contacts/identities/review/").status_code == 403
    cands = esi.get("/api/v1/contacts/identities/review/").json()["candidates"]
    assert cands and cands[0]["why"] == "shared phone or email"
    m = act(esi, "identity-merge", keep=a["identity_id"], duplicate=b["identity_id"], reason="Same utility company")
    assert m.status_code == 200
    assert ContactRecord.objects.get(id=b["id"]).identity_id == ContactRecord.objects.get(id=a["id"]).identity_id
    assert act(esi, "identity-unmerge", id=m.json()["id"], reason="Different branch actually").status_code == 200
    assert str(ContactRecord.objects.get(id=b["id"]).identity_id) == b["identity_id"]
    # Linking to a family member reuses their identity.
    c1 = new(ada, display_name="", linked_person_id=str(fam["kofi"].person_id))
    c2 = new(esi, ownership_type="family", display_name="", linked_person_id=str(fam["kofi"].person_id))
    assert c1["identity_id"] == c2["identity_id"] and c1["display_name"] == "Kofi"


@pytest.mark.django_db
def test_emergency_directory_and_welfare_emergency_contact(fam, family_group):
    esi, ada = cl(fam["esi"], family_group), cl(fam["ada"], family_group)
    pol = new(esi, ownership_type="family", display_name="Police (local)", channels=[{"channel_type": "landline", "value": "191 191"}])
    hosp = new(esi, ownership_type="family", display_name="Ridge Hospital", channels=[{"channel_type": "landline", "value": "+233 30 222 8000"}])
    act(esi, "emergency", id=hosp["id"], kind="hospital", priority=2)
    act(esi, "emergency", id=pol["id"], kind="police", priority=1)
    em = ada.get("/api/v1/contacts/overview/").json()["emergency"]
    assert [e["display_name"] for e in em] == ["Police (local)", "Ridge Hospital"]
    sis = new(ada, display_name="My sister Akos", channels=[{"channel_type": "mobile", "value": "+233 24 999 0000"}])
    assert act(ada, "make-emergency-contact", id=sis["id"], purpose="primary", relationship="Sister").status_code == 200
    from apps.departments.welfare.models import EmergencyContact

    ec = EmergencyContact.objects.get(person=fam["ada"].person)
    assert ec.phone == "+233 24 999 0000" and not ec.may_make_decisions and not ec.may_receive_information


@pytest.mark.django_db
def test_import_preview_apply_rollback_and_exports(fam, family_group):
    ada, kofi = cl(fam["ada"], family_group), cl(fam["kofi"], family_group)
    new(ada, display_name="Existing Friend", channels=[{"channel_type": "mobile", "value": "+233 24 123 4567"}])
    vcf = ("BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Abena Pokua\r\nORG:Pokua Ltd\r\nTEL;TYPE=CELL:+233 20 765 4321\r\n"
           "EMAIL:abena@example.com\r\nADR;TYPE=HOME:;;7 Oak Lane;Kumasi;Ashanti;;Ghana\r\nEND:VCARD\r\n"
           "BEGIN:VCARD\r\nFN:Same Number\r\nTEL:0241234567\r\nEND:VCARD\r\n"
           "BEGIN:VCARD\r\nFN:Bad Email\r\nEMAIL:not-an-email\r\nEND:VCARD\r\n")
    prev = ada.post("/api/v1/contacts/import/", {"text": vcf, "file_name": "phone.vcf"}, format="json").json()
    rows = {r["name"]: r for r in prev["rows"]}
    assert prev["format"] == "vcf" and rows["Same Number"]["duplicates"] == ["Existing Friend"] and rows["Bad Email"]["problems"]
    applied = act(ada, "import-apply", id=prev["id"], skip=[1]).json()
    assert applied["created"] == 1
    abena = next(r for r in ada.get("/api/v1/contacts/?q=Abena").json())
    assert abena["addresses"][0]["is_sensitive"] and abena["addresses"][0]["city"] == "Kumasi"
    # Exports only include what the viewer may see.
    csv_body = ada.get("/api/v1/contacts/export/").content.decode()
    assert "Abena Pokua" in csv_body and "+233 20 765 4321" in csv_body
    assert "Abena" not in kofi.get("/api/v1/contacts/export/").content.decode()
    vc = ada.get("/api/v1/contacts/export/?as=vcf").content.decode()
    assert "FN:Abena Pokua" in vc and "ADR;TYPE=HOME" in vc
    assert act(ada, "import-rollback", id=prev["id"]).json() == {"removed": 1, "kept": 0}
    assert "Abena Pokua" not in names(ada)
    # Family imports need a contact manager.
    assert ada.post("/api/v1/contacts/import/", {"text": vcf, "ownership": "family"}, format="json").status_code == 403


@pytest.mark.django_db
def test_reviews_due_and_deactivation(fam, family_group):
    from apps.departments.contacts.services import contacts_daily

    esi, ada = cl(fam["esi"], family_group), cl(fam["ada"], family_group)
    c = new(esi, ownership_type="family", display_name="Electrician Yaw", review_every_days=30,
            channels=[{"channel_type": "mobile", "value": "+233 24 000 1234"}])
    ContactRecord.objects.filter(id=c["id"]).update(next_review_on=timezone.localdate())
    assert contacts_daily() == 1
    assert fam["esi"].notifications.filter(title="A contact is due for review").exists()
    assert act(ada, "deactivate", id=c["id"], reason="Retired").status_code == 403
    act(esi, "deactivate", id=c["id"], reason="Retired")
    assert ada.get(f"/api/v1/contacts/{c['id']}/").json()["status"] == "inactive"
    # Organisation representatives keep their history.
    org = new(esi, ownership_type="institutional", display_name="Accra Academy", identity_type="education")
    act(esi, "representative", id=org["id"], name="Mr Boateng", role="Headmaster", starts_on="2018-09-01")
    first = esi.get(f"/api/v1/contacts/{org['id']}/").json()["representatives"][0]["id"]
    act(esi, "representative", id=org["id"], name="Mrs Adjei", role="Headmistress", starts_on="2024-09-01", ends_id=first)
    reps = ada.get(f"/api/v1/contacts/{org['id']}/").json()["representatives"]
    assert [(r["name"], r["ends_on"]) for r in reps] == [("Mrs Adjei", None), ("Mr Boateng", "2024-09-01")]
