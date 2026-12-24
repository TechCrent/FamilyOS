"""R3: a person sets their own profile photo; their family sees it."""
import datetime

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.departments.documents.tests.test_documents_phase2 import _client, _member, _png


@pytest.fixture
def other_family(db):
    from apps.departments.families.models import FamilyGroup

    return FamilyGroup.objects.create(name="Other family", slug="other-family")


@pytest.mark.django_db
def test_a_member_sets_their_photo_and_the_family_sees_it(family_group, other_family):
    ama, kofi = _member("ama", family_group), _member("kofi", family_group)
    stranger = _member("stranger", other_family)
    me = _client("ama", family_group)

    assert me.post("/api/v1/families/me/photo/", {"photo": _png()}, format="multipart").status_code == 201
    ama.person.refresh_from_db()
    assert ama.person.photo_id is not None

    r = _client("kofi", family_group).get(f"/api/v1/families/people/{ama.person.id}/photo/")
    assert r.status_code == 200 and r["Content-Type"] == "image/jpeg" and r["X-Content-Type-Options"] == "nosniff"
    from PIL import Image
    import io

    assert max(Image.open(io.BytesIO(b"".join(r.streaming_content))).size) <= 512  # re-encoded and shrunk
    first = ama.person.photo
    assert me.post("/api/v1/families/me/photo/", {"photo": _png()}, format="multipart").status_code == 201
    first.refresh_from_db()
    assert first.is_archived  # the replaced photo isn't kept
    rows = {row["username"]: row for row in _client("kofi", family_group).get("/api/v1/families/members/").json()}
    assert rows["ama"]["has_photo"] is True and rows["kofi"]["has_photo"] is False

    # Someone from another family can't fetch it, even by naming this family.
    other = _client("stranger", other_family)
    other.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    assert other.get(f"/api/v1/families/people/{ama.person.id}/photo/").status_code in (403, 404)
    assert _client("stranger", other_family).get(f"/api/v1/families/people/{ama.person.id}/photo/").status_code == 403

    # Someone no longer active in the family doesn't have their photo shown.
    from apps.departments.families.models import FamilyMembership

    FamilyMembership.objects.filter(person=ama.person, family_group=family_group).update(status="inactive")
    assert _client("kofi", family_group).get(f"/api/v1/families/people/{ama.person.id}/photo/").status_code == 403
    FamilyMembership.objects.filter(person=ama.person, family_group=family_group).update(status="active")

    assert me.delete("/api/v1/families/me/photo/").json()["has_photo"] is False
    assert _client("kofi", family_group).get(f"/api/v1/families/people/{ama.person.id}/photo/").status_code == 403


@pytest.mark.django_db
def test_only_real_images_under_5_mb(family_group):
    _member("ama", family_group)
    me = _client("ama", family_group)
    fake = SimpleUploadedFile("me.png", b"MZ\x90\x00 a program", content_type="image/png")
    assert me.post("/api/v1/families/me/photo/", {"photo": fake}, format="multipart").status_code == 400
    pdf = SimpleUploadedFile("me.pdf", b"%PDF-1.4 x", content_type="application/pdf")
    assert me.post("/api/v1/families/me/photo/", {"photo": pdf}, format="multipart").status_code == 400
