"""D11 Documents and Records, Phase 1 (spec §3-§7, §13, §22)."""

import datetime

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import APIClient

from apps.platform.audit.models import AuditRecord
from apps.platform.authn.services import login_with_password
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.departments.documents import services
from apps.departments.documents.models import Document, DocumentCategory
from apps.platform.files.models import FileAsset

PASSWORD = "CorrectHorseBattery1!"


@pytest.fixture(autouse=True)
def private_media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


def _member(username, family_group):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1990, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(
        family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE
    )
    return account


def _grant(account, family_group, code):
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    perm, _ = Permission.objects.get_or_create(code=code, defaults={"name": code, "department": "D11"})
    role = Role.objects.create(
        family_group=family_group, code=f"r-{account.username}-{code}", name=code, department="D11"
    )
    role.permissions.add(perm)
    RoleAssignment.objects.create(account=account, family_group=family_group, role=role)


def _file(name="passport.pdf", content=None):
    # Unique content per upload: Phase 2 asks before storing an exact duplicate.
    import uuid

    if content is None:
        content = b"%PDF-1.4 test document " + uuid.uuid4().hex.encode()
    return SimpleUploadedFile(name, content, content_type="application/pdf")


def _client(username, family_group):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(
        request=request, username=username, password=PASSWORD,
        device_fingerprint=f"{username}-device", family_group_id=str(family_group.id),
    )
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


def _upload(account, family_group, **kw):
    params = dict(account=account, family_group=family_group, upload=_file(), title="Passport", owner_type="personal")
    params.update(kw)
    return services.upload_document(**params)


def _sees(account, family_group, doc):
    return any(d.id == doc.id for d in services.visible_documents(account=account, family_group=family_group))


@pytest.fixture
def ada(family_group):
    return _member("ada", family_group)


@pytest.fixture
def kofi(family_group):
    return _member("kofi", family_group)


# ---- privacy -----------------------------------------------------------------------


@pytest.mark.django_db
def test_personal_document_is_private_to_its_owner(family_group, ada, kofi):
    doc = _upload(ada, family_group)
    assert doc.owner_person_id == ada.person_id
    assert _sees(ada, family_group, doc)
    assert not _sees(kofi, family_group, doc)  # family membership alone is not enough


@pytest.mark.django_db
def test_family_document_needs_the_collective_permission(family_group, ada, kofi):
    doc = _upload(ada, family_group, owner_type="family", classification="family_shared")
    assert _sees(ada, family_group, doc)          # uploader
    assert not _sees(kofi, family_group, doc)     # "family-shared" label grants nothing
    _grant(kofi, family_group, services.PERM_VIEW_COLLECTIVE)
    assert _sees(kofi, family_group, doc)


@pytest.mark.django_db
def test_classification_never_grants_or_denies_access(family_group, ada, kofi):
    secret = _upload(ada, family_group, classification="highly_confidential")
    public = _upload(ada, family_group, classification="public")
    assert _sees(ada, family_group, secret)
    assert not _sees(kofi, family_group, public)


@pytest.mark.django_db
def test_personal_document_for_someone_else_needs_their_delegation(family_group, ada, kofi):
    from apps.platform.authz.authority import grant_delegation

    with pytest.raises(PermissionDeniedError):
        _upload(kofi, family_group, owner_person=ada.person)
    grant_delegation(
        family_group=family_group, represented=ada.person, representative=kofi.person,
        basis="informal_family", granted_by=ada,
        scopes=[{"department": "D11", "resource_type": "Document", "permitted_actions": ["upload", "view"]}],
    )
    doc = _upload(kofi, family_group, owner_person=ada.person, title="Ada's certificate")
    assert doc.owner_person_id == ada.person_id and doc.uploaded_by_id == kofi.id
    assert _sees(ada, family_group, doc) and _sees(kofi, family_group, doc)
    # Kofi also sees Ada's own documents through the delegation's "view" scope.
    own = _upload(ada, family_group, title="Ada's own")
    assert _sees(kofi, family_group, own)


@pytest.mark.django_db
def test_entity_document_needs_a_real_owning_record(family_group, ada, kofi):
    from apps.departments.properties.models import Property

    prop = Property.objects.create(family_group=family_group, name="Kumasi house", review_status="approved", status="active")
    with pytest.raises(ValidationPlatformError):
        _upload(ada, family_group, owner_type="property", owner_object_id="00000000-0000-0000-0000-000000000001")
    doc = _upload(ada, family_group, owner_type="property", owner_object_id=str(prop.id), title="Title deed")
    assert not _sees(kofi, family_group, doc)
    _grant(kofi, family_group, services.PERM_VIEW_COLLECTIVE)
    assert _sees(kofi, family_group, doc)


@pytest.mark.django_db
def test_outsider_sees_nothing(family_group, other_family, ada):
    doc = _upload(ada, family_group)
    outsider = _member("outsider", other_family)
    assert services.visible_documents(account=outsider, family_group=family_group) == []
    assert not services.can_view(account=outsider, document=doc)


# ---- upload validation -------------------------------------------------------------


@pytest.mark.django_db
def test_upload_validation_leaves_nothing_behind(family_group, ada, settings):
    settings.DOCUMENT_MAX_UPLOAD_MB = 1
    bad = [
        dict(upload=_file("script.exe", b"MZ")),
        dict(upload=_file("empty.pdf", b"")),
        dict(upload=_file("big.pdf", b"x" * (1024 * 1024 + 1))),
        dict(title=""),
        dict(owner_type="nonsense"),
        dict(category_id="00000000-0000-0000-0000-000000000009"),
    ]
    for kw in bad:
        with pytest.raises(ValidationPlatformError):
            _upload(ada, family_group, **kw)
    assert Document.objects.count() == 0
    assert FileAsset.objects.count() == 0


@pytest.mark.django_db
def test_upload_records_checksum_tags_and_category(family_group, ada):
    category = DocumentCategory.objects.get(code="personal-identification", family_group=None)
    doc = _upload(ada, family_group, tags=["Travel", "travel", " ID "], category_id=str(category.id))
    assert sorted(t.name for t in doc.tags.all()) == ["id", "travel"]
    assert doc.category == category
    assert len(doc.file.checksum_sha256) == 64
    assert AuditRecord.objects.filter(action="document.uploaded", object_id=str(doc.id)).exists()


@pytest.mark.django_db
def test_nineteen_system_categories_are_seeded(family_group, ada):
    assert len(_client("ada", family_group).get("/api/v1/documents/categories/").json()) == 19


# ---- editing and sharing -------------------------------------------------------------


@pytest.mark.django_db
def test_who_may_edit(family_group, ada, kofi):
    from apps.platform.authz.authority import grant_delegation

    grant_delegation(
        family_group=family_group, represented=ada.person, representative=kofi.person,
        basis="informal_family", granted_by=ada,
        scopes=[{"department": "D11", "resource_type": "Document", "permitted_actions": ["upload"]}],
    )
    doc = _upload(kofi, family_group, owner_person=ada.person)
    assert services.can_edit(account=ada, document=doc)        # owner
    assert not services.can_edit(account=kofi, document=doc)   # uploader alone cannot
    services.share_document(account=ada, document=doc, recipient=kofi, access="view")
    assert not services.can_edit(account=kofi, document=doc)
    services.share_document(account=ada, document=doc, recipient=kofi, access="edit")
    assert services.can_edit(account=kofi, document=doc)


@pytest.mark.django_db
def test_sharing_rules(family_group, other_family, ada, kofi):
    doc = _upload(ada, family_group)
    outsider = _member("outsider", other_family)
    with pytest.raises(ValidationPlatformError):
        services.share_document(account=ada, document=doc, recipient=outsider)
    share = services.share_document(account=ada, document=doc, recipient=kofi)
    assert _sees(kofi, family_group, doc)
    with pytest.raises(PermissionDeniedError):   # a recipient can't re-share
        services.share_document(account=kofi, document=doc, recipient=ada)
    services.unshare_document(account=ada, document=doc, share_id=share.id)
    assert not _sees(kofi, family_group, doc)


@pytest.mark.django_db
def test_expired_share_gives_no_access(family_group, ada, kofi):
    doc = _upload(ada, family_group)
    services.share_document(
        account=ada, document=doc, recipient=kofi, expires_at=timezone.now() - datetime.timedelta(minutes=1)
    )
    assert not _sees(kofi, family_group, doc)


@pytest.mark.django_db
def test_archive_hides_and_restore_returns(family_group, ada):
    doc = _upload(ada, family_group)
    services.set_archived(account=ada, document=doc, archived=True, reason="Expired passport")
    assert not _sees(ada, family_group, doc)
    archived = services.visible_documents(account=ada, family_group=family_group, include_archived=True)
    assert [d.id for d in archived] == [doc.id]
    services.set_archived(account=ada, document=doc, archived=False)
    assert _sees(ada, family_group, doc)


# ---- API, download, search and activity ------------------------------------------------


@pytest.mark.django_db
def test_upload_and_download_through_the_api(family_group, ada, kofi):
    c = _client("ada", family_group)
    resp = c.post(
        "/api/v1/documents/",
        {"file": _file(), "title": "Passport", "owner_type": "personal", "tags": "travel,id"},
        format="multipart",
    )
    assert resp.status_code == 201, resp.content
    doc_id = resp.json()["id"]
    assert resp.json()["tags"] == ["id", "travel"]

    download = c.get(f"/api/v1/documents/{doc_id}/download/")
    assert download.status_code == 200
    assert b"".join(download.streaming_content).startswith(b"%PDF-1.4 test document")
    assert AuditRecord.objects.filter(action="document.downloaded", object_id=doc_id).exists()

    other = _client("kofi", family_group)
    assert other.get(f"/api/v1/documents/{doc_id}/").status_code == 403
    assert other.get(f"/api/v1/documents/{doc_id}/download/").status_code == 403
    assert other.get("/api/v1/documents/").json() == []


@pytest.mark.django_db
def test_documents_reach_search_only_for_people_who_can_see_them(family_group, ada, kofi):
    from apps.platform.search.services import search

    doc = _upload(ada, family_group, title="Kumasi land title", description="Plot 14")
    assert [r["object_id"] for r in search(account=ada, family_group=family_group, query="Kumasi")] == [str(doc.id)]
    assert search(account=kofi, family_group=family_group, query="Kumasi") == []
    services.set_archived(account=ada, document=doc, archived=True)
    assert search(account=ada, family_group=family_group, query="Kumasi") == []


@pytest.mark.django_db
def test_upload_activity_is_visible_only_to_people_who_can_see_the_document(family_group, ada, kofi):
    from apps.platform.activity.services import authorised_feed

    _upload(ada, family_group, title="Will")
    assert any(e.title == "Document added: Will" for e in authorised_feed(account=ada, family_group=family_group))
    assert not any(e.title == "Document added: Will" for e in authorised_feed(account=kofi, family_group=family_group))


# ---- stored files (the old file endpoints) -----------------------------------------------


@pytest.mark.django_db
def test_uploaded_files_are_not_publicly_served(family_group, ada):
    doc = _upload(ada, family_group)
    assert APIClient().get(f"/media/{doc.file.file.name}").status_code == 404


@pytest.mark.django_db
def test_file_endpoints_check_access(family_group, ada, kofi):
    doc = _upload(ada, family_group)
    asset_id = doc.file_id
    mine = _client("ada", family_group).get(f"/api/v1/files/{asset_id}/").json()
    assert mine["download_url"] == f"/api/v1/files/{asset_id}/download/"
    assert "url" not in mine
    kofi_client = _client("kofi", family_group)
    assert kofi_client.get(f"/api/v1/files/{asset_id}/").status_code == 403
    assert kofi_client.get(f"/api/v1/files/{asset_id}/download/").status_code == 403
    assert kofi_client.get("/api/v1/files/").json() == []
    services.share_document(account=ada, document=doc, recipient=kofi)
    assert kofi_client.get(f"/api/v1/files/{asset_id}/download/").status_code == 200
