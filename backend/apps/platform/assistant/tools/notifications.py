"""Stage 7a, part 2: other apps' notifications on the person's phone. As with texts, the first time the AI asks, the
FamilyAI app is told what to look for, reads it on the phone and asks the same question again (ADR 0005 C45-C49)."""

from __future__ import annotations

from ..phone_notifications import hours_of, parse_query


def my_notifications(ctx, app: str = "", who: str = "", hours: int = 24) -> str:
    """Read notifications other apps showed on the person's phone in the last 24 hours: WhatsApp and other chats,
    email, deliveries, rides, bank alerts. Only apps the person chose, and never codes.

    Args:
        app: One app's name, e.g. "WhatsApp". Leave empty for all of them.
        who: A person or group's name, if the question is about one. Leave empty if unsure.
        hours: How far back, 1 to 24.
    """
    deps = ctx.deps
    if deps.notifications_query is not None:
        q, count = deps.notifications_query
        if not q["chosen"]:
            return (f"{q['app']} isn't one of the apps the person lets you read notifications from (or isn't on the "
                    "phone). They can choose it in FamilyAI's Settings, under Your notifications.")
        about = "".join([f" from {q['app']}" if q["app"] else "", f" about {q['who']}" if q["who"] else ""])
        return (f"The phone sent {count} notifications{about} from the last {q['hours']} hours (codes removed); "
                "they're the sources with refs N1, N2... Others can't be read for this question.")
    if deps.private_locked:  # C79: the phone asks for its lock first, then asks again
        deps.need_unlock = True
        return "FamilyAI is locked for this. Stop now: reply with one short part asking them to unlock it."
    deps.need_notifications = parse_query({"app": app, "who": who, "hours": hours_of(hours)})
    return ("The phone will read those notifications and ask again. Stop now: reply with one short part saying "
            "you're reading their notifications.")
