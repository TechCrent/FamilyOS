"""Money over a chosen period, for one account, several, or a whole book, and history across every
book a person may see ("not just this month").

Periods: this month, last month, the last 3 months, this year, last year, all time, or any two dates.
Only money that moved counts: settled, reconciled, pending and disputed records; never expected
(forecast), cancelled or reversed ones. Moves between a book's own accounts are neither in nor out,
unless only one side of the move is among the accounts chosen."""

from __future__ import annotations

import datetime
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from apps.platform.common.exceptions import ValidationPlatformError

from .models import Transaction

T = Transaction
MOVED = (T.Status.SETTLED, T.Status.RECONCILED, T.Status.PENDING, T.Status.DISPUTED)
PRESETS = {
    "this_month": "This month",
    "last_month": "Last month",
    "last_3_months": "The last 3 months",
    "this_year": "This year",
    "last_year": "Last year",
    "all": "All time",
}


def _date(value):
    try:
        return datetime.date.fromisoformat(str(value))
    except (TypeError, ValueError) as exc:
        raise ValidationPlatformError("Dates are YYYY-MM-DD.") from exc


def period(params, today=None) -> tuple[datetime.date | None, datetime.date | None, str]:
    """(start, end, label) from ?period=<preset> or ?from=&to=; this month when neither is given."""
    today = today or timezone.localdate()
    if params.get("from") or params.get("to"):
        start = _date(params["from"]) if params.get("from") else None
        end = _date(params["to"]) if params.get("to") else None
        if start and end and end < start:
            raise ValidationPlatformError("The end date is before the start date.")
        if start and end:
            label = f"{start.strftime('%d %b %Y')} to {end.strftime('%d %b %Y')}"
        else:
            label = f"From {start.strftime('%d %b %Y')}" if start else f"Up to {end.strftime('%d %b %Y')}"
        return start, end, label
    key = params.get("period") or "this_month"
    if key not in PRESETS:
        raise ValidationPlatformError("Choose a period.")
    first = today.replace(day=1)
    if key == "this_month":
        return first, today, f"{PRESETS[key]} ({first.strftime('%B %Y')})"
    if key == "last_month":
        end = first - datetime.timedelta(days=1)
        return end.replace(day=1), end, f"{PRESETS[key]} ({end.strftime('%B %Y')})"
    if key == "last_3_months":
        month, year = first.month - 2, first.year
        if month < 1:
            month, year = month + 12, year - 1
        return datetime.date(year, month, 1), today, PRESETS[key]
    if key == "this_year":
        return datetime.date(today.year, 1, 1), today, f"{PRESETS[key]} ({today.year})"
    if key == "last_year":
        return datetime.date(today.year - 1, 1, 1), datetime.date(today.year - 1, 12, 31), f"{PRESETS[key]} ({today.year - 1})"
    return None, None, PRESETS["all"]


def ids(params, key) -> list[str]:
    raw = params.get(key) or ""
    return [x for x in (raw.split(",") if isinstance(raw, str) else raw) if x]


def moved(qs, start, end):
    qs = qs.filter(status__in=MOVED)
    if start:
        qs = qs.filter(date__gte=start)
    if end:
        qs = qs.filter(date__lte=end)
    return qs


def to_or_from_q(account, family_group) -> Q:
    """Money paid to this person or by them (the same rule as their own money history): payments to them
    or that they asked for, their contributions, and their loans. Not what they only recorded or released."""
    from .models import ContributionDue, Loan, PaymentRequest

    person = account.person
    pays = [str(i) for i in PaymentRequest.objects.filter(entity__family_group=family_group).filter(
        Q(payee_person=person) | Q(requester=account, kind=PaymentRequest.Kind.MEMBER_REQUEST)).values_list("id", flat=True)]
    dues = [str(i) for i in ContributionDue.objects.filter(contributor=person, plan__entity__family_group=family_group).values_list("id", flat=True)]
    loans = [str(i) for i in Loan.objects.filter(counterparty_person=person, entity__family_group=family_group).values_list("id", flat=True)]
    return Q(source_type="payment", source_id__in=pays) | Q(source_type="contribution_due", source_id__in=dues) | Q(
        source_type="loan", source_id__in=loans)


def in_accounts(qs, account_ids):
    if not account_ids:
        return qs
    account_ids = with_places(account_ids)
    return qs.filter(Q(account_id__in=account_ids) | Q(to_account_id__in=account_ids))


def with_places(account_ids) -> list[str]:
    """A multi-account's money is in its places, so choosing it chooses them."""
    from .models import FinancialAccount

    return [str(i) for i in FinancialAccount.objects.filter(Q(id__in=account_ids) | Q(parent_id__in=account_ids)).values_list("id", flat=True)]


def summarize(transactions, *, account_ids=None, expected=None) -> list[dict]:
    """Money in, out and net per currency. With accounts chosen, a move from one of them to an account
    outside the choice counts as out (and the reverse as in)."""
    from .views import tx_direction

    chosen = set(with_places(account_ids)) if account_ids else set()
    totals: dict[str, dict] = {}

    def add(currency, key, amount):
        row = totals.setdefault(currency, {"in": Decimal("0"), "out": Decimal("0"), "expected_in": Decimal("0"), "count": 0})
        row[key] += amount
        if key != "expected_in":
            row["count"] += 1

    for t in transactions:
        if t.kind == T.Kind.OPENING_BALANCE:
            continue
        direction = tx_direction(t)
        if direction == "move":
            if not chosen:
                continue
            src, dst = str(t.account_id) in chosen, str(t.to_account_id) in chosen
            if src and not dst:
                add(t.currency, "out", t.amount)
            elif dst and not src:
                add(t.to_account.currency if t.to_account_id else t.currency, "in", t.to_amount if t.to_amount is not None else t.amount)
            continue
        add(t.currency, "in" if direction == "in" else "out", t.amount)
    for t in expected or []:
        add(t.currency, "expected_in", t.amount)
    return [{"currency": c, "in": str(v["in"]), "out": str(v["out"]), "net": str(v["in"] - v["out"]),
             "expected_in": str(v["expected_in"]), "count": v["count"]} for c, v in sorted(totals.items())]
