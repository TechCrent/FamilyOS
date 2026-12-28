"""'Add to my book' for debts between people: the person's own choice, once per debt or repayment and per side.

Lending or borrowing is not income or spending. It posts the way loans do (Loans given / Loans taken against the account), in the
person's own personal book only. If that entry is later reversed, it may be added again."""

from __future__ import annotations

from django.db import transaction

from apps.platform.common.exceptions import ValidationPlatformError

from . import debts as d
from . import ledger, services
from .keepers import require_move
from .ledger import Line
from .models import FinancialAccount, FinancialEntity, Transaction
from .models_debts import DebtRepayment, PersonDebt

T = Transaction.Kind
GONE = (Transaction.Status.REVERSED, Transaction.Status.CANCELLED)


def own_book(account, family_group) -> FinancialEntity | None:
    return FinancialEntity.objects.filter(
        family_group=family_group, entity_type=FinancialEntity.EntityType.PERSON, owner_person_id=account.person_id,
        is_archived=False, status=FinancialEntity.Status.ACTIVE).first()


def book_shared(account, family_group) -> bool:
    """Whether anyone besides the owner has access to the person's own book now (a grant that hasn't ended)."""
    book = own_book(account, family_group)
    return book is not None and services.active_grants(book).exclude(account=account).exists()


def own_places(account, family_group) -> list[dict]:
    """The accounts in the person's own book they may put this in (for the picker)."""
    book = own_book(account, family_group)
    if book is None:
        return []
    rows = FinancialAccount.objects.filter(entity=book, is_archived=False, status=FinancialAccount.Status.ACTIVE).order_by("name")
    return [{"id": str(a.id), "name": a.name, "currency": a.currency} for a in rows if not a.is_multi]


def _link_name(side: str, repayment) -> str:
    prefix = "lender" if side == d.LENDER else "borrower"
    return f"{prefix}_book_tx"


def _kind_and_lines(debt, side, repayment, fa, book, amount, rate):
    """What goes in the book: the loan itself, or a part paid back, from this side."""
    cash, native = ledger.ledger_for(fa), {"currency": fa.currency, "original_amount": amount, "rate": rate}
    base = ledger.to_base(amount, rate)
    given, taken = ledger.system_account(book, "loans_receivable"), ledger.system_account(book, "loans_payable")
    if repayment is None and side == d.LENDER:
        return T.LOAN_DISBURSEMENT, [Line(given, debit=base, **native), Line(cash, credit=base, **native)]
    if repayment is None:
        return T.LOAN_RECEIVED, [Line(cash, debit=base, **native), Line(taken, credit=base, **native)]
    if side == d.LENDER:
        return T.LOAN_REPAYMENT, [Line(cash, debit=base, **native), Line(given, credit=base, **native)]
    return T.LOAN_REPAYMENT, [Line(taken, debit=base, **native), Line(cash, credit=base, **native)]


def add_to_my_book(*, actor, family_group, debt_id, account_id, repayment_id=None):
    """Put the debt (or one confirmed repayment) into the actor's own personal book, from one of their accounts."""
    d.check_actor(actor, family_group)
    with transaction.atomic():
        debt = d.get_debt(actor, family_group, debt_id, lock=True)
        side = d.side_of(actor, debt)
        repayment = None
        if repayment_id:
            repayment = debt.repayments.select_for_update().filter(id=repayment_id).first()
            if repayment is None:
                raise ValidationPlatformError("That payment isn't on this debt.")
            if repayment.forgiven:
                raise ValidationPlatformError("Nothing moved when a part was forgiven, so there is nothing to add.")
            if repayment.status != DebtRepayment.Status.CONFIRMED:
                raise ValidationPlatformError("Add a payment once it is confirmed.")
        elif debt.status in (PersonDebt.Status.WAITING, PersonDebt.Status.DECLINED, PersonDebt.Status.WITHDRAWN):
            raise ValidationPlatformError("Add it once the debt is agreed.")
        target = repayment or debt
        field = _link_name(side, repayment)
        linked = getattr(target, field)
        if linked is not None and linked.status not in GONE:
            raise ValidationPlatformError("It is already in your book.")
        book = own_book(actor, family_group)
        if book is None:
            raise ValidationPlatformError("You have no personal book yet.")
        fa = services._account(book, account_id, "account")
        require_move(actor, fa, "record money there")
        if fa.currency != debt.currency:
            raise ValidationPlatformError(f"Choose a {debt.currency} account.")
        amount = repayment.amount if repayment else debt.amount
        when = repayment.paid_on if repayment else debt.happened_on
        rate = ledger.rate_for(book, fa.currency, when)
        kind, lines = _kind_and_lines(debt, side, repayment, fa, book, amount, rate)
        tx = _post(actor, book, fa, kind, when, amount, rate, lines, debt, side)
        setattr(target, field, tx)
        target.save(update_fields=[field, "updated_at"])
    return tx


def _post(actor, book, fa, kind, when, amount, rate, lines, debt, side):
    other = d.other_name(debt, actor)
    words = f"Lent to {other}" if side == d.LENDER else f"Borrowed from {other}"
    tx = Transaction.objects.create(entity=book, kind=kind, status=Transaction.Status.SETTLED, date=when, amount=amount,
                                    currency=fa.currency, exchange_rate=rate, description=f"{words}: {debt.reason}"[:255], account=fa,
                                    counterparty=other[:255], created_by=actor, source_type="debt", source_id=str(debt.id))
    tx.journal = ledger.post(entity=book, date=when, description=tx.description, lines=lines, actor=actor, source_type="debt",
                             source_id=debt.id)
    tx.save(update_fields=["journal"])
    return tx


def book_state(debt, side, repayment=None) -> bool:
    """Whether this side has it in a book now (a reversed entry doesn't count)."""
    linked = getattr(repayment or debt, _link_name(side, repayment))
    return linked is not None and linked.status not in GONE
