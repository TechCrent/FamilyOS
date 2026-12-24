"""Files reached through a chat.

Family members open chat files through Documents, which follows each file's message. Family Circle
people have no place in Documents, so for them a file opens only here: through a message they can see,
in a chat they're in, while their messages are on. Nothing else in Documents ever opens to them."""

from __future__ import annotations

from apps.departments.documents.models import Document, DocumentLink


def opens_through_chat(account, conversation, document_ids) -> dict[str, Document]:
    """Of these documents, the ones `account` may open through this chat, by id."""
    from apps.departments.documents.area_links import _chat_files_seen

    ids = {str(d) for d in document_ids if d}
    if not ids:
        return {}
    seen = {str(d) for d in _chat_files_seen(account=account, family_group=conversation.family_group,
                                              pairs=[(d, conversation.id) for d in ids])}
    if not seen:
        return {}
    docs = (Document.objects.filter(id__in=seen, family_group=conversation.family_group)
            .exclude(status=Document.Status.DISPOSED).select_related("file"))
    return {str(d.id): d for d in docs}


def own_upload_for(account, conversation, document_id) -> bool:
    """A file this person uploaded into this chat, not yet sent: theirs to attach to a message."""
    import uuid

    try:
        uuid.UUID(str(document_id))
    except ValueError:
        return False
    return DocumentLink.objects.filter(record_type="Conversation", record_id=str(conversation.id), document_id=document_id,
                                       document__uploaded_by=account).exists()
