"""Documents on an enrolment: the learner's own
results and certificates, added by the learner or by someone acting for them in Education, never
opened to anyone else by being attached."""

import datetime
import uuid

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.departments.documents.models import Document
from apps.departments.families.models import FamilyMembership
from apps.platform.authz.models import DelegatedAuthority, DelegatedAuthorityScope
from apps.platform.identity.models import Person, UserAccount

from .test_education import PASSWORD, _client, _enrol, efua, kofi, uni  # noqa: F401  (fixtures)
from apps.departments.education import services as ed


def _pdf(name="results.pdf"):
    return SimpleUploadedFile(name, b"%PDF-1.4 results " + uuid.uuid4().hex.encode(), content_type="application/pdf")


def _url(e):
    return f"/api/v1/documents/records/Enrolment/{e.id}/"


@pytest.mark.django_db
def test_the_learner_adds_results_and_they_stay_private(family_group, efua, kofi, uni):
    e = _enrol(efua, family_group, efua.person, uni, status="active")
    me = _client("efua", family_group)
    r = me.post(_url(e), {"file": _pdf(), "title": "Semester 1 results", "kind": "results"}, format="multipart")
    assert r.status_code == 201, r.content
    doc = Document.objects.get(id=r.json()["document"]["id"])
    assert doc.owner_type == "personal" and doc.owner_person_id == efua.person_id
    assert doc.category.code == "education-qualifications"
    # Kofi can't see the enrolment at all; once Efua shows him her current study, he sees the enrolment
    # but not her results.
    assert _client("kofi", family_group).get(_url(e)).status_code in (403, 404)
    ed.update_profile(account=efua, person=efua.person, family_group=family_group, changes={"family_visible_sections": ["current_study"]})
    # Seeing some sections isn't seeing the documents: those stay with the learner and their delegates.
    assert _client("kofi", family_group).get(_url(e)).status_code == 403


@pytest.mark.django_db
def test_a_parent_acting_for_a_child_adds_the_childs_report_card(family_group, kofi, uni):
    child = Person.objects.create(legal_name="Kwesi Darko", date_of_birth=timezone.localdate() - datetime.timedelta(days=12 * 366))
    UserAccount.objects.create_user(username="kwesi", password=PASSWORD, person=child)
    FamilyMembership.objects.create(family_group=family_group, person=child, status="active")
    d = DelegatedAuthority.objects.create(family_group=family_group, represented=child, representative=kofi.person,
                                          basis="parental_authority", status="approved", granted_by=kofi)
    DelegatedAuthorityScope.objects.create(delegation=d, department="D16", resource_type="EducationRecord", permitted_actions=["view", "edit"])
    e = _enrol(kofi, family_group, child, uni, status="active")
    r = _client("kofi", family_group).post(_url(e), {"file": _pdf("report.pdf"), "title": "Term 2 report", "kind": "report_card"},
                                           format="multipart")
    assert r.status_code == 201, r.content
    doc = Document.objects.get(id=r.json()["document"]["id"])
    assert doc.owner_person_id == child.id  # the child's own, added by the parent acting for them
    assert r.json()["document"]["id"] in [row["document"]["id"] for row in _client("kwesi", family_group).get(_url(e)).json()["documents"]]
