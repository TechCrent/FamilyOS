"""D03 relationship visibility for search, activity and notifications: the
same ownership rules as the D03 API. Sensitive records are never registered,
so they never surface through search or activity."""

from apps.platform.authz.record_visibility import register, valid_uuids

from .services import visible_relationships


@register("SocialRelationship")
def visible_social_relationships(*, account, family_group, object_ids):
    return visible_relationships(account=account, family_group=family_group).filter(
        id__in=valid_uuids(object_ids)
    ).values_list("id", flat=True)
