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
MONTHS = {"monthly": 1, "quarterly": 3, "half_yearly": 6, "yearly": 12}
# Interest on a bill, bond or deposit is worked on the actual days over this many.
DAY_COUNT = Decimal(365)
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


def due_dates(inv, *, until: datetime.date, payments: list[Payment] | None = None) -> list[Due]:
    """Every date money can be taken, up to `until`. `inv` needs the Investment's date fields. Something that pays regularly passes
    its schedule (`payments`), and every payout date and amount comes from it."""
    out: list[Due] = []
    if inv.maturity_on and inv.maturity_on <= until:
        out.append(Due(inv.maturity_on, "maturity", inv.expected_total))
    if payments is not None:
        out += [Due(p.date, "payout", p.amount) for p in payments if p.date <= until]
    elif inv.first_payout_on:
        for d in payout_dates(inv.first_payout_on, inv.payout_frequency or "once", until=until, end=inv.maturity_on):
            out.append(Due(d, "payout", inv.payout_amount))
    if inv.lock_in_until and inv.lock_in_until <= until:
        out.append(Due(inv.lock_in_until, "lock_in"))
    return sorted(out, key=lambda x: (x.date, x.what))


def next_due(inv, today: datetime.date, payments: list[Payment] | None = None) -> Due | None:
    """The next date on or after today that money can be taken (looking up to ten years ahead)."""
    later = [d for d in due_dates(inv, until=today + datetime.timedelta(days=3660), payments=payments) if d.date >= today]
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
        return cents(amount) + accrued_interest(p0=amount, rate=return_value, start=start, stop=end)  # whole cents, half up, like the schedule
    return None


def expected_by(*, amount: Decimal, return_kind: str, return_value: Decimal | None, start: datetime.date,
                end: datetime.date | None, today: datetime.date, payouts_due: list[Due], p0: Decimal | None = None, events=()) -> Decimal | None:
    """Return expected so far (profit only): the payouts due by today when they have amounts,
    otherwise the return accrued in proportion to time."""
    amounts = [d.amount for d in payouts_due if d.what == "payout" and d.date <= today]
    if amounts and all(a is not None for a in amounts):
        return cents(sum(amounts, ZERO))
    if return_value is None or today <= start:
        return None
    if return_kind == "percent_year":
        stop = min(today, end) if end else today
        if p0 is not None:  # the principal actually held, day by day
            return accrued_interest(p0=p0, events=events, rate=return_value, start=start, stop=stop)
        return cents(amount * return_value / 100 * Decimal((stop - start).days) / DAY_COUNT)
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


# --- treasury bills, bonds and roll-overs ---------------------------------------------------------
# The same rules are mirrored in apps/family/lib/investments.ts and the console, for the live preview.

BILL_TERMS = (91, 182, 364)  # common lengths; any other number of days is allowed too
MAX_TERM_DAYS = 3660
MAX_ROLL_TIMES = 60
ROLL_NONE, ROLL_PRINCIPAL, ROLL_ALL = "none", "principal", "principal_interest"
ROLL_TIMES, ROLL_UNTIL, ROLL_OPEN = "times", "until", "open"


def interest_start(inv) -> datetime.date:
    """Interest runs from the start date; with none, from the purchase date."""
    return getattr(inv, "start_on", None) or inv.invested_on


def progress_days(start: datetime.date, maturity: datetime.date, today: datetime.date) -> dict | None:
    """Where a timed investment is between its start and maturity: day 0 is the start, the last day is maturity."""
    total = (maturity - start).days
    if total <= 0:
        return None
    left = (maturity - today).days
    state = "not_started" if today < start else "today" if left == 0 else "matured" if left < 0 else "running"
    day = min(max((today - start).days, 0), total)
    return {"state": state, "day": day, "total": total, "days_left": max(left, 0), "days_over": max(-left, 0),
            "days_to_start": max((start - today).days, 0), "percent": round(day * 100 / total)}


def maturity_from_term(start: datetime.date, days: int) -> datetime.date:
    return start + datetime.timedelta(days=days)


def bill_figures(*, principal: Decimal, rate: Decimal | None, start: datetime.date, maturity: datetime.date | None) -> dict | None:
    """What a bill or deposit pays at the end: the maturity amount and the interest part of it."""
    total = expected_total(amount=principal, return_kind="percent_year", return_value=rate, start=start, end=maturity)
    if total is None:
        return None
    return {"maturity_amount": total, "interest": total - cents(principal)}


def coupon_amount(face: Decimal, rate: Decimal | None, frequency: str) -> Decimal | None:
    months = MONTHS.get(frequency)
    if not months or rate is None:
        return None
    return cents(face * rate / 100 * Decimal(months) / 12)


def first_coupon_date(start: datetime.date, frequency: str, maturity: datetime.date | None) -> datetime.date | None:
    months = MONTHS.get(frequency)
    if not months:
        return None
    d = add_months(start, months)
    return min(d, maturity) if maturity else d


# --- the one payment schedule ---------------------------------------------------------------------------------------
# Everything that needs the payments of a bill, bond or deposit (due dates, alerts, the calendar, expected against actual, earned so
# far, the figures, parts, the roll-over estimate) reads `schedule`. Nothing else multiplies a payment by a count. Money is worked in
# whole cents with exact integers and rounded half up, and the phone and console copies do the same sums.


@dataclass(frozen=True)
class Payment:
    date: datetime.date
    start: datetime.date  # the period it pays for runs from here...
    days: int  # ...for this many days
    amount: Decimal
    full: bool  # a whole regular period (otherwise a shorter first or last one, paid by its days)


def _c(x) -> int:
    return int((Decimal(x) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _money(c: int) -> Decimal:
    return (Decimal(c) / 100).quantize(CENT)


def _half_up(num: int, den: int) -> int:
    return (2 * num + den) // (2 * den)


def _rate_units(rate) -> int:
    """A rate in ten-thousandths of a percent."""
    return int((Decimal(rate) * 10000).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _principal_days(p0c: int, evs: list, a: datetime.date, b: datetime.date) -> int:
    """Principal (in cents) x days held, from a to b. `evs` are (date, cents) changes: a top-up counts from its date."""
    cur, t, total = p0c, a, 0
    for day, delta in evs:
        if day <= a:
            cur += delta
            continue
        if day >= b:
            break
        total += max(cur, 0) * (day - t).days
        t, cur = day, cur + delta
    return total + max(cur, 0) * (b - t).days


def schedule(*, p0: Decimal, events=(), rate: Decimal | None, frequency: str, start: datetime.date, first: datetime.date | None,
             maturity: datetime.date | None, typed: Decimal | None = None, typed_base: Decimal | None = None) -> list[Payment]:
    """Every interest payment of something that pays regularly. Dates are counted from one anchor (the first interest date when the
    person gave one that is not simply one period after the start, else the start): date k = anchor + k x months, never step by step
    from the previous date, so 31 Jan goes 28 Feb, 31 Mar, 30 Apr. The last payment is at maturity. A whole regular period pays
    principal x rate x months/12; a shorter first or last period pays principal x rate x its days/365. The principal is what was held
    during the period (`events` are top-ups and withdrawals as (date, change); a change part-way splits the period by days).
    A typed payment (`typed`, worked out at `typed_base` of principal) applies to whole periods in proportion to the principal held;
    odd periods scale it by days."""
    months = MONTHS.get(frequency)
    if not months or rate is None or maturity is None or maturity <= start:
        return []
    ru, p0c = _rate_units(rate), _c(p0)
    evs = sorted((d, _c(x)) for d, x in events)
    tc, tb = (_c(typed), _c(typed_base) if typed_base else None) if typed is not None else (None, None)
    anchor_first = first is not None and first > start and first != add_months(start, months)
    anchor = first if anchor_first else start

    def pay(a: datetime.date, b: datetime.date, whole: bool) -> Payment:
        days, pd = (b - a).days, _principal_days(p0c, evs, a, b)
        if tc is None:
            c = _half_up(pd * ru * months, 12_000_000 * days) if whole else _half_up(pd * ru, 365_000_000)
        elif whole:
            c = _half_up(tc * pd, tb * days) if tb else tc
        else:
            c = _half_up(tc * pd * 12, tb * 365 * months) if tb else _half_up(tc * days * 12, 365 * months)
        return Payment(b, a, days, _money(c), whole)

    out, prev, k = [], start, (0 if anchor_first else 1)
    while k <= 1200:
        day = add_months(anchor, k * months)
        if day > maturity:
            break
        out.append(pay(prev, day, k >= 1))
        prev, k = day, k + 1
    if prev < maturity:
        out.append(pay(prev, maturity, False))
    return out


def interest_of(payments: list[Payment]) -> Decimal:
    return sum((p.amount for p in payments), ZERO)


def accrued_interest(*, p0: Decimal, events=(), rate: Decimal, start: datetime.date, stop: datetime.date) -> Decimal:
    """Interest on the principal held, worked on actual days over 365, from the start to `stop`."""
    if stop <= start:
        return ZERO
    pd = _principal_days(_c(p0), sorted((d, _c(x)) for d, x in events), start, stop)
    return _money(_half_up(pd * _rate_units(rate), 365_000_000))


def maturity_total(*, p0: Decimal, events=(), return_kind: str, rate: Decimal | None, start: datetime.date,
                   maturity: datetime.date | None) -> Decimal | None:
    """What a bill or deposit that pays everything at maturity is expected to pay, given the money held over its term.
    "% a year": each amount earns that rate for its own days. "% in total": the same percent, in proportion to the days left
    for money added later. A fixed profit stays the fixed profit."""
    if rate is None:
        return None
    evs = sorted((d, _c(x)) for d, x in events)
    final = _c(p0) + sum(x for d, x in evs)  # money added after maturity moves the amount by itself, with no interest
    if return_kind == "amount":
        return cents(_money(final) + rate)
    if return_kind == "percent_total" and (maturity is None or maturity <= start):
        return _money(final + _half_up(final * _rate_units(rate), 1_000_000))
    if maturity is None or maturity <= start:
        return None
    pd = _principal_days(_c(p0), evs, start, maturity)
    if return_kind == "percent_year":
        return _money(final + _half_up(pd * _rate_units(rate), 365_000_000))
    if return_kind == "percent_total":
        return _money(final + _half_up(pd * _rate_units(rate), 1_000_000 * (maturity - start).days))
    return None


def bond_figures(*, face: Decimal, price: Decimal | None, rate: Decimal | None, frequency: str, start: datetime.date,
                 first: datetime.date | None, maturity: datetime.date | None, events=(), typed: Decimal | None = None,
                 typed_base: Decimal | None = None) -> dict | None:
    """A bond, or a deposit that pays as it goes: each interest payment (the schedule), the total interest, what comes back at
    maturity (the principal only) and the gain or loss. `face` is the principal at the start; `events` are later top-ups and
    withdrawals. With no payment dates the interest is paid at maturity."""
    if rate is None or maturity is None or maturity <= start:
        return None
    moved = sum((x for d, x in events), ZERO)
    paid = (price if price is not None else face) + sum((x for _, x in events), ZERO)
    back = cents(face + moved)
    if frequency in MONTHS:
        sched = schedule(p0=face, events=events, rate=rate, frequency=frequency, start=start, first=first, maturity=maturity,
                         typed=typed, typed_base=typed_base)
        interest = interest_of(sched)
        total = back + interest
        whole = next((p.amount for p in sched if p.full), sched[0].amount if sched else None)
        return {"coupon": whole, "payments": len(sched), "schedule": sched, "last_payment": sched[-1].amount if sched else None,
                "total_interest": interest, "maturity_amount": back, "total_back": total, "gain": cents(total - paid)}
    interest = accrued_interest(p0=face, events=events, rate=rate, start=start, stop=maturity)
    total = back + interest
    return {"coupon": None, "payments": 0, "schedule": [], "last_payment": None, "total_interest": interest, "maturity_amount": total,
            "total_back": total, "gain": cents(total - paid)}


def rolls_left(*, plan_for: str, times: int | None, until: datetime.date | None, maturity: datetime.date | None,
               term_days: int | None) -> int | None:
    """How many more times it rolls over, counting the one at its own maturity. None: until told otherwise."""
    if plan_for == ROLL_TIMES:
        return max(0, times or 0)
    if plan_for == ROLL_UNTIL and until and maturity and term_days and term_days > 0:
        n, d = 0, maturity
        while d < until and n < MAX_ROLL_TIMES:
            n += 1
            d = d + datetime.timedelta(days=term_days)
        return n
    return None


def rollover_estimate(*, plan_kind: str, plan_for: str, times: int | None, until: datetime.date | None, principal: Decimal,
                      rate: Decimal | None, first_total: Decimal | None, maturity: datetime.date | None,
                      term_days: int | None) -> dict | None:
    """What it would grow to if the rate stays the same: an estimate, never a promise."""
    n = rolls_left(plan_for=plan_for, times=times, until=until, maturity=maturity, term_days=term_days)
    if plan_kind in ("", ROLL_NONE) or n is None or not term_days or rate is None or first_total is None or maturity is None:
        return None
    step = Decimal(1) + rate / 100 * Decimal(term_days) / DAY_COUNT
    ends = maturity + datetime.timedelta(days=term_days * n)
    if plan_kind == ROLL_ALL:
        return {"rolls": n, "ends_on": ends, "final_amount": cents(first_total * step ** n), "interest_taken": ZERO}
    each = cents(principal * (step - 1))
    return {"rolls": n, "ends_on": ends, "final_amount": cents(principal), "interest_taken": cents(first_total - principal + each * n)}


def coupon_rollover_estimate(*, plan_kind: str, plan_for: str, times: int | None, until: datetime.date | None, face: Decimal,
                             rate: Decimal | None, frequency: str, start: datetime.date, first: datetime.date | None,
                             maturity: datetime.date | None, span_days: int | None) -> dict | None:
    """The same for a bond or a deposit that pays interest as it goes: what it keeps paying, and the face value at the end.
    Each term's payments come from the schedule; rolling principal and interest adds that term's last payment to the face value."""
    n = rolls_left(plan_for=plan_for, times=times, until=until, maturity=maturity, term_days=span_days)
    if plan_kind in ("", ROLL_NONE) or n is None or not span_days or rate is None or frequency not in MONTHS or maturity is None:
        return None
    f, taken, s, m, one = face, ZERO, start, maturity, first
    for k in range(n + 1):
        sched = schedule(p0=f, rate=rate, frequency=frequency, start=s, first=one, maturity=m)
        if not sched:
            return None
        paid = interest_of(sched)
        if plan_kind == ROLL_ALL and k < n:
            taken += paid - sched[-1].amount
            f += sched[-1].amount
        else:
            taken += paid
        s, m, one = m, m + datetime.timedelta(days=span_days), None
    return {"rolls": n, "ends_on": maturity + datetime.timedelta(days=span_days * n), "final_amount": cents(f), "interest_taken": cents(taken)}


def next_plan(*, plan_kind: str, plan_for: str, times: int | None, until: datetime.date | None,
              new_maturity: datetime.date | None) -> dict:
    """The plan the next investment in the chain carries: one time fewer, or none when it has run out."""
    off = {"rollover_kind": ROLL_NONE, "rollover_for": "", "rollover_times": None, "rollover_until": None}
    if plan_kind in ("", ROLL_NONE):
        return off
    if plan_for == ROLL_TIMES:
        left = (times or 0) - 1
        return {**off, "rollover_kind": plan_kind, "rollover_for": ROLL_TIMES, "rollover_times": left} if left > 0 else off
    if plan_for == ROLL_UNTIL:
        keep = until is not None and new_maturity is not None and new_maturity < until
        return {**off, "rollover_kind": plan_kind, "rollover_for": ROLL_UNTIL, "rollover_until": until} if keep else off
    return {**off, "rollover_kind": plan_kind, "rollover_for": ROLL_OPEN}
