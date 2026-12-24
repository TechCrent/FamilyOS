"""Documents on people, welfare cases and tasks."""

import uuid

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.departments.documents.models import Document
from apps.departments.tasks.models import Task
from apps.departments.tasks.services import create_task
from apps.departments.welfare import services as wf
from apps.departments.welfare.tests.test_welfare import _cat, _client, _grant, _member


def _pdf(name="file.pdf"):
    return SimpleUploadedFile(name, b"%PDF-1.4 " + uuid.uuid4().hex.encode(), content_type="application/pdf")


def _ids(client, url):
    r = client.get(url)
    return r.status_code, ([row["document"]["id"] for row in r.json()["documents"]] if r.status_code == 200 else [])


@pytest.mark.django_db
def test_a_persons_documents_are_their_own(family_group):
    ama, _ = _member("ama", family_group), _member("kofi", family_group)
    url = f"/api/v1/documents/records/Person/{ama.person_id}/"
    r = _client("ama", family_group).post(url, {"file": _pdf("passport.pdf"), "title": "Passport", "kind": "passport"}, format="multipart")
    assert r.status_code == 201, r.content
    doc = Document.objects.get(id=r.json()["document"]["id"])
    assert doc.owner_type == "personal" and doc.owner_person_id == ama.person_id
    kofi = _client("kofi", family_group)
    status, ids = _ids(kofi, url)
    assert status == 200 and ids == [] and kofi.get(url).json()["can_add"] is False
    assert kofi.post(url, {"file": _pdf(), "title": "x", "kind": "other"}, format="multipart").status_code == 403


@pytest.mark.django_db
def test_welfare_documents_stay_with_the_case_not_the_documents_officer(family_group):
    ama, officer, clerk = _member("ama", family_group), _member("officer", family_group), _member("clerk", family_group)
    _grant(officer, family_group, wf.PERM_OFFICER)
    _grant(clerk, family_group, "d11.documents.view_collective")
    case = wf.create_case(account=ama, family_group=family_group, category_id=_cat(), summary="Hospital bills",
                          beneficiary_person=ama.person)
    wf.assign_owner(account=officer, case=case, owner=officer)
    url = f"/api/v1/documents/records/WelfareCase/{case.id}/"
    r = _client("officer", family_group).post(url, {"file": _pdf("report.pdf"), "title": "Medical report", "kind": "medical_report"},
                                              format="multipart")
    assert r.status_code == 201, r.content
    doc_id = r.json()["document"]["id"]
    assert doc_id in _ids(_client("officer", family_group), url)[1]
    # The documents officer sees family documents in general, but not a welfare case's.
    assert doc_id not in {d["id"] for d in _client("clerk", family_group).get("/api/v1/documents/").json()}
    assert _client("clerk", family_group).get(url).status_code == 403


@pytest.mark.django_db
def test_task_documents_follow_the_task(family_group):
    ama, kofi, _ = _member("ama", family_group), _member("kofi", family_group), _member("esi", family_group)
    _grant(ama, family_group, "d09.tasks.manage_collective")  # publishes and assigns family tasks
    shared = create_task(account=ama, family_group=family_group, title="Fix the gate", owner_type=Task.OwnerType.FAMILY, assignee=kofi)
    private = create_task(account=ama, family_group=family_group, title="Ama's errand")
    r = _client("kofi", family_group).post(f"/api/v1/documents/records/Task/{shared.id}/",
                                           {"file": _pdf("quote.pdf"), "title": "Welder's quote", "kind": "supporting"}, format="multipart")
    assert r.status_code == 201, r.content
    assert r.json()["document"]["id"] in _ids(_client("ama", family_group), f"/api/v1/documents/records/Task/{shared.id}/")[1]
    assert _client("kofi", family_group).get(f"/api/v1/documents/records/Task/{private.id}/").status_code == 403
