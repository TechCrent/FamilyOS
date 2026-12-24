"""Batch 10: pins and recently opened follow access, stay private, and
recently opened is cleared on sign-out."""

import pytest

from apps.departments.documents import services as docs
from apps.departments.documents.tests.test_documents import _client, _member, _upload, private_media  # noqa: F401
from apps.platform.navigation import services as nav
from apps.platform.navigation.models import Pin, RecentItem


@pytest.fixture
def people(family_group):
    return {n: _member(n, family_group) for n in ("ama", "kofi")}


@pytest.mark.django_db
def test_a_pin_stops_showing_when_access_ends(family_group, people):
    ama, kofi = people["ama"], people["kofi"]
    doc = _upload(ama, family_group, title="Ama's passport")
    share = docs.share_document(account=ama, document=doc, recipient=kofi)
    kofi_app = _client("kofi", family_group)
    assert kofi_app.post("/api/v1/navigation/pins/", {"kind": "record", "type": "document", "id": str(doc.id)}, format="json").status_code == 201
    assert kofi_app.post("/api/v1/navigation/pins/", {"kind": "area", "id": "finance"}, format="json").status_code == 201
    pins = kofi_app.get("/api/v1/navigation/pins/").json()
    assert [(p["kind"], p["title"]) for p in pins] == [("record", "Ama's passport"), ("area", "Finance")]
    docs.unshare_document(account=ama, document=doc, share_id=share.id)
    assert [p["kind"] for p in kofi_app.get("/api/v1/navigation/pins/").json()] == ["area"]
    # And nobody can pin what they can't see, or learn whether it exists.
    other = _upload(ama, family_group, title="Ama's will")
    r = kofi_app.post("/api/v1/navigation/pins/", {"kind": "record", "type": "Document", "id": str(other.id)}, format="json")
    assert r.status_code in (403, 404)
    assert kofi_app.post("/api/v1/navigation/pins/", {"kind": "area", "id": "nowhere"}, format="json").status_code == 400
    assert kofi_app.post("/api/v1/navigation/pins/", {"kind": "record", "type": "Secret", "id": str(other.id)}, format="json").status_code == 400


@pytest.mark.django_db
def test_pins_are_private_and_capped(family_group, people):
    ama_app, kofi_app = _client("ama", family_group), _client("kofi", family_group)
    for area in list(nav.AREAS)[: nav.MAX_PINS]:
        assert ama_app.post("/api/v1/navigation/pins/", {"kind": "area", "id": area}, format="json").status_code == 201
    assert ama_app.post("/api/v1/navigation/pins/", {"kind": "area", "id": "vault"}, format="json").status_code == 400
    assert kofi_app.get("/api/v1/navigation/pins/").json() == []
    pin = Pin.objects.filter(account=people["ama"]).first()
    assert kofi_app.delete(f"/api/v1/navigation/pins/{pin.id}/").status_code == 204  # not his: nothing happens
    assert Pin.objects.filter(id=pin.id).exists()
    assert ama_app.delete(f"/api/v1/navigation/pins/{pin.id}/").status_code == 204
    assert not Pin.objects.filter(id=pin.id).exists()


@pytest.mark.django_db
def test_recently_opened_keeps_twenty_hides_lost_access_and_clears_on_sign_out(family_group, people):
    ama = people["ama"]
    app = _client("ama", family_group)
    made = [_upload(ama, family_group, title=f"Doc {i}") for i in range(22)]
    for d in made:
        assert app.post("/api/v1/navigation/recent/", {"type": "Document", "id": str(d.id)}, format="json").status_code == 204
    rows = app.get("/api/v1/navigation/recent/").json()
    assert len(rows) == nav.MAX_RECENT and rows[0]["title"] == "Doc 21"
    assert RecentItem.objects.filter(account=ama).count() == nav.MAX_RECENT
    # Someone else's private document can't be added to your recent list.
    kofi_doc = _upload(people["kofi"], family_group, title="Kofi's")
    assert app.post("/api/v1/navigation/recent/", {"type": "Document", "id": str(kofi_doc.id)}, format="json").status_code in (403, 404)
    assert app.post("/api/v1/auth/logout/").status_code == 204
    assert not RecentItem.objects.filter(account=ama).exists()


@pytest.mark.django_db
def test_records_outside_search_are_named_from_the_record(family_group, people):
    from apps.departments.finance import services as fin
    from apps.departments.finance.tests.test_finance_phase2 import _grant_perm

    ama = people["ama"]
    _grant_perm(ama, family_group, fin.PERM_CREATE_COLLECTIVE)
    book = fin.create_financial_entity(account=ama, family_group=family_group, name="Roof fund", entity_type="family_fund")
    app = _client("ama", family_group)
    assert app.post("/api/v1/navigation/recent/", {"type": "FinancialEntity", "id": str(book.id)}, format="json").status_code == 204
    assert app.get("/api/v1/navigation/recent/").json()[0]["title"] == "Roof fund"
