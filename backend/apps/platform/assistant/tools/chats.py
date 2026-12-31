"""The person's own past chats with FamilyAI, whichever of their phones they were on (ADR 0005 C72). They're the
same chats the History page lists: kept 30 days, and gone once deleted."""

from __future__ import annotations

import re

from django.utils import timezone

from . import LOCKED, Row, respond

MOST = 5
LOOK_IN = 100


def my_past_chats(ctx, words: str = "") -> str:
    """Look in this person's own earlier chats with you, from all their phones. Use it when they mention something
    from before ("what did you tell me about...", "last time"), or when an earlier answer would help with this one.
    An old answer may be out of date: say when it was from.

    Args:
        words: A few words to look for. Empty for the latest chats.
    """
    from .. import pending
    from ..models import AssistantConversation, AssistantMessage
    from ..services import present

    deps = ctx.deps
    wanted = re.findall(r"\w{3,}", str(words or "").lower())[:8]
    mine = AssistantConversation.objects.filter(account=deps.account, family_group=deps.family_group)
    if deps.conversation:
        mine = mine.exclude(id=deps.conversation)
    scored = []
    for order, c in enumerate(mine.order_by("-updated_at").prefetch_related("messages")[:LOOK_IN]):
        text = " ".join(m.text for m in c.messages.all()).lower()
        hits = sum(1 for w in wanted if w in text)
        if hits or not wanted:
            scored.append((-hits, order, c))
    rows, held = [], ""
    for _, _, c in sorted(scored, key=lambda s: s[:2])[:MOST]:
        # As they may be shown now: anything from a record the person can no longer see is left out.
        said, asked = [], ""
        shown = present(deps.account, c)["messages"][-8:]
        if pending.held_outside(c, [m["id"] for m in shown]):
            deps.outside = True  # old answers may repeat words from outside (C84)
        private = pending.private_ones(c, [m["id"] for m in shown])
        if private and deps.private_locked:  # C91: the phone asks for its lock or the owner's voice, then asks again
            deps.need_unlock, held = True, LOCKED
            continue
        deps.private = deps.private or bool(private)
        for m in shown:
            if m["role"] == AssistantMessage.Role.QUESTION:
                asked = m["text"]
                continue
            where = f" (from {m['phone']})" if m["phone"] else ""
            said.append(f"Asked: {asked[:200]} Answered{where}: {m['text'][:500]}")
        when = f"{timezone.localtime(c.updated_at):%d %B %Y}"
        rows.append(Row(type="Chat", id="", title=f"Your chat of {when}", text=f"{when}. " + " ".join(said)[:1400]))
    return respond(ctx, tool="my_past_chats", area="Past chats", rows=rows, note=held, paged=False,
                   empty="No earlier chat about that that can be shown now." if held else "No earlier chat about that.")
