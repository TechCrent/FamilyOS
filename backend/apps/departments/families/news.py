"""Family news: something everyone should know about reaches everyone, in the app and as a phone
notice. Whoever did it isn't told, but something done in the console does reach that same person's own phone."""

from __future__ import annotations

from apps.platform.authz.record_visibility import register


# Family-wide news is about the family itself, so every member may read it; a rule per kind keeps the inbox from
# hiding its words (record_visibility fails closed for kinds it doesn't know).
@register("FamilyNews", "FamilyTree")
def visible_family_news(*, account, family_group, object_ids):
    return [i for i in object_ids if str(i) == str(family_group.id)]


def tell_family(fg, actor, title: str, body: str = "", *, department: str = "D02", source_type: str = "", source_id="",
                preview: str = "Family news", skip=(), only_if=None) -> set:
    """Tell every active family member with an account, except `actor`'s own account and the account ids in `skip`.
    `only_if(account)` leaves out anyone who may not open the record. Returns the account ids told."""
    from apps.platform.notifications.models import Notification
    from apps.platform.notifications.services import create_notification

    from .life_status import _family_accounts

    told = set()
    for account in _family_accounts(fg):
        if account.id == getattr(actor, "id", None) or account.id in skip or (only_if is not None and not only_if(account)):
            continue
        create_notification(recipient=account, department=department, family_group=fg, title=title[:255], body=body,
                            locked_preview=preview, source_object_type=source_type,
                            source_object_id=str(source_id) if source_id else "", tag=Notification.Tag.FAMILY, dedupe=True,
                            metadata={"family_news": True})
        told.add(account.id)
    return told


def by(actor) -> str:
    """Who did it, as the family knows them."""
    if getattr(actor, "is_console_holder", False):
        return "the family office"
    return actor.person.display_name if getattr(actor, "person_id", None) else actor.username
