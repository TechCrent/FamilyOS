"""The journals a deal writes in its book, when we hold the money. Every journal balances by itself, so the book balances
after each step and after each undo.

    put in by us      Dr Deals in progress     Cr the account the money left
    put in by partner Dr Deals in progress     Cr Held for partners       (their money is in the deal, and we owe it to them)
    cost we paid      Dr Deals in progress     Cr the account
    money back        Dr the account           Cr Deals in progress
    closing, profit   Dr Deals in progress     Cr Held for partners (their profit)   Cr income (ours)
    closing, loss     Dr expense (ours)        Dr Held for partners (their loss)     Cr Deals in progress
    share paid        Dr Held for partners     Cr the account the money left

After the closing journal, "Deals in progress" is nil, and Held for partners is exactly what each partner is still owed.
Worked example: 12,000 + 6,000 in, 24,000 back, equal split: closing is Dr Deals in progress 6,000, Cr Held 3,000, Cr
income 3,000; then 9,000 is paid out of Held. Money moves only through the account the deal names; nothing is posted to a
book that isn't the deal's own."""

from __future__ import annotations

from decimal import Decimal

from apps.departments.finance import ledger
from apps.departments.finance.ledger import Line
from apps.platform.common.exceptions import ValidationPlatformError

from .models import DealMove

ZERO = Decimal("0")
K = DealMove.Kind
TOUCHES_CASH = {K.PUT_IN: "ours", K.COST: "always", K.MONEY_BACK: "always", K.SHARE_PAID: "always"}


def moves_cash(kind: str, partner) -> bool:
    """Does this move take money out of, or put money into, one of our accounts?"""
    rule = TOUCHES_CASH.get(kind)
    return rule == "always" or (rule == "ours" and (partner is None or partner.ours))


def _line(account, amount, *, debit: bool, currency: str) -> Line:
    return Line(account, debit=amount if debit else ZERO, credit=ZERO if debit else amount, currency=currency, original_amount=amount)


def _income(entity):
    ledger.ensure_chart(entity)
    return entity.ledger_accounts.filter(code="4100", is_archived=False).first() or ledger.system_account(entity, "investment_income")


def check_book(deal, account=None) -> None:
    """One currency per deal: its book and its account are kept in it."""
    entity = deal.entity
    if entity is None or deal.account_id is None:
        raise ValidationPlatformError("Choose the book and the account this deal uses first.")
    check_owner(deal)
    if entity.primary_currency != deal.currency:
        raise ValidationPlatformError(f"This deal is in {deal.currency}, so it needs a book kept in {deal.currency}.")
    for fa in (deal.account, account):
        if fa is not None and (fa.currency != deal.currency or fa.is_multi):
            raise ValidationPlatformError(f"Use one {deal.currency} account for this deal's money.")


def check_owner(deal) -> None:
    """A private deal's money is only ever in its owner's book, a family one's never in anybody's own. Asked again at every post: the book
    may have changed hands, or been made private, since it was chosen."""
    if deal.entity.owner_person_id != (deal.owner_person_id if deal.ownership == "private" else None):
        raise ValidationPlatformError("Its book now belongs to someone else, so nothing can be recorded in it. Choose another book for this deal.")


def lines_for(deal, move) -> list[Line]:
    entity, cur, amount = deal.entity, deal.currency, move.amount
    dip, held = ledger.system_account(entity, "deals_in_progress"), ledger.system_account(entity, "held_for_partners")
    cash = ledger.ledger_for(move.account) if move.account_id else None
    if move.kind in (K.PUT_IN, K.COST):
        credit = cash if moves_cash(move.kind, move.partner) else held
        return [_line(dip, amount, debit=True, currency=cur), _line(credit, amount, debit=False, currency=cur)]
    if move.kind == K.MONEY_BACK:
        return [_line(cash, amount, debit=True, currency=cur), _line(dip, amount, debit=False, currency=cur)]
    if move.kind == K.SHARE_PAID:
        return [_line(held, amount, debit=True, currency=cur), _line(cash, amount, debit=False, currency=cur)]
    raise ValidationPlatformError("That can't be posted.")


def settle_lines(deal, figures: dict) -> list[Line]:
    """The closing journal from the agreed figures. Empty when the deal ended exactly even."""
    entity, cur = deal.entity, deal.currency
    dip, held = ledger.system_account(entity, "deals_in_progress"), ledger.system_account(entity, "held_for_partners")
    profit = Decimal(figures["profit"])
    ours = sum((Decimal(r["share"]) for r in figures["sides"] if r["ours"]), ZERO)
    theirs = sum((Decimal(r["share"]) for r in figures["sides"] if not r["ours"]), ZERO)
    out: list[Line] = []
    if profit > 0:
        out.append(_line(dip, profit, debit=True, currency=cur))
        if theirs:
            out.append(_line(held, theirs, debit=False, currency=cur))
        if ours:
            out.append(_line(_income(entity), ours, debit=False, currency=cur))
    elif profit < 0:
        out.append(_line(dip, -profit, debit=False, currency=cur))
        if theirs:
            out.append(_line(held, -theirs, debit=True, currency=cur))
        if ours:
            out.append(_line(ledger.system_account(entity, "investment_losses"), -ours, debit=True, currency=cur))
    return out


def carried_lines(deal, in_deal: Decimal, owed: Decimal) -> list[Line]:
    """A new owner's book takes the deal over as it stands: what is in it, and what partners are owed. The last owner's book is theirs
    and is left as it was."""
    entity, cur = deal.entity, deal.currency
    rows = [(ledger.system_account(entity, "deals_in_progress"), in_deal), (ledger.system_account(entity, "held_for_partners"), -owed),
            (ledger.system_account(entity, "opening_equity"), owed - in_deal)]
    return [_line(acct, abs(v), debit=v > 0, currency=cur) for acct, v in rows if v]


TX_KINDS = {K.PUT_IN: "invested", K.COST: "invested", K.MONEY_BACK: "investment_return", K.SHARE_PAID: "distribution"}


def post_move(deal, move, actor) -> None:
    """Post one move. When money goes through an account it is also an ordinary money record of that book, so the money history, the
    figures, statement checks and notices of money leaving all count it. It is never income or a cost: the closing decides that."""
    from apps.departments.finance import services as fin
    from apps.departments.finance.keepers import posted
    from apps.departments.finance.models import Transaction

    words = WORDS[move.kind]
    move.journal = post(deal, move, actor, lines_for(deal, move), words)
    if not moves_cash(move.kind, move.partner):
        return
    share = move.kind == K.SHARE_PAID
    tx = Transaction.objects.create(
        entity=deal.entity, kind=TX_KINDS[move.kind], status=Transaction.Status.SETTLED, date=move.date, amount=move.amount, currency=deal.currency,
        exchange_rate=ledger.rate_for(deal.entity, deal.currency, move.date), description=f"{words}: {deal.name}"[:255], account=move.account,
        category=ledger.system_account(deal.entity, "held_for_partners") if share else None, journal=move.journal,
        counterparty=(partner_name(move.partner) if share else "")[:255], created_by=move.recorded_by or actor, source_type="deal", source_id=str(deal.id))
    move.transaction = tx
    posted(tx, actor)
    fin._check_large_payment(tx)


def partner_name(partner) -> str:
    from .money import name_of

    return name_of(partner) if partner is not None else ""


def undo_move(move, actor, reason: str):
    """The opposite journal; the money record says it was reversed and why."""
    from apps.departments.finance.models import Transaction

    tx = Transaction.objects.select_for_update(of=("self",)).filter(pk=move.transaction_id).first() if move.transaction_id else None
    if tx is not None and tx.status == Transaction.Status.RECONCILED:
        raise ValidationPlatformError("It was checked against a bank statement. Mark it as disputed in Finance first, then undo it.")
    journal = ledger.reverse(move.journal, actor=actor, reason=reason)
    if tx is not None:
        tx.reversal_journal, tx.status, tx.status_reason = journal, Transaction.Status.REVERSED, reason
        tx.save(update_fields=["reversal_journal", "status", "status_reason", "updated_at"])
    return journal


def post(deal, move, actor, lines: list[Line], words: str):
    check_owner(deal)
    return ledger.post(entity=deal.entity, date=move.date, description=f"{words}: {deal.name}"[:255], lines=lines, actor=actor,
                       source_type="deal", source_id=deal.id)


WORDS = {K.PUT_IN: "Put into a deal", K.COST: "Cost of a deal", K.MONEY_BACK: "Money back from a deal", K.SHARE_PAID: "Share of a deal paid out",
         K.SETTLE: "Deal closed", K.CARRIED: "Deal brought over"}
