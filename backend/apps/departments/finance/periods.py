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


def deal_shares_q(person) -> Q:
    """This person's share of a deal, paid out to them."""
    return Q(source_type="deal", kind=T.Kind.DISTRIBUTION, deal_move__partner__person=person) if person is not None else Q(pk__in=[])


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
        source_type="loan", source_id__in=loans) | deal_shares_q(person)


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


# ---- started with, money in, money out, now ----------------------
# Opening balances are not income, so they are not "money in". Instead each currency gets a line that always
# adds up: Started with + Money in - Money out + Other changes = Ended with (Now, when the period runs to today).
# Started with = what the chosen accounts held the day before the period, plus opening balances recorded
# inside it. Ended with is read from the real balances; what money in and out don't explain (an exchange gain,
# a correction, a move to an account outside the choice that is held in another currency, money still
# waiting to be confirmed) is shown as Other changes, never hidden.


def _leaf_accounts(entity_ids, account_ids):
    from .models import FinancialAccount

    qs = FinancialAccount.objects.filter(ledger_account__isnull=False)
    if account_ids:
        return list(qs.filter(id__in=with_places(account_ids), entity_id__in=entity_ids))
    return list(qs.filter(entity_id__in=entity_ids))


def _held(accounts, as_of) -> dict[str, Decimal]:
    """What the accounts hold per currency on a day (a debt counts as minus), from the posted journals.
    as_of None means everything posted."""
    from django.db.models import Case, DecimalField, F, Sum, When

    from .ledger import money
    from .models import JournalLine

    if not accounts:
        return {}
    cur = {a.ledger_account_id: a.currency for a in accounts}
    signed = Case(When(debit__gt=0, then=F("original_amount")), default=-F("original_amount"),
                  output_field=DecimalField(max_digits=18, decimal_places=2))
    q = JournalLine.objects.filter(ledger_account_id__in=list(cur))
    if as_of:
        q = q.filter(entry__date__lte=as_of)
    out: dict[str, Decimal] = {}
    for row in q.values("ledger_account_id").annotate(t=Sum(signed)):
        c = cur[row["ledger_account_id"]]
        out[c] = out.get(c, Decimal("0")) + money(row["t"] or 0)
    return out


def _opened(accounts, start, end) -> dict[str, Decimal]:
    """Opening balances recorded inside the period, per currency (a debt counts as minus). Reversed ones stay out."""
    from .views import tx_direction

    if not accounts:
        return {}
    qs = Transaction.objects.filter(account_id__in=[a.id for a in accounts], kind=T.Kind.OPENING_BALANCE).exclude(
        status__in=[T.Status.REVERSED, T.Status.CANCELLED, T.Status.EXPECTED])
    if start:
        qs = qs.filter(date__gte=start)
    if end:
        qs = qs.filter(date__lte=end)
    out: dict[str, Decimal] = {}
    for t in qs.select_related("account", "journal").prefetch_related("journal__lines"):
        out[t.currency] = out.get(t.currency, Decimal("0")) + (t.amount if tx_direction(t) == "in" else -t.amount)
    return out


def balances_over(totals, entity_ids, start, end, account_ids=None) -> list[dict]:
    """One line per currency: started_with + money_in - money_out + other = ended_with. `totals` is summarize()."""
    accounts = _leaf_accounts(entity_ids, account_ids)
    before = _held(accounts, start - datetime.timedelta(days=1)) if start else {}
    opened = _opened(accounts, start, end)
    after = _held(accounts, end)
    flows = {r["currency"]: r for r in totals}
    zero = Decimal("0")
    rows = []
    for currency in sorted(set(before) | set(opened) | set(after) | set(flows)):
        started = before.get(currency, zero) + opened.get(currency, zero)
        ended = after.get(currency, zero)
        money_in = Decimal(flows[currency]["in"]) if currency in flows else zero
        money_out = Decimal(flows[currency]["out"]) if currency in flows else zero
        other = ended - started - (money_in - money_out)
        if not (started or ended or money_in or money_out or other):
            continue
        rows.append({"currency": currency, "started_with": str(started), "in": str(money_in), "out": str(money_out),
                     "other": str(other), "ended_with": str(ended), "opening_recorded": str(opened.get(currency, zero))})
    return rows
