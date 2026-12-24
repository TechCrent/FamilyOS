"""D11 Phase 2: safer intake, versions, integrity, previews, superseding,
retention, legal holds and two-person disposal (spec §6.2, §7-§8, §15)."""

import datetime
import io
import uuid

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.departments.documents import lifecycle
from apps.departments.documents import services as ds
from apps.departments.documents.models import DisposalRecord, Document, DocumentCategory

PASSWORD = "CorrectHorseBattery1!"


def _member(username, family_group):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1985, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _grant(account, family_group, *codes):
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    role = Role.objects.create(family_group=family_group, code=f"r-{account.username}", name="r", department="D11")
    for code in codes:
        role.permissions.add(Permission.objects.get_or_create(code=code, defaults={"name": code, "department": "D11"})[0])
    RoleAssignment.objects.create(account=account, family_group=family_group, role=role)


def _client(username, family_group):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(request=request, username=username, password=PASSWORD,
                                   device_fingerprint=f"{username}-d", family_group_id=str(family_group.id))
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


def _pdf(name="deed.pdf", tag=None):
    return SimpleUploadedFile(name, b"%PDF-1.4 " + (tag or uuid.uuid4().hex).encode(), content_type="application/pdf")


def _png():
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (1200, 800), (184, 135, 58)).save(buf, format="PNG")
    return SimpleUploadedFile("photo.png", buf.getvalue(), content_type="image/png")


@pytest.fixture
def people(family_group):
    return {n: _member(n, family_group) for n in ("ama", "kofi", "esi", "yaw")}


def _upload(account, family_group, upload=None, **kw):
    kw.setdefault("title", "Land deed")
    kw.setdefault("owner_type", "personal")
    return ds.upload_document(account=account, family_group=family_group, upload=upload or _pdf(), **kw)


# --- intake --------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_files_must_be_what_they_claim_and_no_programs_or_viruses(family_group, people):
    ama = people["ama"]
    bad = [
        SimpleUploadedFile("invoice.pdf", b"MZ\x90\x00 this is really a windows program", content_type="application/pdf"),
        SimpleUploadedFile("photo.jpg", b"%PDF-1.4 not a jpeg", content_type="image/jpeg"),
        SimpleUploadedFile("notes.txt", b"hello\x00\x01\x02binary", content_type="text/plain"),
        SimpleUploadedFile("eicar.txt", lifecycle.EICAR, content_type="text/plain"),
    ]
    for upload in bad:
        with pytest.raises(ValidationPlatformError):
            _upload(ama, family_group, upload)
    assert Document.objects.count() == 0
    doc = _upload(ama, family_group)
    assert doc.versions.get().scan_status == "not_scanned"


@pytest.mark.django_db
def test_a_configured_scanner_that_is_down_fails_closed(family_group, people, settings):
    settings.DOCUMENT_SCANNER = "clamav"
    settings.CLAMAV_HOST, settings.CLAMAV_PORT = "127.0.0.1", 1  # nothing listens there
    with pytest.raises(ValidationPlatformError) as err:
        _upload(people["ama"], family_group)
    assert "scanner" in str(err.value.message) and Document.objects.count() == 0


@pytest.mark.django_db
def test_duplicates_need_confirmation_but_never_reveal_others_documents(family_group, people):
    ama, kofi = people["ama"], people["kofi"]
    same = b"%PDF-1.4 the very same bytes"
    _upload(ama, family_group, SimpleUploadedFile("a.pdf", same), title="Ama's copy")
    with pytest.raises(ValidationPlatformError) as err:
        _upload(ama, family_group, SimpleUploadedFile("b.pdf", same), title="Again")
    assert err.value.code == "possible_duplicate"
    _upload(ama, family_group, SimpleUploadedFile("b.pdf", same), title="Again", allow_duplicate=True)
    _upload(kofi, family_group, SimpleUploadedFile("c.pdf", same), title="Kofi's")  # Ama's copy is private: no hint


# --- versions and integrity ------------------------------------------------------------------------


@pytest.mark.django_db
def test_versions_never_overwrite_and_concurrent_uploads_are_caught(family_group, people):
    ama = people["ama"]
    doc = _upload(ama, family_group)
    v1 = doc.versions.get(number=1)
    lifecycle.add_version(account=ama, document=doc, upload=_pdf(), summary="Signed copy", based_on=1)
    doc.refresh_from_db()
    assert doc.current_version == 2 and doc.versions.count() == 2
    assert doc.versions.get(number=1).checksum_sha256 == v1.checksum_sha256  # untouched
    with pytest.raises(ValidationPlatformError) as err:
        lifecycle.add_version(account=ama, document=doc, upload=_pdf(), based_on=1)  # stale
    assert "version 2" in str(err.value.message)
    lifecycle.restore_version(account=ama, document=doc, number=1)
    doc.refresh_from_db()
    assert doc.current_version == 3 and doc.file_id == v1.file_id and doc.versions.count() == 3
    with pytest.raises(PermissionDeniedError):
        lifecycle.add_version(account=people["kofi"], document=doc, upload=_pdf())


@pytest.mark.django_db
def test_integrity_check_spots_a_tampered_file(family_group, people):
    ama = people["ama"]
    doc = _upload(ama, family_group)
    assert lifecycle.verify_integrity(account=ama, document=doc) == [{"version": 1, "status": "intact"}]
    with doc.file.file.open("wb") as fh:
        fh.write(b"%PDF-1.4 quietly altered")
    assert lifecycle.verify_integrity(account=ama, document=doc) == [{"version": 1, "status": "changed"}]


@pytest.mark.django_db
def test_previews_are_derived_small_and_locked_down(family_group, people):
    ama = people["ama"]
    doc = _upload(ama, family_group, _png(), title="House photo")
    r = _client("ama", family_group).get(f"/api/v1/documents/{doc.id}/preview/")
    from PIL import Image

    img = Image.open(io.BytesIO(r.content))
    assert r["Content-Type"] == "image/jpeg" and max(img.size) == 640
    assert r["Content-Security-Policy"] == "default-src 'none'; sandbox" and r["X-Content-Type-Options"] == "nosniff"
    pdf = _upload(ama, family_group)
    assert _client("ama", family_group).get(f"/api/v1/documents/{pdf.id}/preview/").status_code == 400
    assert _client("kofi", family_group).get(f"/api/v1/documents/{doc.id}/preview/").status_code == 403


# --- superseding ----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_superseded_documents_stay_identifiable(family_group, people):
    ama = people["ama"]
    old = _upload(ama, family_group, title="Tenancy 2025")
    new = _upload(ama, family_group, title="Tenancy 2026")
    with pytest.raises(ValidationPlatformError):
        lifecycle.supersede(account=ama, document=old, replacement=new, reason="")
    lifecycle.supersede(account=ama, document=old, replacement=new, reason="Renewed with new rent")
    old.refresh_from_db()
    assert old.status == "superseded" and old.superseded_by == new and old.versions.count() == 1


# --- retention, holds, disposal --------------------------------------------------------------------


@pytest.mark.django_db
def test_retention_flags_never_deletes_and_disposal_needs_two_people(family_group, people):
    ama, kofi, esi, yaw = people["ama"], people["kofi"], people["esi"], people["yaw"]
    category = DocumentCategory.objects.filter(family_group__isnull=True).first()
    with pytest.raises(PermissionDeniedError):
        lifecycle.set_rule(account=ama, family_group=family_group, category=category, keep_years=7, basis="Tax law")
    _grant(kofi, family_group, lifecycle.PERM_RECORDS, lifecycle.PERM_DISPOSE)
    _grant(esi, family_group, lifecycle.PERM_DISPOSE, lifecycle.PERM_HOLD)
    doc = _upload(ama, family_group, category_id=category.id, document_date=datetime.date(2010, 1, 1))
    lifecycle.set_rule(account=kofi, family_group=family_group, category=category, keep_years=7, basis="Tax records: 7 years")
    doc.refresh_from_db()
    assert doc.retain_until == datetime.date(2017, 1, 1)
    assert lifecycle.flag_due() == 1
    doc.refresh_from_db()
    assert doc.status == "pending_disposal" and doc.file.file  # flagged, nothing deleted
    with pytest.raises(PermissionDeniedError):
        lifecycle.request_disposal(account=ama, document=doc, reason="Mine anyway")  # editing rights aren't enough (§15.4)
    lifecycle.request_disposal(account=kofi, document=doc, reason="Past retention, no further use")
    with pytest.raises(PermissionDeniedError):
        lifecycle.approve_disposal(account=kofi, document=doc)  # not the same person
    lifecycle.set_legal_hold(account=esi, document=doc, on=True, reason="Boundary dispute", authority="Lawyer's letter 12 Nov")
    doc.refresh_from_db()
    with pytest.raises(ValidationPlatformError):
        lifecycle.request_disposal(account=kofi, document=doc, reason="again")
    lifecycle.set_legal_hold(account=esi, document=doc, on=False, reason="Dispute settled")
    lifecycle.request_disposal(account=kofi, document=doc, reason="Past retention, no further use")
    stored = doc.file.file.name
    record = lifecycle.approve_disposal(account=esi, document=doc)
    doc.refresh_from_db()
    from django.core.files.storage import default_storage

    assert doc.status == "disposed" and not default_storage.exists(stored)
    assert DisposalRecord.objects.get(id=record.id).checksums and record.approved_by == esi and record.requested_by == kofi
    assert _client("ama", family_group).get(f"/api/v1/documents/{doc.id}/download/").status_code == 400
    assert yaw  # an unrelated member was never involved


@pytest.mark.django_db
def test_keeping_longer_clears_the_flag(family_group, people):
    ama, kofi = people["ama"], people["kofi"]
    _grant(kofi, family_group, lifecycle.PERM_RECORDS)
    doc = _upload(ama, family_group)
    doc.retain_until = timezone.localdate() - datetime.timedelta(days=1)
    doc.save()
    lifecycle.flag_due()
    lifecycle.keep_longer(account=kofi, document=Document.objects.get(id=doc.id), years=5, reason="Still in use for the loan")
    doc.refresh_from_db()
    assert doc.status == "active" and doc.retain_until > timezone.localdate()


@pytest.mark.django_db
def test_api_versions_history_and_new_fields(family_group, people):
    ama = _client("ama", family_group)
    created = ama.post("/api/v1/documents/", {"file": _pdf(), "title": "Will", "owner_type": "personal"}, format="multipart").json()
    base = f"/api/v1/documents/{created['id']}/"
    assert created["current_version"] == 1 and created["scan_status"] == "not_scanned"
    r = ama.post(base + "versions/", {"file": _pdf(), "summary": "Witnessed", "based_on": 1}, format="multipart")
    assert r.status_code == 201 and r.json()["number"] == 2
    versions = ama.get(base + "versions/").json()
    assert [v["number"] for v in versions] == [2, 1] and versions[0]["current"]
    assert ama.get(base + "versions/1/download/").status_code == 200
    assert [e["action"] for e in ama.get(base + "events/").json()][:2] == ["version_added", "uploaded"]
    assert _client("kofi", family_group).get(base + "versions/").status_code == 403



@pytest.mark.django_db
def test_huge_images_are_not_decompressed_for_a_preview(family_group, people, monkeypatch):
    """Outsider-review finding: a small file can claim enormous dimensions."""
    ama = people["ama"]
    doc = _upload(ama, family_group, _png(), title="Suspicious image")
    monkeypatch.setattr(lifecycle, "MAX_PREVIEW_PIXELS", 1000)
    with pytest.raises(ValidationPlatformError):
        lifecycle.preview(account=ama, document=doc)


@pytest.mark.django_db
def test_a_real_pdf_previews_its_first_page_as_an_image(family_group, people):
    """R3: the first page of a PDF, drawn as a small JPEG; others still can't open it."""
    from PIL import Image
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 720, "Land deed, page one")
    c.showPage()
    c.drawString(72, 720, "Page two")
    c.save()
    ama = people["ama"]
    doc = _upload(ama, family_group, SimpleUploadedFile("deed.pdf", buf.getvalue(), content_type="application/pdf"),
                  title="Deed with pages")
    r = _client("ama", family_group).get(f"/api/v1/documents/{doc.id}/preview/")
    assert r.status_code == 200 and r["Content-Type"] == "image/jpeg"
    img = Image.open(io.BytesIO(r.content))
    assert max(img.size) <= 900 and img.format == "JPEG"
    assert r["Content-Security-Policy"] == "default-src 'none'; sandbox"
    assert _client("kofi", family_group).get(f"/api/v1/documents/{doc.id}/preview/").status_code == 403
