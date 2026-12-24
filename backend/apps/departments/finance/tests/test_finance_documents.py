"""Documents on finance records: investments, funds,
money requests, loans and claims. Family funds' documents reach whoever sees the record's amounts;
personal books' documents stay their owner's; children never see them."""

import uuid

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.departments.documents import links
from apps.departments.documents.models import Document
from apps.departments.finance import services as fin
from apps.platform.common.exceptions import PermissionDeniedError

from .test_finance_phase2 import _client
from .test_finance_requests import fund  # noqa: F401
from .test_investments import _tbill


def _pdf(name="proof.pdf"):
    return SimpleUploadedFile(name, b"%PDF-1.4 proof " + uuid.uuid4().hex.encode(), content_type="application/pdf")


def _url(record_type, record_id):
    return f"/api/v1/documents/records/{record_type}/{record_id}/"


def _ids(client, url):
    r = client.get(url)
    return r.status_code, ([row["document"]["id"] for row in r.json()["documents"]] if r.status_code == 200 else [])


@pytest.mark.django_db
def test_investment_documents_reach_the_book_and_its_investors_not_children(fund, family_group):
    p, e, bank, _ = fund
    inv = _tbill(p, e, bank)  # nana is the tagged investor
    kofi = _client("kofi", family_group)
    r = kofi.post(_url("Investment", inv.id), {"file": _pdf(), "title": "T-bill certificate", "kind": "certificate"}, format="multipart")
    assert r.status_code == 201, r.content
    doc_id = r.json()["document"]["id"]
    assert Document.objects.get(id=doc_id).owner_type == "family"

    assert doc_id in _ids(_client("esi", family_group), _url("Investment", inv.id))[1]  # second keeper
    nana = _client("nana", family_group)
    assert doc_id in _ids(nana, _url("Investment", inv.id))[1]  # the investor
    # The investor may add proof of their own part.
    assert nana.post(_url("Investment", inv.id), {"file": _pdf(), "title": "My transfer", "kind": "proof_of_purchase"},
                     format="multipart").status_code == 201
    # A 12-year-old member of the fund sees neither the list nor the document.
    abena = _client("abena", family_group)
    assert _ids(abena, _url("Investment", inv.id))[0] in (403, 404)
    assert doc_id not in {d["id"] for d in abena.get("/api/v1/documents/").json()}


@pytest.mark.django_db
def test_a_personal_book_keeps_its_documents_to_its_owner(fund, family_group):
    p, _, _, _ = fund
    mine = fin.create_financial_entity(account=p["ama"], family_group=family_group, name="Ama personal", entity_type="person",
                                       owner_person=p["ama"].person)
    fin.grant_access(account=p["ama"], entity=mine, grantee=p["nana"], level="view")
    ama, nana = _client("ama", family_group), _client("nana", family_group)
    r = ama.post(_url("FinancialEntity", mine.id), {"file": _pdf(), "title": "Bank statement", "kind": "bank_statement"}, format="multipart")
    assert r.status_code == 201, r.content
    doc = Document.objects.get(id=r.json()["document"]["id"])
    assert doc.owner_type == "personal" and doc.owner_person_id == p["ama"].person_id
    # Someone the book is shared with sees the book, not its owner's documents, and can't add any.
    assert str(doc.id) not in _ids(nana, _url("FinancialEntity", mine.id))[1]
    with pytest.raises(PermissionDeniedError):
        links.attach_upload(account=p["nana"], family_group=family_group, record_type="FinancialEntity", record_id=str(mine.id),
                            upload=_pdf(), title="x", kind="other")


@pytest.mark.django_db
def test_whoever_asked_for_money_can_attach_the_invoice(fund, family_group):
    p, e, _, _ = fund
    req = fin.request_money(actor=p["nana"], entity=e, amount="200", description="School fees")
    nana = _client("nana", family_group)
    r = nana.post(_url("PaymentRequest", req.id), {"file": _pdf("invoice.pdf"), "title": "School invoice", "kind": "invoice"},
                  format="multipart")
    assert r.status_code == 201, r.content
    # The keeper sees it on the request.
    assert r.json()["document"]["id"] in _ids(_client("kofi", family_group), _url("PaymentRequest", req.id))[1]


@pytest.mark.django_db
def test_a_child_never_sees_finance_documents_even_on_their_own_request(fund, family_group):
    p, e, _, _ = fund
    req = fin.request_money(actor=p["abena"], entity=e, amount="50", description="Books")  # abena is 12
    kofi = _client("kofi", family_group)
    r = kofi.post(_url("PaymentRequest", req.id), {"file": _pdf(), "title": "Proof", "kind": "proof_of_payment"}, format="multipart")
    assert r.status_code == 201, r.content
    abena = _client("abena", family_group)
    assert _ids(abena, _url("PaymentRequest", req.id))[0] in (403, 404)
    assert r.json()["document"]["id"] not in {d["id"] for d in abena.get("/api/v1/documents/").json()}
    assert abena.post(_url("PaymentRequest", req.id), {"file": _pdf(), "title": "x", "kind": "other"}, format="multipart").status_code in (403, 404)


@pytest.mark.django_db
def test_a_personal_book_takes_only_its_owners_own_documents(fund, family_group):
    from apps.departments.documents.services import upload_document

    p, _, _, _ = fund
    mine = fin.create_financial_entity(account=p["ama"], family_group=family_group, name="Ama personal", entity_type="person",
                                       owner_person=p["ama"].person)
    family_doc = upload_document(account=p["ama"], family_group=family_group, upload=_pdf(), title="Reunion minutes", owner_type="family")
    with pytest.raises(PermissionDeniedError):
        links.attach_existing(account=p["ama"], family_group=family_group, record_type="FinancialEntity", record_id=str(mine.id),
                              document_id=str(family_doc.id), kind="minutes")
    own = upload_document(account=p["ama"], family_group=family_group, upload=_pdf(), title="My statement", owner_type="personal")
    links.attach_existing(account=p["ama"], family_group=family_group, record_type="FinancialEntity", record_id=str(mine.id),
                          document_id=str(own.id), kind="bank_statement")
