"""D04 contact visibility: personal contacts to their owner only; family
contacts to members of that family (same rule as the D04 API)."""

from apps.platform.authz.record_visibility import register, valid_uuids

from .services import visible_contact_records


@register("ContactRecord")
def visible_contacts(*, account, family_group, object_ids):
    return visible_contact_records(account=account, family_group=family_group).filter(
        id__in=valid_uuids(object_ids)
    ).values_list("id", flat=True)
