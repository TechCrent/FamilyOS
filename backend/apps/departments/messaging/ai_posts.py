"""FamilyAI's own messages in a chat. They have no author: the person who called FamilyAI is kept in
`ai_asked_by`, and the cards and event draft it made are linked from the message."""

from __future__ import annotations

from .models import Message


def post(conversation, *, asked_by, body: str, cards=(), draft=None) -> Message:
    from .chat import unarchive_on_new_message
    from .features import _notify_members
    from .services import MAX_MESSAGE_CHARS

    msg = Message.objects.create(conversation=conversation, author=None, kind=Message.Kind.AI,
                                 body=(body or "").strip()[:MAX_MESSAGE_CHARS], ai_asked_by=asked_by,
                                 ai_cards=[str(c) for c in cards], ai_draft_id=draft.id if draft else None)
    conversation.last_message_at = msg.created_at
    conversation.save(update_fields=["last_message_at", "updated_at"])
    unarchive_on_new_message(conversation, None)
    where = conversation.title or "a one-to-one conversation"
    _notify_members(conversation, asked_by, f"FamilyAI replied in {where}", metadata={"message_id": str(msg.id)},
                    says="Replied", sender_name="FamilyAI")
    return msg
