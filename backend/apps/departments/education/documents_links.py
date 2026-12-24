"""Documents on an enrolment: results, report cards, certificates, admission letters, fee receipts. They are the learner's own personal documents, so a
link never opens them to anyone: the learner, whoever added them, and anyone acting for the learner in
Documents see them. The learner, or someone acting for them in Education with edit rights, adds them.
Known and accepted for now: a guardian keeps seeing what they uploaded after the child turns 18 (D11's
uploader rule), as with any upload made on someone's behalf."""

import uuid

from apps.departments.documents.links import Attachable, Kind, register_attachable
from apps.departments.documents.models import Document

from .models import Enrolment

CATEGORY = "education-qualifications"


def _load(family_group, record_id):
    try:
        uuid.UUID(str(record_id))
    except (ValueError, TypeError):
        return None
    return Enrolment.objects.filter(id=record_id, family_group=family_group).select_related("person", "institution").first()


def _can_add(account, enrolment) -> bool:
    from .services import view_of

    return view_of(account=account, person=enrolment.person, family_group=enrolment.family_group).edit


def _can_see(*, account, family_group, record_ids):
    """Only the learner and those acting for them (full view): D16 keeps documents to them (rule:
    notes, funding references and documents are the person's and their delegates' only)."""
    from .services import view_of

    out = []
    for e in Enrolment.objects.filter(family_group=family_group, id__in=[i for i in record_ids if _is_uuid(i)]).select_related("person"):
        if view_of(account=account, person=e.person, family_group=family_group).full:
            out.append(str(e.id))
    return out


def _is_uuid(value) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except (ValueError, TypeError):
        return False


def _label(e) -> str:
    return " · ".join(x for x in (e.institution.name if e.institution_id else "", e.programme_name or "") if x) or "Enrolment"


register_attachable(Attachable(
    record_type="Enrolment",
    area="Education",
    kinds=[
        Kind("results", "School results or transcript", CATEGORY),
        Kind("report_card", "Report card", CATEGORY),
        Kind("certificate", "Certificate or diploma", CATEGORY),
        Kind("admission", "Admission letter", CATEGORY),
        Kind("fees", "Fee receipt or bill", "finance-accounting"),
        Kind("student_id", "Student ID", "personal-identification"),
        Kind("other", "Other", "other"),
    ],
    load=_load,
    label=_label,
    owner=lambda e: (Document.OwnerType.PERSONAL, e.person, ""),
    can_add=_can_add,
    can_see=_can_see,
    # Only the learner's own personal documents: anything else would open to the enrolment's viewers.
    can_attach_existing=lambda account, e, doc: doc.owner_type == Document.OwnerType.PERSONAL and doc.owner_person_id == e.person_id,
    vouches_owner=True,
))
