"""D11 document visibility, used by search, activity and notifications."""

from apps.platform.authz.audience import register_audience
from apps.platform.authz.record_visibility import register, valid_uuids
from apps.platform.common.exceptions import PermissionDeniedError

from .services import visible_documents


@register("Document")
def visible_document_ids(*, account, family_group, object_ids):
    wanted = set(valid_uuids(object_ids))
    return [
        str(d.id)
        for d in visible_documents(account=account, family_group=family_group)
        if str(d.id) in wanted
    ]


def _why(doc, who, family_group) -> str:
    """The plainest reason this person sees the document, strongest first."""
    from django.utils import timezone

    from apps.platform.authz.services import has_permission

    from .models import Document, DocumentShare
    from .services import PERM_VIEW_COLLECTIVE, _delegators

    if doc.owner_type == Document.OwnerType.PERSONAL and doc.owner_person_id == who.person_id:
        return "Owner"
    if doc.custodian_id == who.id:
        return "Looks after it"
    if doc.uploaded_by_id == who.id:
        return "Added it"
    now = timezone.now()
    for s in doc.shares.all():
        if s.account_id == who.id and (s.expires_at is None or s.expires_at > now):
            edit = " to edit" if s.access == DocumentShare.Access.EDIT else ""
            until = f" until {timezone.localtime(s.expires_at):%d/%m/%Y}" if s.expires_at else ""
            return f"Shared with them{edit}{until}"
    if doc.owner_type == Document.OwnerType.PERSONAL and doc.owner_person_id in _delegators(who, family_group, "view"):
        return "Acts for the owner"
    if doc.owner_type != Document.OwnerType.PERSONAL and has_permission(
            account=who, family_group=family_group, permission_code=PERM_VIEW_COLLECTIVE):
        return "Sees family documents"
    if getattr(who, "is_console_holder", False):
        return "Family console"
    from apps.platform.authz.record_visibility import can_view_record

    if any(can_view_record(account=who, family_group=family_group, object_type=link.record_type, object_id=link.record_id)
           for link in doc.links.all()):
        return "Through a record it's attached to"
    return "Has access"


@register_audience("Document")
def document_audience(*, account, family_group, object_id):
    from apps.platform.authz.audience import family_accounts

    from .services import can_manage_sharing, can_view, get_document

    doc = get_document(account=account, document_id=object_id, family_group=family_group)
    from django.db.models import prefetch_related_objects

    prefetch_related_objects([doc], "shares", "links")
    if not can_manage_sharing(account=account, document=doc):
        raise PermissionDeniedError("Not found.")
    return [(who, _why(doc, who, family_group)) for who in family_accounts(family_group)
            if can_view(account=who, document=doc)]
