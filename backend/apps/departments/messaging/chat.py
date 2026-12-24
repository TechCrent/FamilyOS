"""The everyday chat features: pinning and archiving your chats, searching
all of them, forwarding, live updates and "typing…". Only members ever see anything in a conversation."""

from __future__ import annotations

from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import Conversation, ConversationMember, Message
from .services import _visible_messages, history_start, is_observer, my_conversations

TYPING_SECONDS = 6
MAX_FORWARD_TO = 10


def _real(member) -> ConversationMember:
    if member is None or is_observer(member):
        raise PermissionDeniedError("Only members can do that.")
    return member


# ---- your chat list ---------------------------------------------------------------------------------


def set_pinned(*, member, pinned: bool) -> ConversationMember:
    member = _real(member)
    member.pinned_at = timezone.now() if pinned else None
    member.save(update_fields=["pinned_at", "updated_at"])
    return member


def set_archived(*, member, archived: bool) -> ConversationMember:
    member = _real(member)
    member.archived_at = timezone.now() if archived else None
    member.save(update_fields=["archived_at", "updated_at"])
    return member


def unarchive_on_new_message(conversation, author_id) -> None:
    """A new message brings an archived chat back into everyone's list (as on WhatsApp)."""
    ConversationMember.objects.filter(conversation=conversation, archived_at__isnull=False).exclude(account_id=author_id).update(
        archived_at=None)


# ---- search everything --------------------------------------------------------------------------------


def search_everywhere(*, account, family_group, q: str, limit=40) -> list[tuple[Conversation, ConversationMember, Message]]:
    """Messages matching `q` in every conversation this person is a real member of, newest first.
    History rules apply per conversation: a new member doesn't find what came before they joined."""
    q = (q or "").strip()
    if len(q) < 2:
        raise ValidationPlatformError("Search for at least two characters.")
    mine = {str(c.id): (c, m) for c, m in my_conversations(account=account, family_group=family_group, include_archived=True)
            if not is_observer(m)}
    from apps.surfaces.console import manages_family

    if manages_family(account, family_group):
        from .services import _console_may_read, _observer

        for c in Conversation.objects.filter(family_group=family_group).exclude(id__in=[c.id for c, _ in mine.values()]):
            if _console_may_read(account, c):
                mine[str(c.id)] = (c, _observer(c, account))
    if not mine:
        return []
    where = Q()
    for c, m in mine.values():
        one = Q(conversation_id=c.id)
        start = history_start(m)
        if start is not None:
            one &= Q(created_at__gte=start)
        where |= one
    rows = (Message.objects.filter(where, body__icontains=q, retracted_at__isnull=True, moderated_at__isnull=True)
            .select_related("author").order_by("-created_at")[:limit])
    return [(*mine[str(r.conversation_id)], r) for r in rows]


# ---- forwarding ----------------------------------------------------------------------------------------


def forward(*, account, family_group, message: Message, source_member, target_ids) -> dict:
    """Copy a message into other chats of this person's, marked "Forwarded". Attached documents go along
    only to chats where every member can already open them; otherwise they're left out and the person
    is told, so forwarding never opens a document to someone who couldn't see it."""
    from . import features
    from .services import get_conversation

    _real(source_member)
    if message.hidden or message.kind not in (Message.Kind.TEXT, Message.Kind.ANNOUNCEMENT):
        raise ValidationPlatformError("That message can't be forwarded.")
    targets = [str(t) for t in (target_ids or [])][:MAX_FORWARD_TO]
    if not targets:
        raise ValidationPlatformError("Choose where to forward it.")
    from apps.departments.documents.services import visible_documents

    doc_ids = [str(a.document_id) for a in message.attachments.all()]
    sent, left_out, not_sent = [], [], []
    for target_id in targets:
        conv, member = get_conversation(account=account, conversation_id=target_id, family_group=family_group, write="post")
        _real(member)
        docs = list(doc_ids)
        if docs:
            for r in [m.account for m in conv.members.filter(left_at__isnull=True).select_related("account", "account__person")]:
                theirs = {str(d.id) for d in visible_documents(account=r, family_group=conv.family_group)}
                docs = [d for d in docs if d in theirs]
        left_out.extend(d for d in doc_ids if d not in docs)
        if not (message.body or "").strip() and not docs:
            not_sent.append(str(conv.id))  # nothing would be left to send there
            continue
        with transaction.atomic():
            copy = features.post_message(account=account, conversation=conv, member=member, body=message.body, document_ids=docs)
            copy.forwarded = True
            copy.save(update_fields=["forwarded", "updated_at"])
        sent.append(str(conv.id))
    record_audit(department="D10", action="message.forwarded", summary=f"Message forwarded to {len(sent)} chat(s).",
                 actor=account, family_group=family_group, object_type="Message", object_id=str(message.id))
    return {"sent_to": sent, "not_sent": not_sent, "documents_left_out": sorted(set(left_out))}


# ---- typing and live updates ---------------------------------------------------------------------------


def _typing_key(conversation_id, username) -> str:
    return f"typing:{conversation_id}:{username}"


def mark_typing(*, account, conversation, member) -> None:
    """Kept a few seconds in the cache only; nothing about typing is stored. The value is when this
    person started, so typers keep their order while they go on typing."""
    _real(member)
    key = _typing_key(conversation.id, account.username)
    cache.set(key, cache.get(key) or timezone.now().timestamp(), TYPING_SECONDS)


def stop_typing(conversation, account) -> None:
    cache.delete(_typing_key(conversation.id, account.username))


def who_is_typing(*, account, conversation) -> list[str]:
    """The other current members typing now, in the order they started."""
    names = list(conversation.members.filter(left_at__isnull=True).exclude(account=account)
                 .values_list("account__username", flat=True))
    if not names:
        return []
    found = cache.get_many([_typing_key(conversation.id, u) for u in names])
    started = {u: found[_typing_key(conversation.id, u)] for u in names if _typing_key(conversation.id, u) in found}
    return sorted(started, key=lambda u: started[u])


def read_info(conversation, account, messages) -> dict:
    """For each of `account`'s own messages among `messages`: who has read it, and whether everyone who
    could see it has. One look at the members for all of them. Only members who could see a message
    count (a later joiner doesn't, when history is hidden). "sent" until someone reads it (§5.3)."""
    mine = [m for m in messages if m.author_id == account.id]
    if not mine:
        return {}
    others = list(conversation.members.filter(left_at__isnull=True).exclude(account=account).select_related("account"))
    out = {}
    for m in mine:
        could = [o for o in others if o.sees_history_from is None or o.sees_history_from <= m.created_at]
        readers = [o.account.username for o in could if o.last_read_at and o.last_read_at >= m.created_at]
        out[m.id] = {"status": "read" if readers else "sent", "read_by": readers,
                     "read_by_all": bool(could) and len(readers) >= len(could)}
    return out


def read_states(*, account, conversation, limit=30) -> list[dict]:
    """Who has read each of your recent messages, so the ticks turn within seconds. Only members' usernames, only to members."""
    mine = list(conversation.messages.filter(author=account).order_by("-created_at")[:limit])
    info = read_info(conversation, account, mine)
    return [{"id": str(m.id), **info[m.id]} for m in mine]


def changes_since(*, conversation, member, after) -> list[Message]:
    """New messages, and earlier ones changed since `after`: edited, deleted, moderated, reacted to,
    pinned, voted on or acknowledged (each of those marks the message changed)."""
    return list(
        _visible_messages(conversation, member)
        .filter(Q(created_at__gt=after) | Q(updated_at__gt=after))
        .select_related("author").order_by("created_at")[:200]
    )
