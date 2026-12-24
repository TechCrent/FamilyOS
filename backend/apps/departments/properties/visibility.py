"""D05 property visibility for other departments: the same per-property
access the D05 API uses (basic details at least)."""

from apps.platform.authz.record_visibility import register, valid_uuids

from .models import Property


@register("Property")
def visible_properties(*, account, family_group, object_ids):
    from .services import _who, actions_for

    rows = Property.objects.filter(id__in=valid_uuids(object_ids), family_group=family_group, is_archived=False)
    who = _who(account, family_group)
    return [p.id for p in rows if "basic" in actions_for(account, p, who)]
