"""Documents on a property: titles and deeds, plans, permits, valuations, insurance, leases. D05 decides who may add and see them; D11 keeps them."""

from apps.departments.documents.links import Attachable, Kind, register_attachable
from apps.departments.documents.models import Document

from apps.departments.documents.record_photo_rules import PLACE_PHOTOS

from . import privacy as pv
from .models import Property

# Seeing a property's documents takes more than its basic details (which every member may see of a
# family property): full view, or the right to manage its documents.
SEES_DOCUMENTS = {"view", "documents"}

KINDS = [
    Kind("title_deed", "Title or deed", "property-land"),
    Kind("site_plan", "Site plan or survey", "property-land"),
    Kind("permit", "Building permit or approval", "property-land"),
    Kind("valuation", "Valuation report", "property-land"),
    Kind("insurance", "Insurance", "insurance"),
    Kind("lease", "Lease or tenancy agreement", "contracts-agreements"),
    Kind("ownership_evidence", "Proof of ownership or interest", "legal"),
    Kind("receipt", "Receipt or bill", "finance-accounting"),
    Kind("photo", "Photo", "photographs-media"),
    Kind("other", "Other", "other"),
]


def kind_for(doc_type: str) -> str:
    """The kind for a free-text document type from the older property links."""
    t = (doc_type or "").lower()
    for words, kind in (
        (("title", "deed", "indenture"), "title_deed"),
        (("plan", "survey"), "site_plan"),
        (("permit", "approval"), "permit"),
        (("valuation",), "valuation"),
        (("insur",), "insurance"),
        (("lease", "tenan", "rent"), "lease"),
        (("receipt", "bill", "invoice"), "receipt"),
        (("photo", "picture", "image"), "photo"),
        (("evidence", "proof", "ownership"), "ownership_evidence"),
    ):
        if any(w in t for w in words):
            return kind
    return "other"


def _load(family_group, record_id):
    from .services import _uuid

    if not _uuid(record_id):
        return None
    return Property.objects.filter(id=record_id, family_group=family_group, is_archived=False).first()


def _can_add(account, prop) -> bool:
    from .services import actions_for

    return "documents" in actions_for(account, prop)


def _can_see(*, account, family_group, record_ids):
    """Full view or the documents right; or, for the family's documents officer (D11's collective
    viewing permission), the basic details. Confidential documents are never reached this way."""
    from apps.departments.documents.services import PERM_VIEW_COLLECTIVE
    from apps.platform.authz.services import has_active_membership, has_permission

    from .services import _uuid, _who, actions_for

    if not has_active_membership(person=account.person, family_group=family_group):
        return []
    rows = Property.objects.filter(id__in=[i for i in record_ids if _uuid(i)], family_group=family_group, is_archived=False)
    who = _who(account, family_group)
    officer = has_permission(account=account, family_group=family_group, permission_code=PERM_VIEW_COLLECTIVE)

    def sees(p) -> bool:
        acts = actions_for(account, p, who)
        # Knowing a private property, or one part of any, is not being the officer for its papers.
        by_office = officer and "basic" in acts and not pv.is_private(p) and (p.ownership == Property.Ownership.COLLECTIVE or "parts" not in acts)
        return bool(acts & SEES_DOCUMENTS) or by_office

    return [str(p.id) for p in rows if sees(p)]


def _can_remove(account, prop) -> bool:
    """Anyone who can edit the property, or manage its documents."""
    from .services import actions_for

    return bool(actions_for(account, prop) & {"edit", "documents"})


def _all_ids(family_group):
    return [str(i) for i in Property.objects.filter(family_group=family_group, is_archived=False).values_list("id", flat=True)]


register_attachable(Attachable(
    record_type="Property",
    area="Property",
    kinds=KINDS,
    load=_load,
    label=lambda p: p.name,
    owner=lambda p: (Document.OwnerType.PROPERTY, None, str(p.id)),
    can_add=_can_add,
    can_see=_can_see,
    all_ids=_all_ids,
    can_remove=_can_remove,
    photo_limit=PLACE_PHOTOS,
))
