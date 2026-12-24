from __future__ import annotations

from apps.platform.authz.record_visibility import register


@register("AppUpdate")
def visible_app_updates(*, account, family_group, object_ids):
    """An update notice is about the app the person uses; its id is the app's name."""
    mine = {"circle"} if getattr(account, "realm", "family") == "outside" else {"family", "familyai"}
    return [i for i in object_ids if str(i) in mine]
