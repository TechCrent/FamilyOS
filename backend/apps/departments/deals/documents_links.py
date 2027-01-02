"""Documents on a deal: contracts, proof of what a partner agreed to, receipts and the closing statement. Private to the deal:
only the people who may see it open them. A private deal's documents are its owner's own; a family deal's are the family's."""

import uuid

from apps.departments.documents.links import Attachable, Kind, register_attachable
from apps.departments.documents.models import Document
from apps.platform.common.exceptions import PermissionDeniedError

from . import access
from .models import Deal


def _load(family_group, record_id):
    try:
        uuid.UUID(str(record_id))
    except (ValueError, TypeError):
        return None
    return Deal.objects.filter(id=record_id, family_group=family_group, is_archived=False).first()


def _can_see(*, account, family_group, record_ids):
    out = []
    for d in Deal.objects.filter(id__in=[i for i in record_ids if _load(family_group, i)], family_group=family_group, is_archived=False):
        if "amounts" in access.acts_of(account, d):
            out.append(str(d.id))
    return out


def _can_add(account, deal) -> bool:
    return bool({"run", "owner"} & access.acts_of(account, deal))


def _owner_for(deal, account):
    if access.is_private(deal):
        if "owner" not in access.acts_of(account, deal):
            raise PermissionDeniedError("Only the owner adds documents to a private deal.")
        return Document.OwnerType.PERSONAL, deal.owner_person, ""
    return Document.OwnerType.FAMILY, None, ""


register_attachable(Attachable(
    record_type="Deal", area="Business",
    kinds=[Kind("contract", "Agreement or contract", "contracts-agreements"), Kind("proof", "Proof of what a partner agreed", "legal"),
           Kind("receipt", "Receipt or invoice", "finance-accounting"), Kind("statement", "Closing statement", "finance-accounting"),
           Kind("other", "Other", "other")],
    load=_load, label=lambda d: d.name, owner=lambda d: (Document.OwnerType.FAMILY, None, ""), owner_for=_owner_for,
    can_add=_can_add, can_remove=_can_add, can_see=_can_see, private_to_record=True,
    all_ids=lambda fg: [str(i) for i in Deal.objects.filter(family_group=fg, is_archived=False).values_list("id", flat=True)],
))
