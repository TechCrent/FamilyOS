"""Operations overview: plans and costs. The family lists what it pays for (MONTHLY_COSTS), so any host or provider
fits; only FamilyAI's spending is measured, because the server records it itself. No provider is asked anything."""

from __future__ import annotations

import calendar
import logging
import math
import re
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

logger = logging.getLogger(__name__)


def _amount(text: str) -> float | None:
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) and value >= 0 else None


_PLAN = re.compile(r"(.*\S)\s*\(([^()]*)\)")


def monthly_costs() -> tuple[list[dict], list[str]]:
    """MONTHLY_COSTS, "Server (Pro)=20+, Domain=1", in US dollars: (the rows, the parts that can't be read). The plan goes in
    brackets. A "+" says the bill is at least that much and goes up with use."""
    rows, unread = [], []
    for part in filter(None, (p.strip() for p in settings.MONTHLY_COSTS.split(","))):
        name, _, figure = part.rpartition("=")
        figure = figure.strip()
        amount = _amount(figure.removesuffix("+"))
        named = _PLAN.fullmatch(name.strip())
        name, plan = (named[1], named[2].strip()) if named else (name.strip(), "")
        if name and amount is not None:
            rows.append({"name": name[:60], "plan": plan[:40], "usd": round(amount, 2), "at_least": figure.endswith("+")})
        else:
            unread.append(part[:60])
    return rows, unread


def local_rate() -> float | None:
    """Units of the family's own currency to one US dollar, or None to show dollars only."""
    return _amount(settings.LOCAL_CURRENCY_RATE.strip()) or None


def to_local(usd: float | None) -> float | None:
    rate = local_rate()
    return round(usd * rate, 2) if rate and usd is not None else None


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


def _row(key: str, name: str, kind: str, spent: float | None, estimate: float | None, **more) -> dict:
    """`why` is set when the figure is missing, and says so in words."""
    return {"key": key, "name": name, "kind": kind, "plan": "", "at_least": False, "why": "",
            "spent_usd": spent, "spent_local": to_local(spent),
            "month_end_estimate_usd": estimate, "month_end_estimate_local": to_local(estimate), **more}


def _ai_row() -> dict:
    try:
        with transaction.atomic():
            ai = ai_spend()
    except Exception:  # noqa: BLE001 - one figure that can't be worked out must not hide the others
        logger.exception("FamilyAI's spending couldn't be counted")
        return _row("familyai", "FamilyAI", "metered", None, None, why="It couldn't be counted just now. The server's log says why.")
    return _row("familyai", "FamilyAI", "metered", ai["spent_usd"], ai["month_end_estimate_usd"], questions=ai["questions"])


def plans() -> dict:
    fixed, unread = monthly_costs()
    rows = [_row(f"fixed-{n}", c["name"], "fixed", c["usd"], c["usd"], plan=c["plan"], at_least=c["at_least"]) for n, c in enumerate(fixed)]
    rows += [_row(f"unread-{n}", part, "fixed", None, None, why="MONTHLY_COSTS has no amount for this that can be read.")
             for n, part in enumerate(unread)]
    rows.append(_ai_row())
    known = [r for r in rows if not r["why"]]
    spent = round(sum(r["spent_usd"] for r in known), 2)
    estimate = round(sum(r["month_end_estimate_usd"] for r in known), 2)
    rate = local_rate()
    return {
        "local_currency": settings.HOME_CURRENCY if rate else None,
        "local_rate": rate,
        "rows": rows,
        "unread": unread,
        "totals": {"spent_usd": spent, "spent_local": to_local(spent),
                   "month_end_estimate_usd": estimate, "month_end_estimate_local": to_local(estimate),
                   # True when a bill can be higher than its figure, or a figure is missing.
                   "at_least": len(known) < len(rows) or any(r["at_least"] for r in rows)},
    }
