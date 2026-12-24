"""Stage 7a: the person's texts (SMS) on their phone. The server can't read the phone: the first time the AI asks
for some dates, the FamilyAI app is told which, reads them on the phone (codes and PINs dropped there) and asks
the same question again with them (ADR 0005 C14-C18)."""

from __future__ import annotations

import datetime

from django.utils import timezone

from ..phone_texts import MAX_DAYS, about


def my_texts(ctx, from_date: str, to_date: str, money_only: bool = False) -> str:
    """Read the person's texts (SMS) received on their phone between two dates: mobile money, bank and fintech alerts,
    deliveries, appointments, anything sent to them by text. Use it whenever their texts could help answer.

    Args:
        from_date: First day, YYYY-MM-DD. At most about three months ago.
        to_date: Last day, YYYY-MM-DD.
        money_only: True for anything about money: every text with an amount in those dates, without the adverts.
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
    if deps.texts_range is not None:
        return about(*deps.texts_range)
    if deps.private_locked:  # C79: the phone asks for its lock first, then asks again
        deps.need_unlock = True
        return "FamilyAI is locked for this. Stop now: reply with one short part asking them to unlock it."
    deps.need_texts = {"from": start.isoformat(), "to": end.isoformat(), "money": bool(money_only)}
    return ("The phone will read those texts and ask again. Stop now: reply with one short part saying you're "
            "reading their texts.")
