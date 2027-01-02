"""Documents on a property: added from the property,
kept in Documents, seen by whoever may see the property's documents unless personal or
confidential, removed by whoever attached it or manages the property."""

import uuid

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.departments.documents import links
from apps.departments.documents.models import Document, DocumentLink
from apps.departments.properties import services as ps

from .test_property_stage2 import _client, _family_house, ppl  # noqa: F401  (fixture)


def _pdf(name="deed.pdf"):
    return SimpleUploadedFile(name, b"%PDF-1.4 deed " + uuid.uuid4().hex.encode(), content_type="application/pdf")


def _url(prop):
    return f"/api/v1/documents/records/Property/{prop.id}/"


def _ids(client, url):
    r = client.get(url)
    return r.status_code, ([row["document"]["id"] for row in r.json()["documents"]] if r.status_code == 200 else [])


@pytest.mark.django_db
def test_a_manager_adds_a_title_deed_and_viewers_see_it(family_group, ppl):
    prop = _family_house(ppl, family_group)
    admin = _client("admin", family_group)
    r = admin.post(_url(prop), {"file": _pdf(), "title": "Land title", "kind": "title_deed"}, format="multipart")
    assert r.status_code == 201, r.content
    doc_id = r.json()["document"]["id"]
    doc = Document.objects.get(id=doc_id)
    assert doc.owner_type == "property" and doc.owner_object_id == str(prop.id)
    assert doc.category.code == "property-land"
    assert r.json()["kind_label"] == "Title or deed"

    # Shown on the property and on the Documents page, with where it's attached.
    assert _ids(admin, _url(prop)) == (200, [doc_id])
    listed = {d["id"]: d for d in admin.get("/api/v1/documents/").json()}
    assert listed[doc_id]["attached"][0]["record_type"] == "Property"
    detail = admin.get(f"/api/v1/documents/{doc_id}/").json()
    assert detail["attached_to"][0]["label"] == "East Legon House"

    # A member who sees only the family property's basic details sees neither the list nor the document.
    ama = _client("ama", family_group)
    assert _ids(ama, _url(prop))[0] in (403, 404)
    assert doc_id not in {d["id"] for d in ama.get("/api/v1/documents/").json()}

    # Given full view of the property, she sees it, and can download it.
    ps.grant_access(account=ppl["admin"], prop=prop, grantee=ppl["ama"], actions=["view"], purpose="Family records")
    assert _ids(ama, _url(prop)) == (200, [doc_id])
    assert ama.get(f"/api/v1/documents/{doc_id}/download/").status_code == 200


@pytest.mark.django_db
def test_confidential_and_personal_documents_are_not_opened_by_the_link(family_group, ppl):
    prop = _family_house(ppl, family_group)
    ps.grant_access(account=ppl["admin"], prop=prop, grantee=ppl["ama"], actions=["view"], purpose="Family records")
    admin, ama = _client("admin", family_group), _client("ama", family_group)
    secret = admin.post(_url(prop), {"file": _pdf(), "title": "Valuation", "kind": "valuation", "classification": "confidential"},
                        format="multipart").json()["document"]["id"]
    # The uploader still sees it; a viewer of the property doesn't.
    assert secret in _ids(admin, _url(prop))[1]
    assert secret not in _ids(ama, _url(prop))[1]

    # Admin's own personal document attached to the property stays personal.
    from apps.departments.documents.services import upload_document

    mine = upload_document(account=ppl["admin"], family_group=family_group, upload=_pdf("id.pdf"), title="My ID", owner_type="personal")
    r = admin.post(_url(prop) + "attach/", {"document_id": str(mine.id), "kind": "other"}, format="json")
    assert r.status_code == 201, r.content
    assert str(mine.id) not in _ids(ama, _url(prop))[1]


@pytest.mark.django_db
def test_only_managers_add_and_only_attacher_or_manager_removes(family_group, ppl):
    prop = _family_house(ppl, family_group)
    ps.grant_access(account=ppl["admin"], prop=prop, grantee=ppl["ama"], actions=["view"], purpose="Family records")
    ps.grant_access(account=ppl["admin"], prop=prop, grantee=ppl["esi"], actions=["documents"], purpose="Keeps the papers")
    ama, esi, admin = _client("ama", family_group), _client("esi", family_group), _client("admin", family_group)

    # View alone can't add.
    assert ama.post(_url(prop), {"file": _pdf(), "title": "x", "kind": "other"}, format="multipart").status_code == 403
    assert ama.get(_url(prop)).json()["can_add"] is False
    # The documents right can; a kind must be chosen from the property's list.
    assert esi.post(_url(prop), {"file": _pdf(), "title": "Plan", "kind": "nonsense"}, format="multipart").status_code == 400
    r = esi.post(_url(prop), {"file": _pdf(), "title": "Plan", "kind": "site_plan"}, format="multipart")
    assert r.status_code == 201
    link_id, doc_id = r.json()["link_id"], r.json()["document"]["id"]

    # A viewer can't remove it; the manager can, and the document stays in Documents.
    assert ama.delete(f"/api/v1/documents/links/{link_id}/").status_code == 403
    rows = {row["link_id"]: row for row in admin.get(_url(prop)).json()["documents"]}
    assert rows[link_id]["can_unlink"] is True
    assert admin.delete(f"/api/v1/documents/links/{link_id}/").status_code == 204
    assert not DocumentLink.objects.filter(id=link_id).exists()
    assert Document.objects.filter(id=doc_id, is_archived=False).exists()


@pytest.mark.django_db
def test_properties_missing_a_title_deed(family_group, ppl):
    prop = _family_house(ppl, family_group)
    admin = _client("admin", family_group)
    missing = admin.get("/api/v1/documents/records/Property/missing/?kind=title_deed").json()
    assert [r["record_id"] for r in missing["records"]] == [str(prop.id)]
    admin.post(_url(prop), {"file": _pdf(), "title": "Title", "kind": "title_deed"}, format="multipart")
    assert admin.get("/api/v1/documents/records/Property/missing/?kind=title_deed").json()["records"] == []
    # Unknown record types and records aren't revealed.
    assert admin.get("/api/v1/documents/records/Nope/x/").status_code == 403
    assert admin.get(f"/api/v1/documents/records/Property/{uuid.uuid4()}/").status_code == 403


@pytest.mark.django_db
def test_older_property_links_show_in_the_new_section(family_group, ppl):
    prop = _family_house(ppl, family_group)
    from apps.departments.documents.services import upload_document

    doc = upload_document(account=ppl["admin"], family_group=family_group, upload=_pdf(), title="Old deed",
                          owner_type="property", owner_object_id=str(prop.id))
    ps.link_document(account=ppl["admin"], prop=prop, document_id=str(doc.id), doc_type="Title deed")
    assert DocumentLink.objects.get(document=doc).kind == "title_deed"
    assert links.attachable("property").record_type == "Property"


# ---- fixes --------------------------------------------------------------------------


def _shared_read_only(ppl, family_group, prop):
    """A family document someone else uploaded, shared read-only with Ama (who owns `prop`)."""
    from apps.departments.documents.models import DocumentShare
    from apps.departments.documents.services import upload_document

    doc = upload_document(account=ppl["kofi"], family_group=family_group, upload=_pdf("minutes.pdf"), title="Family minutes",
                          owner_type="family")
    DocumentShare.objects.create(document=doc, account=ppl["ama"], access="view", granted_by=ppl["kofi"])
    return doc


@pytest.mark.django_db
def test_old_routes_only_open_documents_the_person_could_open(family_group, ppl):
    prop = ps.propose_property(account=ppl["ama"], family_group=family_group, name="Ama's plot", ownership="individual",
                               property_type="land")
    if prop.review_status != "approved":  # a private property needs no review
        ps.review_registration(account=ppl["verifier"], prop=prop, decision="approve")
    ps.grant_access(account=ppl["ama"], prop=prop, grantee=ppl["esi"], actions=["view"], purpose="Sister")
    doc = _shared_read_only(ppl, family_group, prop)
    # Ama may see it but not change it: the old link is kept, nothing is opened to Esi.
    ps.link_document(account=ppl["ama"], prop=prop, document_id=str(doc.id), doc_type="Minutes")
    assert not DocumentLink.objects.filter(document=doc).exists()
    assert str(doc.id) not in _ids(_client("esi", family_group), _url(prop))[1]
    # Her own upload, named as a lease, is attached.
    from apps.departments.documents.services import upload_document

    lease = upload_document(account=ppl["ama"], family_group=family_group, upload=_pdf("lease.pdf"), title="Lease",
                            owner_type="property", owner_object_id=str(prop.id))
    ps.link_document(account=ppl["ama"], prop=prop, document_id=str(lease.id), doc_type="Tenancy agreement")
    assert DocumentLink.objects.get(document=lease).kind == "lease"


@pytest.mark.django_db
def test_confidential_property_documents_stay_with_the_uploader_even_for_collective_viewers(family_group, ppl):
    from .test_property_stage2 import _grant

    prop = _family_house(ppl, family_group)
    _grant(ppl["yaw"], family_group, "d11.documents.view_collective", "d11.documents.manage_collective")
    ps.grant_access(account=ppl["admin"], prop=prop, grantee=ppl["yaw"], actions=["view"], purpose="Records")
    admin, yaw = _client("admin", family_group), _client("yaw", family_group)
    secret = admin.post(_url(prop), {"file": _pdf(), "title": "Valuation", "kind": "valuation", "classification": "confidential"},
                        format="multipart").json()["document"]["id"]
    assert secret not in {d["id"] for d in yaw.get("/api/v1/documents/").json()}
    open_doc = admin.post(_url(prop), {"file": _pdf(), "title": "Plan", "kind": "site_plan"}, format="multipart").json()["document"]["id"]
    assert open_doc in {d["id"] for d in yaw.get("/api/v1/documents/").json()}


@pytest.mark.django_db
def test_a_link_never_gives_edit_rights(family_group, ppl):
    from apps.departments.documents.services import can_edit, upload_document

    from .test_property_stage2 import _grant

    prop = _family_house(ppl, family_group)
    # A document only Kofi and Admin reach directly, attached to the property by Admin who uploaded it.
    doc = upload_document(account=ppl["admin"], family_group=family_group, upload=_pdf(), title="Builder's contract",
                          owner_type="family")
    links.attach_existing(account=ppl["admin"], family_group=family_group, record_type="Property", record_id=str(prop.id),
                          document_id=str(doc.id), kind="other")
    _grant(ppl["yaw"], family_group, "d11.documents.manage_collective")
    ps.grant_access(account=ppl["admin"], prop=prop, grantee=ppl["yaw"], actions=["view"], purpose="Records")
    from apps.platform.authz.services import has_permission

    assert not has_permission(account=ppl["yaw"], family_group=family_group, permission_code="d11.documents.view_collective")
    assert str(doc.id) in _ids(_client("yaw", family_group), _url(prop))[1]  # seen through the link
    assert can_edit(account=ppl["yaw"], document=doc) is False  # but not changed through it


@pytest.mark.django_db
def test_disposed_documents_drop_off_and_bad_ids_are_refused(family_group, ppl):
    prop = _family_house(ppl, family_group)
    ps.grant_access(account=ppl["admin"], prop=prop, grantee=ppl["ama"], actions=["edit"], purpose="Helps run it")
    admin, ama = _client("admin", family_group), _client("ama", family_group)
    r = admin.post(_url(prop), {"file": _pdf(), "title": "Title", "kind": "title_deed"}, format="multipart").json()
    # Edit rights on the property may remove it.
    assert {row["link_id"]: row for row in ama.get(_url(prop)).json()["documents"]}[r["link_id"]]["can_unlink"] is True
    Document.objects.filter(id=r["document"]["id"]).update(status=Document.Status.DISPOSED)
    assert _ids(ama, _url(prop))[1] == []
    missing = admin.get("/api/v1/documents/records/Property/missing/?kind=title_deed").json()["records"]
    assert [m["record_id"] for m in missing] == [str(prop.id)]
    bad = admin.post(_url(prop) + "attach/", {"document_id": "not-an-id", "kind": "other"}, format="json")
    assert bad.status_code == 403


def _photo(name="front.png", side=3000):
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (side, side // 2), (uuid.uuid4().int % 255, 90, 40)).save(buf, format="PNG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")


@pytest.mark.django_db
def test_a_photo_is_made_smaller_but_a_paper_is_kept_as_it_was(family_group, ppl):
    from PIL import Image

    prop = _family_house(ppl, family_group)
    admin = _client("admin", family_group)
    r = admin.post(_url(prop), {"file": _photo(), "title": "Front", "kind": "photo"}, format="multipart")
    assert r.status_code == 201, r.content
    asset = Document.objects.get(id=r.json()["document"]["id"]).file
    assert max(Image.open(asset.file).size) == 2048 and asset.original_filename == "front.jpg"
    r = admin.post(_url(prop), {"file": _photo("deed.png"), "title": "Deed", "kind": "title_deed"}, format="multipart")
    assert max(Image.open(Document.objects.get(id=r.json()["document"]["id"]).file.file).size) == 3000


@pytest.mark.django_db
def test_only_so_many_photos_go_on_one_property(family_group, ppl, monkeypatch):
    monkeypatch.setattr(links.attachable("Property"), "photo_limit", 1)
    prop = _family_house(ppl, family_group)
    admin = _client("admin", family_group)
    send = lambda kind, file: admin.post(_url(prop), {"file": file, "title": "One", "kind": kind}, format="multipart").status_code  # noqa: E731
    assert send("photo", _photo(side=50)) == 201
    assert send("photo", _photo(side=60)) == 400
    assert send("receipt", _pdf()) == 201


@pytest.mark.django_db
def test_a_file_that_is_not_really_a_photo_is_refused(family_group, ppl):
    prop = _family_house(ppl, family_group)
    bad = SimpleUploadedFile("front.png", b"not a picture", content_type="image/png")
    assert _client("admin", family_group).post(_url(prop), {"file": bad, "title": "x", "kind": "photo"}, format="multipart").status_code == 400


@pytest.mark.django_db
def test_a_picture_that_cannot_be_made_smaller_is_refused_as_a_photo(family_group, ppl):
    """It would be kept with the place it was taken."""
    prop = _family_house(ppl, family_group)
    heic = SimpleUploadedFile("front.heic", b"\x00\x00\x00\x18ftypheic" + b"0" * 64, content_type="image/heic")
    r = _client("admin", family_group).post(_url(prop), {"file": heic, "title": "x", "kind": "photo"}, format="multipart")
    assert r.status_code == 400 and "JPEG, PNG or WebP" in str(r.json())


@pytest.mark.django_db
def test_the_documents_officer_learns_nothing_from_one_room_of_a_private_home(family_group, ppl):
    from apps.departments.documents.services import PERM_VIEW_COLLECTIVE
    from apps.departments.properties import parts

    from .test_property_stage1 import _grant

    prop = ps.propose_property(account=ppl["ama"], family_group=family_group, name="Ama's home", ownership="individual", property_type="residential")
    room = parts.add(account=ppl["ama"], prop=prop, name="Guest room", component_type="room")
    _grant(ppl["kofi"], family_group, PERM_VIEW_COLLECTIVE)
    ps.grant_access(account=ppl["ama"], prop=prop, grantee=ppl["kofi"], actions=["maintenance"], purpose="Repairs", component_ids=[room.id])
    sent = _client("ama", family_group).post(_url(prop), {"file": _pdf(), "title": "Deed", "kind": "title_deed"}, format="multipart")
    assert sent.status_code == 201
    kofi = _client("kofi", family_group)
    assert _ids(kofi, _url(prop))[0] in (403, 404)
    assert "Deed" not in str(kofi.get("/api/v1/documents/").json())
