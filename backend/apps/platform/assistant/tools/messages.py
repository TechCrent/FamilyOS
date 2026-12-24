"""My messages: the person's OWN conversations only. Only conversations they are a current
member of: never the console's read-only observer view of other people's chats, never anyone else's. Messages come
through messaging's own `list_messages`, so a member who joined without earlier history sees only what they could
see in Messages. Retracted, moderated and expired messages are left out."""

from __future__ import annotations

from django.utils import timezone

from . import Row, respond

AREA = "Messages"
PER_CONVERSATION = 40


def my_messages(ctx, words: str = "", conversation: str = "") -> str:
    """Messages in conversations this person is a member of (never anyone else's).

    Args:
        words: Words to look for in messages, e.g. "Saturday". Leave empty for the latest messages.
        conversation: Words from the conversation's name or a member's name, to look in one conversation only.
    """
    from apps.departments.messaging.models import ConversationMember, Message
    from apps.departments.messaging.services import list_messages

    from ..services import terms_of

    deps = ctx.deps
    members = (ConversationMember.objects.filter(account=deps.account, left_at__isnull=True,
                                                 conversation__family_group=deps.family_group)
               .select_related("conversation").order_by("-conversation__last_message_at")[:50])
    terms = terms_of(words or "")
    want = [w for w in (conversation or "").lower().split() if len(w) > 2]
    now = timezone.now()
    rows = []
    for member in members:
        conv = member.conversation
        name = conv.title or "Direct conversation"
        page = list_messages(account=deps.account, conversation=conv, member=member, limit=PER_CONVERSATION)
        people = {getattr(getattr(m.author, "person", None), "display_name", "") or getattr(m.author, "username", "")
                  for m in page if m.author_id}
        if want and not any(w in f"{name} {' '.join(people)}".lower() for w in want):
            continue
        for m in page:
            if m.kind != Message.Kind.TEXT or m.retracted_at or m.moderated_at or (m.expires_at and m.expires_at < now):
                continue
            if terms and not any(t in (m.body or "").lower() for t in terms):
                continue
            who = "you" if m.author_id == deps.account.id else (
                getattr(getattr(m.author, "person", None), "display_name", "") or getattr(m.author, "username", "someone"))
            at = timezone.localtime(m.created_at)
            rows.append((m.created_at, Row(type="Conversation", id=str(conv.id), title=name,
                                           text=f"[{name}] {at:%d %b %H:%M} {who}: {m.body[:500]}")))
    rows.sort(key=lambda x: x[0], reverse=True)
    return respond(ctx, tool="my_messages", area=AREA, rows=[r for _, r in rows],
                   empty="No messages in this person's own conversations match that.")
