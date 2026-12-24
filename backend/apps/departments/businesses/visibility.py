"""D06 visibility for other departments: the same rules as the D06 API.
A business shows at least its registry basics; a legal entity shows if a
business it belongs to does."""

from apps.platform.authz.record_visibility import register, valid_uuids

from .models import Business, LegalEntity


@register("Business")
def visible_businesses(*, account, family_group, object_ids):
    from .services import _who, actions_for

    who = _who(account, family_group)
    rows = Business.objects.filter(id__in=valid_uuids(object_ids), family_group=family_group, is_archived=False)
    return [b.id for b in rows if "basic" in actions_for(account, b, who)]


@register("LegalEntity")
def visible_legal_entities(*, account, family_group, object_ids):
    from .services import _who, actions_for

    who = _who(account, family_group)
    out = []
    for e in LegalEntity.objects.filter(id__in=valid_uuids(object_ids), family_group=family_group, is_archived=False).select_related("business"):
        if e.created_by_id == account.id or (e.business is not None and "basic" in actions_for(account, e.business, who)):
            out.append(e.id)
    return out
