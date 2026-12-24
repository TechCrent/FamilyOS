"""Stage 7b: the person's call history on their phone. Like texts (tools/texts.py), the first time the AI asks, the
FamilyAI app is told what to look for, reads its call log and sends back only the matching calls."""

from __future__ import annotations

import datetime

from django.utils import timezone

from ..phone_calls import KINDS, MAX_DAYS


def my_calls(ctx, from_date: str, to_date: str, who: str = "", kind: str = "any") -> str:
    """Look in the person's call history on their phone: calls they made, got or missed between two dates.

    Args:
        from_date: First day, YYYY-MM-DD. At most about three months ago.
        to_date: Last day, YYYY-MM-DD.
        who: Only calls with this contact name or number; empty for anyone.
        kind: incoming, outgoing, missed, rejected, or any.
    """
    deps = ctx.deps
    today = timezone.localdate()
    try:
        start = datetime.date.fromisoformat(str(from_date)[:10])
        end = datetime.date.fromisoformat(str(to_date)[:10])
    except ValueError:
        return "Give the dates as YYYY-MM-DD."
    end = min(max(end, start), today)
    start = max(min(start, end), today - datetime.timedelta(days=MAX_DAYS))
    if deps.calls_query is not None:
        q, count = deps.calls_query
        looked = f"{q['kind']} calls" + (f" with {q['who']}" if q["who"] else "")
        return (f"The phone sent {count} {looked} from {q['from']} to {q['to']}, newest first; they're the sources "
                f"with refs C1, C2... Other calls can't be looked up for this question.")
    if deps.private_locked:  # C79: the phone asks for its lock first, then asks again
        deps.need_unlock = True
        return "FamilyAI is locked for this. Stop now: reply with one short part asking them to unlock it."
    deps.need_calls = {"from": start.isoformat(), "to": end.isoformat(), "who": " ".join(str(who or "").split())[:60],
                       "kind": kind if kind in KINDS else "any"}
    return "The phone will look up those calls and ask again. Stop now: reply with one short part saying you're checking."
