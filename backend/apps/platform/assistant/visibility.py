"""Pages an answer was drawn from (tools/pages.py): shown only while the person can still open them."""

from apps.platform.authz.record_visibility import register


@register("AssistantPage")
def visible_pages(*, account, family_group, object_ids):
    from .tools.pages import still_opens

    return [i for i in object_ids if still_opens(account=account, family_group=family_group, page_id=str(i))]
