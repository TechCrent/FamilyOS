"""Documents on a business: registration, licences, contracts, ownership evidence, tax and accounts. The business's own documents module decides: reading
it sees them, editing it adds them; owners and administrators remove them. The family's documents
officer (D11 collective viewing) sees them with the registry basics. Confidential ones never reach
anyone through the link."""

import uuid

from apps.departments.documents.links import Attachable, Kind, register_attachable
from apps.departments.documents.models import Document
from apps.departments.documents.record_photo_rules import PLACE_PHOTOS

from .models import Business

CATEGORY = "business-commercial"


def _load(family_group, record_id):
    try:
        uuid.UUID(str(record_id))
    except (ValueError, TypeError):
        return None
    return Business.objects.filter(id=record_id, family_group=family_group, is_archived=False).first()


def _acts(account, business):
    from .services import actions_for

    return actions_for(account, business)


def _can_see(*, account, family_group, record_ids):
    from apps.departments.documents.services import PERM_VIEW_COLLECTIVE
    from apps.platform.authz.services import has_permission

    from .services import _who, actions_for

    ids = []
    for i in record_ids:
        try:
            uuid.UUID(str(i))
            ids.append(i)
        except (ValueError, TypeError):
            continue
    who = _who(account, family_group)
    officer = has_permission(account=account, family_group=family_group, permission_code=PERM_VIEW_COLLECTIVE)
    out = []
    for b in Business.objects.filter(id__in=ids, family_group=family_group, is_archived=False):
        acts = actions_for(account, b, who)
        if "read:documents" in acts or (officer and "basic" in acts):
            out.append(str(b.id))
    return out


register_attachable(Attachable(
    record_type="Business",
    area="Business",
    kinds=[
        Kind("registration", "Registration certificate", CATEGORY),
        Kind("licence", "Licence or permit", CATEGORY),
        Kind("contract", "Contract", "contracts-agreements"),
        Kind("ownership", "Ownership or share evidence", "legal"),
        Kind("tax", "Tax document", "finance-accounting"),
        Kind("accounts", "Financial statements", "finance-accounting"),
        Kind("minutes", "Minutes", "meetings-minutes"),
        Kind("insurance", "Insurance", "insurance"),
        Kind("photo", "Photo", "photographs-media"),
        Kind("other", "Other", "other"),
    ],
    photo_limit=PLACE_PHOTOS,
    load=_load,
    label=lambda b: b.name,
    owner=lambda b: (Document.OwnerType.BUSINESS, None, str(b.id)),
    can_add=lambda account, b: "edit:documents" in _acts(account, b),
    can_remove=lambda account, b: bool(_acts(account, b) & {"edit:documents", "manage"}),
    can_see=_can_see,
    all_ids=lambda fg: [str(i) for i in Business.objects.filter(family_group=fg, is_archived=False).values_list("id", flat=True)],
))
