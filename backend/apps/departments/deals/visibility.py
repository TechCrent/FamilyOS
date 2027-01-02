"""Who may know a deal exists (ADR 0001). The same rule serves lists, search, notices, pins and the audit log's sealing:
the one in access.py. A private deal is the owner's and its family partners' only; the console is never one of them."""

from apps.platform.authz.record_visibility import register, valid_uuids

from . import access
from .models import Deal


@register("Deal")
def visible_deals(*, account, family_group, object_ids):
    rows = Deal.objects.filter(id__in=valid_uuids(object_ids), family_group=family_group, is_archived=False).select_related("owner_person", "entity")
    return [d.id for d in rows if access.can_see(account, d)]
