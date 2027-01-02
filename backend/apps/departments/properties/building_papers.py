"""Photos and papers of building work: whoever sees the work sees them, and quotes and receipts only with its money.

They belong to the property, so a private property's stay its owner's, and the documents officer never reaches them."""

from __future__ import annotations

from apps.departments.documents.links import Attachable, Kind, register_attachable
from apps.departments.documents.models import Document, DocumentLink
from apps.departments.documents.record_photo_rules import PLACE_PHOTOS

from . import building
from . import services as svc
from .models_building import BuildProject

RECORD = "BuildProject"
WITH_AMOUNTS = {"quote", "receipt"}  # these say what the work costs


def _projects(family_group, ids) -> list:
    return list(BuildProject.objects.filter(id__in=[i for i in ids if svc._uuid(i)], property__family_group=family_group, property__is_archived=False)
                .select_related("property"))


def _load(family_group, record_id):
    return next(iter(_projects(family_group, [record_id])), None)


def _can_see(*, account, family_group, record_ids):
    return [str(p.id) for p in _projects(family_group, record_ids) if building.rights(account, p.property, p).see]


def _documents_seen(*, account, family_group, pairs):
    kinds = {(d, r): k for d, r, k in DocumentLink.objects.filter(
        family_group=family_group, record_type=RECORD, document_id__in=[d for d, _ in pairs]).values_list("document_id", "record_id", "kind")}
    rights = {str(p.id): building.rights(account, p.property, p) for p in _projects(family_group, {r for _, r in pairs})}
    return {d for d, r in pairs if (mine := rights.get(str(r))) and mine.see and (mine.plan or kinds.get((d, r)) not in WITH_AMOUNTS)}


def _can_add(account, project) -> bool:
    return building.rights(account, project.property, project).edit


register_attachable(Attachable(
    record_type=RECORD, area="Property",
    kinds=[Kind("photo", "Photo", "photographs-media"), Kind("plan", "Plan or drawing", "property-land"),
           Kind("permit", "Building permit or approval", "property-land"), Kind("quote", "Quote", "finance-accounting"),
           Kind("receipt", "Receipt or invoice", "finance-accounting"), Kind("other", "Other", "other")],
    load=_load, label=lambda p: f"{p.property.name}: {p.name}", owner=lambda p: (Document.OwnerType.PROPERTY, None, str(p.property_id)),
    can_add=_can_add, can_remove=_can_add, can_see=_can_see, documents_seen=_documents_seen, private_to_record=True, photo_limit=PLACE_PHOTOS,
    all_ids=lambda fg: [str(i) for i in BuildProject.objects.filter(property__family_group=fg, property__is_archived=False).values_list("id", flat=True)],
))
