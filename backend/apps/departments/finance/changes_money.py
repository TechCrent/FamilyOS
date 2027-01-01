"""An investment's first entry, which `investments._reverse` refuses to undo: taking its money back out of the
books and putting it in again (for a mistaken investment that is deleted, restored, or corrected).

Nothing posted is edited: the original journal is reversed with the ledger's own reverse(), dated the day of the
entry so the books read right on every date in between, and a fresh journal is posted for what is right."""

from __future__ import annotations

from decimal import Decimal

from django.utils import timezone

from apps.platform.common.exceptions import ValidationPlatformError

from . import changes_checks as chk
from . import investments as inv_s
from . import charges, ledger
from .models import AccountingPeriod, FinancialAccount, InvestmentActivity, Transaction

A = InvestmentActivity.Kind


def first_entry(inv) -> InvestmentActivity:
    live = chk.live_money_records(inv)
    if len(live) != 1 or live[0].kind != A.INVESTED:
        raise ValidationPlatformError("Money has been added or taken out since. Undo those records first, newest first.")
    return live[0]


def month_closed(entity, date) -> bool:
    return AccountingPeriod.objects.filter(entity=entity, starts_on=date.replace(day=1), status=AccountingPeriod.Status.CLOSED).exists()


def take_back(inv, actor, reason: str) -> dict:
    """Reverse the first entry and zero the investment's cost. Returns what is needed to put it back."""
    first = first_entry(inv)
    if month_closed(inv.entity, first.date):
        raise ValidationPlatformError(f"{first.date:%B %Y} is closed. Ask an approver to reopen it first.")
    charge = charges.kept(first.transaction)
    undone = ledger.reverse(first.journal, actor=actor, reason=reason, date=first.date) if first.journal_id else None
    if first.transaction_id:
        Transaction.objects.filter(id=first.transaction_id).update(status=Transaction.Status.REVERSED, status_reason=reason[:250],
                                                                  reversal_journal=undone)
    rev = InvestmentActivity.objects.create(investment=inv, kind=A.REVERSAL, date=timezone.localdate(), amount=first.amount, note=reason[:255],
                                            reverses=first, recorded_by=actor)
    inv.capital, inv.capital_base = Decimal("0.00"), Decimal("0.00")
    inv.save(update_fields=["capital", "capital_base", "updated_at"])
    return {"activity": str(first.id), "reversal": str(rev.id), "amount": str(first.amount), "date": str(first.date),
            "account": str(first.account_id) if first.account_id else None, "asset": first.asset,
            "quantity": str(first.quantity) if first.quantity is not None else None, "charge": charge}


def post_first(inv, actor, *, amount: Decimal, date, fa, note: str, asset="", quantity=None) -> InvestmentActivity:
    """Put the money in again: a new first entry for what is right."""
    if month_closed(inv.entity, date):
        raise ValidationPlatformError(f"{date:%B %Y} is closed. Ask an approver to reopen it first.")
    tx, journal, base = inv_s._money_in(actor, inv, amount=amount, date=date, fa=fa, what="Invested")
    inv.capital, inv.capital_base = amount, base
    inv.save(update_fields=["capital", "capital_base", "updated_at"])
    return InvestmentActivity.objects.create(
        investment=inv, kind=A.INVESTED, date=date, amount=amount, account=fa, asset=asset, capital_base=base,
        quantity=quantity if asset else None, price=(amount / quantity) if asset and quantity else None,
        transaction=tx, journal=journal, recorded_by=actor, note=note[:255])


def put_back(inv, actor, info: dict) -> None:
    """Undo take_back after a restore: the same money goes in again, from the same account."""
    fa = None
    if info.get("account"):
        fa = FinancialAccount.objects.filter(id=info["account"], entity=inv.entity).first()
        if fa is None:
            raise ValidationPlatformError("The account the money came from has been deleted. Restore it first.")
    qty = Decimal(info["quantity"]) if info.get("quantity") else None
    row = post_first(inv, actor, amount=Decimal(info["amount"]), date=chk_date(info["date"]), fa=fa, note="Put back when it was restored",
               asset=info.get("asset") or "", quantity=qty)
    charges.again(info.get("charge"), row.transaction, actor)


def chk_date(value):
    import datetime

    return datetime.date.fromisoformat(value)
