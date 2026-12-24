"""D10 conversation visibility: current members only, used by notifications."""

from apps.platform.authz.record_visibility import register, valid_uuids

from .services import visible_conversation_ids


@register("Conversation")
def visible_conversations(*, account, family_group, object_ids):
    return visible_conversation_ids(
        account=account, family_group=family_group, object_ids=valid_uuids(object_ids)
    )
