"""Documents on a business: its own documents module
decides who sees and adds; family members who only see the registry basics don't see them."""

import uuid

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.departments.documents.models import Document

from .test_business_stage1 import _client, _shop, ppl  # noqa: F401  (fixture)


def _pdf(name="licence.pdf"):
    return SimpleUploadedFile(name, b"%PDF-1.4 licence " + uuid.uuid4().hex.encode(), content_type="application/pdf")


@pytest.mark.django_db
def test_the_business_adds_a_licence_and_registry_viewers_dont_see_it(family_group, ppl):
    b = _shop(ppl, family_group)
    url = f"/api/v1/documents/records/Business/{b.id}/"
    kofi = _client("kofi", family_group)  # runs the workspace
    r = kofi.post(url, {"file": _pdf(), "title": "Trading licence 2026", "kind": "licence"}, format="multipart")
    assert r.status_code == 201, r.content
    doc = Document.objects.get(id=r.json()["document"]["id"])
    assert doc.owner_type == "business" and doc.owner_object_id == str(b.id)
    assert [row["document"]["id"] for row in kofi.get(url).json()["documents"]] == [str(doc.id)]
    # Ama sees the business in the family registry, not its documents.
    ama = _client("ama", family_group)
    assert ama.get(url).status_code in (403, 404)
    assert str(doc.id) not in {d["id"] for d in ama.get("/api/v1/documents/").json()}
    assert ama.post(url, {"file": _pdf(), "title": "x", "kind": "other"}, format="multipart").status_code in (403, 404)
