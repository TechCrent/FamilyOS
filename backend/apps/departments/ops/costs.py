"""Operations overview: plans and costs. The family lists what it pays for (MONTHLY_COSTS), so any host or provider
fits; only FamilyAI's spending is measured, because the server records it itself. No provider is asked anything."""

from __future__ import annotations

import calendar
import math
from decimal import Decimal

from django.conf import settings
from django.db.models import Sum
from django.utils import timezone


def _amount(text: str) -> float | None:
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) and value >= 0 else None


def monthly_costs() -> tuple[list[dict], list[str]]:
    """MONTHLY_COSTS, "Server=6, Domain=1", in US dollars: (the rows, the parts that can't be read)."""
    rows, unread = [], []
    for part in filter(None, (p.strip() for p in settings.MONTHLY_COSTS.split(","))):
        name, _, figure = part.rpartition("=")
        amount = _amount(figure.strip())
        if name.strip() and amount is not None:
            rows.append({"name": name.strip()[:60], "usd": round(amount, 2)})
        else:
            unread.append(part[:60])
    return rows, unread


def local_rate() -> float | None:
    """Units of the family's own currency to one US dollar, or None to show dollars only."""
    return _amount(settings.LOCAL_CURRENCY_RATE.strip()) or None


def to_local(usd: float) -> float | None:
    rate = local_rate()
    return round(usd * rate, 2) if rate else None


def ai_spend() -> dict:
    from apps.platform.assistant.models import AssistantProviderUsage

    today = timezone.localdate()
    month = AssistantProviderUsage.objects.filter(month=today.replace(day=1)).aggregate(
        cost=Sum("cost_usd"), questions=Sum("questions"),
    )
    spent = float(Decimal(month["cost"] or 0))
    days_in_month = calendar.monthrange(today.year, today.month)[1]
    return {
        "spent_usd": round(spent, 2),
        "questions": month["questions"] or 0,
        "month_end_estimate_usd": round(spent / today.day * days_in_month, 2),
    }


def _row(key: str, name: str, kind: str, spent: float, estimate: float, **more) -> dict:
    return {"key": key, "name": name, "kind": kind, "spent_usd": spent, "spent_local": to_local(spent),
            "month_end_estimate_usd": estimate, "month_end_estimate_local": to_local(estimate), **more}


def plans() -> dict:
    fixed, unread = monthly_costs()
    ai = ai_spend()
    rows = [_row(f"fixed-{n}", c["name"], "fixed", c["usd"], c["usd"]) for n, c in enumerate(fixed)]
    rows.append(_row("familyai", "FamilyAI", "metered", ai["spent_usd"], ai["month_end_estimate_usd"], questions=ai["questions"]))
    spent = round(sum(r["spent_usd"] for r in rows), 2)
    estimate = round(sum(r["month_end_estimate_usd"] for r in rows), 2)
    rate = local_rate()
    return {
        "local_currency": settings.HOME_CURRENCY if rate else None,
        "local_rate": rate,
        "rows": rows,
        "unread": unread,
        "totals": {"spent_usd": spent, "spent_local": to_local(spent),
                   "month_end_estimate_usd": estimate, "month_end_estimate_local": to_local(estimate)},
    }
