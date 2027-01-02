"""D07 accounting engine: chart of accounts, posting, periods, exchange rates
and statements. Every money movement in D07 ends here as a balanced journal.

Rules enforced here, whatever the caller:
  - debits equal credits, every line is positive and one-sided (§60.6, §48);
  - every ledger account belongs to the entity being posted (§60.3);
  - nothing posts into a closed period (§47);
  - journals are never edited; reverse() writes a new, opposite entry dated in
    the current open period, so closed history stays reproducible (§4.4, §63.2).
"""

from __future__ import annotations

import calendar
import datetime
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Case, DecimalField, F, Max, Q, Sum, When
from django.utils import timezone

from apps.platform.common.exceptions import ValidationPlatformError

from .models import (
    ZERO,
    AccountingPeriod,
    ExchangeRate,
    FinancialAccount,
    FinancialEntity,
    JournalEntry,
    JournalLine,
    LedgerAccount,
)

CENT = Decimal("0.01")
CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
K = LedgerAccount.Kind

# (code, name, kind, system_role). Income and expense rows are the categories
# people choose from (§7, §8.1); entities can add their own.
DEFAULT_CHART = [
    ("1200", "Contributions receivable", K.ASSET, "contributions_receivable"),
    ("1300", "Loans given", K.ASSET, "loans_receivable"),
    ("1400", "Investments", K.ASSET, "investments"),
    ("1500", "Deals in progress", K.ASSET, "deals_in_progress"),
    ("1600", "Property and building", K.ASSET, "property_building"),
    ("2100", "Reimbursements owed", K.LIABILITY, "reimbursements_payable"),
    ("2150", "Deposits held", K.LIABILITY, "deposits_held"),
    ("2160", "Held for partners", K.LIABILITY, "held_for_partners"),
    ("2200", "Loans taken", K.LIABILITY, "loans_payable"),
    ("3000", "Opening balances", K.EQUITY, "opening_equity"),
    ("4000", "Salary and wages", K.INCOME, ""),
    ("4100", "Business income and distributions", K.INCOME, ""),
    ("4200", "Rental income", K.INCOME, ""),
    ("4300", "Contributions received", K.INCOME, "contributions"),
    ("4400", "Gifts and remittances received", K.INCOME, ""),
    ("4500", "Interest earned", K.INCOME, "interest_income"),
    ("4550", "Investment income and gains", K.INCOME, "investment_income"),
    ("4600", "Grants and scholarships", K.INCOME, ""),
    ("4900", "Other income", K.INCOME, ""),
    ("5000", "Food and groceries", K.EXPENSE, ""),
    ("5100", "Housing and rent", K.EXPENSE, ""),
    ("5150", "Utilities", K.EXPENSE, ""),
    ("5200", "Transport", K.EXPENSE, ""),
    ("5300", "Education", K.EXPENSE, ""),
    ("5350", "Healthcare", K.EXPENSE, ""),
    ("5400", "Property and maintenance", K.EXPENSE, ""),
    ("5450", "Insurance", K.EXPENSE, ""),
    ("5500", "Taxes", K.EXPENSE, ""),
    ("5550", "Household staff", K.EXPENSE, ""),
    ("5600", "Communications", K.EXPENSE, ""),
    ("5650", "Travel", K.EXPENSE, ""),
    ("5700", "Entertainment", K.EXPENSE, ""),
    ("5750", "Family events", K.EXPENSE, ""),
    ("5800", "Welfare and assistance given", K.EXPENSE, ""),
    ("5850", "Distributions to beneficiaries", K.EXPENSE, "distributions"),
    ("5900", "Bank and mobile money charges", K.EXPENSE, "bank_charges"),
    ("5910", "Interest paid", K.EXPENSE, "interest_expense"),
    ("5920", "Loans written off", K.EXPENSE, "bad_debts"),
    ("5925", "Investment losses and fees", K.EXPENSE, "investment_losses"),
    ("5930", "Exchange differences", K.EXPENSE, "fx_difference"),
    ("5990", "Other expenses", K.EXPENSE, ""),
]


def money(value) -> Decimal:
    try:
        amount = Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)
    except Exception as exc:  # noqa: BLE001 - any parse failure is a bad amount
        raise ValidationPlatformError("Enter the amount as a number, e.g. 125.50.") from exc
    if not amount.is_finite():
        raise ValidationPlatformError("Enter the amount as a number, e.g. 125.50.")
    return amount


def positive(value, what="amount") -> Decimal:
    amount = money(value)
    if amount <= 0:
        raise ValidationPlatformError(f"The {what} must be more than zero.")
    if amount >= Decimal("1e15"):
        raise ValidationPlatformError(f"The {what} is too large.")
    return amount


def currency(code: str) -> str:
    code = (code or "").strip().upper()
    if not CURRENCY_RE.match(code):
        raise ValidationPlatformError("Use a three-letter currency code, e.g. USD, EUR, KES.")
    return code


# --- chart of accounts -------------------------------------------------------


def ensure_chart(entity: FinancialEntity) -> None:
    existing = set(entity.ledger_accounts.values_list("code", flat=True))
    LedgerAccount.objects.bulk_create([
        LedgerAccount(entity=entity, code=code, name=name, kind=kind, system_role=role)
        for code, name, kind, role in DEFAULT_CHART
        if code not in existing
    ], ignore_conflicts=True)  # books made before a row was added get it when first needed; two at once make it only once


def system_account(entity: FinancialEntity, role: str) -> LedgerAccount:
    ensure_chart(entity)
    found = entity.ledger_accounts.filter(system_role=role).first()
    if found is None:  # a book made while an update was going out has the row without its role
        code, kind = next((c, k) for c, _, k, r in DEFAULT_CHART if r == role)
        entity.ledger_accounts.filter(code=code, kind=kind, system_role="").update(system_role=role)
        found = entity.ledger_accounts.get(system_role=role)
    return found


def ledger_for(fin_account: FinancialAccount) -> LedgerAccount:
    """Each real account carries its own asset (or liability) ledger account."""
    if fin_account.ledger_account_id:
        return fin_account.ledger_account
    is_liability = fin_account.account_type in FinancialAccount.LIABILITY_TYPES
    prefix = "20" if is_liability else "10"  # 1001-1099 assets, 2001-2099 liabilities
    used = set(fin_account.entity.ledger_accounts.filter(code__startswith=prefix).values_list("code", flat=True))
    code = next((f"{prefix}{n:02d}" for n in range(1, 100) if f"{prefix}{n:02d}" not in used), None)
    if code is None:
        raise ValidationPlatformError("This entity has reached the limit of 99 accounts of this type.")
    ledger = LedgerAccount.objects.create(
        entity=fin_account.entity, code=code, name=fin_account.name,
        kind=K.LIABILITY if is_liability else K.ASSET,
    )
    fin_account.ledger_account = ledger
    fin_account.save(update_fields=["ledger_account", "updated_at"])
    return ledger


# --- periods -----------------------------------------------------------------


def period_for(entity: FinancialEntity, date: datetime.date) -> AccountingPeriod:
    start = date.replace(day=1)
    end = date.replace(day=calendar.monthrange(date.year, date.month)[1])
    period, _ = AccountingPeriod.objects.get_or_create(entity=entity, starts_on=start, defaults={"ends_on": end})
    return period


def require_open(entity: FinancialEntity, date: datetime.date) -> AccountingPeriod:
    period = period_for(entity, date)
    if period.status == AccountingPeriod.Status.CLOSED:
        raise ValidationPlatformError(
            f"{start_label(period)} is closed. Record it in an open month, or ask an approver to reopen it."
        )
    return period


def start_label(period: AccountingPeriod) -> str:
    return period.starts_on.strftime("%B %Y")


# --- exchange rates ----------------------------------------------------------


def rate_for(entity: FinancialEntity, from_currency: str, date: datetime.date, given=None) -> Decimal:
    """Rate converting from_currency into the entity's base currency."""
    base = entity.primary_currency
    if from_currency == base:
        return Decimal("1")
    if given not in (None, ""):
        return parse_rate(given)
    found = (
        ExchangeRate.objects.filter(family_group=entity.family_group, from_currency=from_currency, to_currency=base, as_of__lte=date)
        .order_by("-as_of")
        .first()
    )
    if found is None:
        raise ValidationPlatformError(
            f"No {from_currency}→{base} exchange rate on or before {date}. Enter the rate used, or record one first."
        )
    return found.rate


def parse_rate(value) -> Decimal:
    try:
        rate = Decimal(str(value))
    except Exception as exc:  # noqa: BLE001
        raise ValidationPlatformError("The exchange rate must be a number.") from exc
    if not rate.is_finite() or rate <= 0 or rate >= Decimal("1e11"):
        raise ValidationPlatformError("The exchange rate must be a positive number.")
    return rate.quantize(Decimal("0.00000001"))


def to_base(amount: Decimal, rate: Decimal) -> Decimal:
    return (amount * rate).quantize(CENT, rounding=ROUND_HALF_UP)


# --- posting -----------------------------------------------------------------


@dataclass
class Line:
    ledger: LedgerAccount
    debit: Decimal = ZERO
    credit: Decimal = ZERO
    currency: str = ""
    original_amount: Decimal | None = None
    rate: Decimal = Decimal("1")
    memo: str = ""


def post(*, entity, date, description, lines: list[Line], actor, source_type="", source_id="", approved_by=None) -> JournalEntry:
    if len(lines) < 2:
        raise ValidationPlatformError("A journal needs at least two lines.")
    total_debit = sum((ln.debit for ln in lines), ZERO)
    total_credit = sum((ln.credit for ln in lines), ZERO)
    if total_debit != total_credit or total_debit <= 0:
        raise ValidationPlatformError(f"Journal does not balance (debits {total_debit}, credits {total_credit}).")
    for ln in lines:
        if ln.ledger.entity_id != entity.id:
            raise ValidationPlatformError("A journal can only use this entity's own accounts.")
        if (ln.debit > 0) == (ln.credit > 0) or ln.debit < 0 or ln.credit < 0:
            raise ValidationPlatformError("Each journal line is either a debit or a credit.")
        if ln.ledger.is_archived:
            raise ValidationPlatformError(f"The account '{ln.ledger.name}' is archived.")
    with transaction.atomic():
        # Lock the entity row so journal numbers stay sequential under concurrency.
        locked = FinancialEntity.all_objects.select_for_update().filter(pk=entity.pk).first()
        if locked is None or locked.is_archived:  # a book being deleted takes this same lock first, so nothing lands in it
            raise ValidationPlatformError("This book has been deleted.")
        # The lines were loaded before the lock: an account deleted meanwhile must not take money either.
        gone = LedgerAccount.objects.filter(id__in=[ln.ledger.id for ln in lines], is_archived=True).first()
        if gone is not None:
            raise ValidationPlatformError(f"The account '{gone.name}' is archived.")
        require_open(entity, date)
        number = (JournalEntry.objects.filter(entity=entity).aggregate(m=Max("number"))["m"] or 0) + 1
        entry = JournalEntry.objects.create(
            entity=entity, number=number, date=date, description=description[:255], source_type=source_type,
            source_id=str(source_id or ""), created_by=actor, approved_by=approved_by,
        )
        JournalLine.objects.bulk_create([
            JournalLine(
                entry=entry, ledger_account=ln.ledger, debit=ln.debit, credit=ln.credit,
                currency=ln.currency or entity.primary_currency,
                original_amount=ln.original_amount if ln.original_amount is not None else (ln.debit or ln.credit),
                exchange_rate=ln.rate, memo=ln.memo[:255],
            )
            for ln in lines
        ])
    return entry


def reverse(entry: JournalEntry, *, actor, reason: str, date: datetime.date | None = None) -> JournalEntry:
    if hasattr(entry, "reversed_by"):
        raise ValidationPlatformError("This journal has already been reversed.")
    if entry.reversal_of_id:
        raise ValidationPlatformError("A reversal can't itself be reversed; record a new entry instead.")
    date = date or timezone.localdate()
    lines = [
        Line(ledger=ln.ledger_account, debit=ln.credit, credit=ln.debit, currency=ln.currency,
             original_amount=ln.original_amount, rate=ln.exchange_rate, memo=ln.memo)
        for ln in entry.lines.select_related("ledger_account")
    ]
    with transaction.atomic():
        reversal = post(entity=entry.entity, date=date, description=f"Reversal of {entry.reference}: {reason}"[:255],
                        lines=lines, actor=actor, source_type="reversal", source_id=str(entry.id))
        reversal.reversal_of = entry
        reversal.save(update_fields=["reversal_of"])
        from . import charges, money_notices

        charges.follow_undo(entry, actor=actor, reason=reason, date=date)  # whatever undoes a payment undoes its charge
        money_notices.undone(entry, reversal, actor, reason)
    return reversal


# --- balances and statements -------------------------------------------------


def _signed(kind: str, debit: Decimal, credit: Decimal) -> Decimal:
    return debit - credit if kind in (K.ASSET, K.EXPENSE) else credit - debit


def balances(entity: FinancialEntity, *, as_of=None, start=None) -> dict:
    """{ledger_account_id: natural-sign balance} from posted journals."""
    q = Q(entry__entity=entity)
    if as_of:
        q &= Q(entry__date__lte=as_of)
    if start:
        q &= Q(entry__date__gte=start)
    rows = JournalLine.objects.filter(q).values("ledger_account_id", "ledger_account__kind").annotate(d=Sum("debit"), c=Sum("credit"))
    return {r["ledger_account_id"]: _signed(r["ledger_account__kind"], r["d"] or ZERO, r["c"] or ZERO) for r in rows}


def native_balance(fin_account: FinancialAccount, *, as_of=None) -> Decimal:
    """Balance in the account's own currency (lines on an account's ledger are
    always in that account's currency)."""
    if not fin_account.ledger_account_id:
        return ZERO
    q = Q(ledger_account_id=fin_account.ledger_account_id)
    if as_of:
        q &= Q(entry__date__lte=as_of)
    signed = Case(When(debit__gt=0, then=F("original_amount")), default=-F("original_amount"),
                  output_field=DecimalField(max_digits=18, decimal_places=2))
    total = money(JournalLine.objects.filter(q).aggregate(t=Sum(signed))["t"] or ZERO)  # SQLite drops the scale
    is_liability = fin_account.account_type in FinancialAccount.LIABILITY_TYPES
    return -total if is_liability else total


def _rows(entity, values: dict, kinds) -> list[dict]:
    out = []
    for la in entity.ledger_accounts.filter(kind__in=kinds).order_by("code"):
        amount = values.get(la.id, ZERO)
        if amount:
            out.append({"id": str(la.id), "code": la.code, "name": la.name, "kind": la.kind, "amount": str(amount)})
    return out


def trial_balance(entity: FinancialEntity, as_of: datetime.date) -> dict:
    q = Q(entry__entity=entity, entry__date__lte=as_of)
    rows = (
        JournalLine.objects.filter(q).values("ledger_account_id", "ledger_account__code", "ledger_account__name", "ledger_account__kind")
        .annotate(d=Sum("debit"), c=Sum("credit")).order_by("ledger_account__code")
    )
    out, td, tc = [], ZERO, ZERO
    for r in rows:
        net = (r["d"] or ZERO) - (r["c"] or ZERO)
        debit, credit = (net, ZERO) if net >= 0 else (ZERO, -net)
        if not net:
            continue
        td, tc = td + debit, tc + credit
        out.append({"code": r["ledger_account__code"], "name": r["ledger_account__name"], "kind": r["ledger_account__kind"],
                    "debit": str(debit), "credit": str(credit)})
    return {"as_of": str(as_of), "currency": entity.primary_currency, "rows": out,
            "total_debit": str(td), "total_credit": str(tc), "balanced": td == tc}


def income_statement(entity: FinancialEntity, start: datetime.date, end: datetime.date) -> dict:
    values = balances(entity, as_of=end, start=start)
    income = _rows(entity, values, [K.INCOME])
    expenses = _rows(entity, values, [K.EXPENSE])
    ti = sum((Decimal(r["amount"]) for r in income), ZERO)
    te = sum((Decimal(r["amount"]) for r in expenses), ZERO)
    return {"start": str(start), "end": str(end), "currency": entity.primary_currency, "basis": "actual (settled only)",
            "income": income, "expenses": expenses, "total_income": str(ti), "total_expenses": str(te),
            "surplus": str(ti - te)}


def balance_sheet(entity: FinancialEntity, as_of: datetime.date) -> dict:
    values = balances(entity, as_of=as_of)
    assets = _rows(entity, values, [K.ASSET])
    liabilities = _rows(entity, values, [K.LIABILITY])
    equity = _rows(entity, values, [K.EQUITY])
    earned = sum((v for la_id, v in values.items() if la_id in _ids(entity, K.INCOME)), ZERO) - sum(
        (v for la_id, v in values.items() if la_id in _ids(entity, K.EXPENSE)), ZERO)
    if earned:
        equity.append({"id": None, "code": "", "name": "Accumulated surplus", "kind": K.EQUITY, "amount": str(earned)})
    ta = sum((Decimal(r["amount"]) for r in assets), ZERO)
    tl = sum((Decimal(r["amount"]) for r in liabilities), ZERO)
    te = sum((Decimal(r["amount"]) for r in equity), ZERO)
    return {"as_of": str(as_of), "currency": entity.primary_currency, "assets": assets, "liabilities": liabilities,
            "equity": equity, "total_assets": str(ta), "total_liabilities": str(tl), "total_equity": str(te),
            "net_worth": str(ta - tl), "balanced": ta == tl + te}


def _ids(entity, kind) -> set:
    return set(entity.ledger_accounts.filter(kind=kind).values_list("id", flat=True))


def category_activity(entity, category: LedgerAccount, start, end) -> Decimal:
    values = balances(entity, as_of=end, start=start)
    return values.get(category.id, ZERO)
