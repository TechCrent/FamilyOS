"""Investment dates and sums.

Plain Python with no database, so every rule is easy to test: when money can be taken, what
was expected by a date, which expected payouts are late, and first-in-first-out cost of what
was sold.
"""

from __future__ import annotations

import calendar
import datetime
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
ZERO = Decimal("0")
MONTHS = {"monthly": 1, "quarterly": 3, "yearly": 12}
# A payout counts for a due date if it was recorded up to this many days before it.
EARLY_DAYS = 15
LATE_EVERY_DAYS = 3
SOON_DAYS = 7


def cents(value) -> Decimal:
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def add_months(d: datetime.date, months: int) -> datetime.date:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    return d.replace(year=year, month=month, day=min(d.day, calendar.monthrange(year, month)[1]))


def payout_dates(first: datetime.date | None, frequency: str, *, until: datetime.date, end: datetime.date | None = None) -> list[datetime.date]:
    """Payout dates from the first one, up to `until` (and never past `end`, e.g. maturity)."""
    if first is None:
        return []
    if frequency in ("", "once") or frequency not in MONTHS:
        return [first] if first <= until and (end is None or first <= end) else []
    out, n = [], 0
    while True:
        d = add_months(first, MONTHS[frequency] * n)
        if d > until or (end is not None and d > end) or n > 1200:
            return out
        out.append(d)
        n += 1


@dataclass(frozen=True)
class Due:
    date: datetime.date
    what: str  # "maturity", "payout" or "lock_in"
    amount: Decimal | None = None


def due_dates(inv, *, until: datetime.date) -> list[Due]:
    """Every date money can be taken, up to `until`. `inv` needs the Investment's date fields."""
    out: list[Due] = []
    if inv.maturity_on and inv.maturity_on <= until:
        out.append(Due(inv.maturity_on, "maturity", inv.expected_total))
    if inv.first_payout_on:
        for d in payout_dates(inv.first_payout_on, inv.payout_frequency or "once", until=until, end=inv.maturity_on):
            out.append(Due(d, "payout", inv.payout_amount))
    if inv.lock_in_until and inv.lock_in_until <= until:
        out.append(Due(inv.lock_in_until, "lock_in"))
    return sorted(out, key=lambda x: (x.date, x.what))


def next_due(inv, today: datetime.date) -> Due | None:
    """The next date on or after today that money can be taken (looking up to ten years ahead)."""
    later = [d for d in due_dates(inv, until=today + datetime.timedelta(days=3660)) if d.date >= today]
    return later[0] if later else None


def late_payouts(due: list[Due], payouts: list[datetime.date], today: datetime.date) -> list[Due]:
    """Expected payouts on or before today with nothing recorded for them. Each payout recorded
    (no more than EARLY_DAYS before a due date) settles the earliest due date it can."""
    left = sorted(payouts)
    late = []
    for d in sorted((x for x in due if x.what == "payout" and x.date <= today), key=lambda x: x.date):
        match = next((p for p in left if p >= d.date - datetime.timedelta(days=EARLY_DAYS)), None)
        if match is None:
            late.append(d)
        else:
            left.remove(match)
    return late


def expected_total(*, amount: Decimal, return_kind: str, return_value: Decimal | None, start: datetime.date,
                   end: datetime.date | None) -> Decimal | None:
    """Expected back at the end (capital and return), when it can be worked out."""
    if return_value is None:
        return None
    if return_kind == "percent_total":
        return cents(amount * (1 + return_value / 100))
    if return_kind == "amount":
        return cents(amount + return_value)
    if return_kind == "percent_year" and end and end > start:
        return cents(amount * (1 + return_value / 100 * Decimal((end - start).days) / 365))
    return None


def expected_by(*, amount: Decimal, return_kind: str, return_value: Decimal | None, start: datetime.date,
                end: datetime.date | None, today: datetime.date, payouts_due: list[Due]) -> Decimal | None:
    """Return expected so far (profit only): the payouts due by today when they have amounts,
    otherwise the return accrued in proportion to time."""
    amounts = [d.amount for d in payouts_due if d.what == "payout" and d.date <= today]
    if amounts and all(a is not None for a in amounts):
        return cents(sum(amounts, ZERO))
    if return_value is None or today <= start:
        return None
    if return_kind == "percent_year":
        stop = min(today, end) if end else today
        return cents(amount * return_value / 100 * Decimal((stop - start).days) / 365)
    if return_kind in ("percent_total", "amount") and end and end > start:
        total = amount * return_value / 100 if return_kind == "percent_total" else return_value
        share = min(Decimal(1), Decimal((today - start).days) / Decimal((end - start).days))
        return cents(total * share)
    return None


# --- first in, first out -------------------------------------------------------------------------


@dataclass
class Lot:
    asset: str
    quantity: Decimal
    cost: Decimal  # money paid for this quantity
    date: datetime.date


def take_fifo(lots: list[Lot], asset: str, quantity: Decimal) -> Decimal:
    """Remove `quantity` of `asset` from the oldest lots first; return what it cost. Raises
    ValueError when there isn't that much."""
    mine = sorted((lot for lot in lots if lot.asset == asset and lot.quantity > 0), key=lambda lot: lot.date)
    have = sum((lot.quantity for lot in mine), ZERO)
    if quantity > have:
        raise ValueError(f"Only {have.normalize()} {asset} recorded.")
    cost, need = ZERO, quantity
    for lot in mine:
        if need <= 0:
            break
        used = min(lot.quantity, need)
        part = lot.cost * used / lot.quantity
        lot.cost -= part
        lot.quantity -= used
        cost += part
        need -= used
    return cents(cost)


def holdings(lots: list[Lot]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for lot in lots:
        if lot.quantity <= 0:
            continue
        row = out.setdefault(lot.asset, {"quantity": ZERO, "cost": ZERO})
        row["quantity"] += lot.quantity
        row["cost"] += lot.cost
    return {k: {"quantity": v["quantity"], "cost": cents(v["cost"])} for k, v in out.items()}


def short_address(address: str) -> str:
    a = (address or "").strip()
    return a if len(a) <= 12 else f"{a[:4]}…{a[-4:]}"
