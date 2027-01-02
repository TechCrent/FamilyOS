"""Correcting figures that are already posted to the books: an investment's amount, date, currency and the account it
was paid from; an ordinary record's amount, date, account and category; an opening balance.

The original entry is reversed (never edited or deleted) and the right one posted, in one transaction, with the
ledger's own helpers. If something later depends on it, or the month is closed, it is refused with what to do first.
`plan` checks and fixes the before and after when it is asked; `apply` does it once approved, checking again."""

from __future__ import annotations

import datetime
from decimal import Decimal, InvalidOperation

from django.utils import timezone

from apps.platform.common.exceptions import ValidationPlatformError

from . import changes_checks as chk
from . import changes_money as money
from . import investments as inv_s
from . import charges, keepers, ledger, marks, money_notices
from . import services as fin
from .models import FinancialAccount, Investment, InvestmentActivity, LedgerAccount, Transaction, TransactionRevision

T = Transaction
CORRECTABLE = ("investment", "transaction", "opening_balance", "debt", "debt_repayment")
PLAIN = {"amount": "Amount", "date": "Date", "currency": "Currency", "account_id": "Account", "category_id": "Category",
         "to_amount": "Amount received", "to_account_id": "To account", "paid_from_id": "Paid from",
         "maturity_on": "Maturity date", "first_payout_on": "First interest date"}
OWN_KINDS = (T.Kind.INCOME, T.Kind.EXPENSE, T.Kind.TRANSFER)
WHERE = {T.Kind.CONTRIBUTION: "the contribution", T.Kind.LOAN_DISBURSEMENT: "the loan", T.Kind.LOAN_RECEIVED: "the loan",
         T.Kind.LOAN_REPAYMENT: "the loan", T.Kind.INVESTED: "the investment", T.Kind.INVESTMENT_RETURN: "the investment",
         T.Kind.REIMBURSEMENT: "the payment", T.Kind.DISTRIBUTION: "the payment"}


# --- reading what was typed -------------------------------------------------------------------------------------------


def _amount(value, what="amount") -> Decimal:
    try:
        d = Decimal(str(value).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        raise ValidationPlatformError(f"Give the {what} as a number.") from None
    if not d.is_finite() or abs(d) >= Decimal("1e15"):
        raise ValidationPlatformError(f"Give the {what} as a number.")
    return ledger.money(d)


def _date(value) -> datetime.date:
    return fin._parse_date(value)


def _unknown(changes: dict, allowed) -> None:
    extra = set(changes) - set(allowed)
    if extra:
        raise ValidationPlatformError("Only " + ", ".join(sorted(PLAIN[k].lower() for k in allowed)) + " can be corrected here.")


def _closed(entity, *dates) -> None:
    for d in dates:
        if money.month_closed(entity, d):
            raise ValidationPlatformError(f"{d:%B %Y} is closed. Ask an approver to reopen it first.")


def _acct_name(fa) -> str:
    return keepers.place_label(fa) if fa is not None else "Outside the books"


def _signed_opening(tx) -> Decimal:
    """An opening balance's signed amount: a bank's money in is plus, what is owed on a credit account is plus too."""
    line = tx.journal.lines.filter(ledger_account_id=tx.account.ledger_account_id).first() if tx.journal_id else None
    if line is None:
        return tx.amount
    is_liability = tx.account.account_type in FinancialAccount.LIABILITY_TYPES
    debit = line.debit > 0
    return tx.amount if debit != is_liability else -tx.amount


# --- what can be asked ------------------------------------------------------------------------------------------------


def fields_of(target_type: str, obj) -> list[dict]:
    """The figures that can be corrected, with what they are now, for the form."""
    if target_type in ("debt", "debt_repayment"):
        return []  # family debt: what to do is chosen, not typed (family_debt_changes.py)
    if target_type == "investment":
        return [{"key": "amount", "label": "Amount", "kind": "money", "value": str(obj.amount_invested)},
                {"key": "date", "label": "Date", "kind": "date", "value": str(obj.invested_on)},
                {"key": "currency", "label": "Currency", "kind": "text", "value": obj.currency},
                {"key": "paid_from_id", "label": "Paid from", "kind": "account", "value": str(obj.paid_from_id) if obj.paid_from_id else None,
                 "options": _account_options(obj.entity, outside=True)}]
    if target_type == "opening_balance":
        return [{"key": "amount", "label": "Amount", "kind": "money", "value": str(_signed_opening(obj))},
                {"key": "date", "label": "Date", "kind": "date", "value": str(obj.date)}]
    out = [{"key": "amount", "label": "Amount", "kind": "money", "value": str(obj.amount)},
           {"key": "date", "label": "Date", "kind": "date", "value": str(obj.date)}]
    if obj.kind == T.Kind.CONTRIBUTION:
        out.append({"key": "account_id", "label": "Account", "kind": "account", "value": str(obj.account_id), "options": _account_options(obj.entity)})
    elif obj.kind != T.Kind.TRANSFER:
        out.append({"key": "account_id", "label": "Account", "kind": "account", "value": str(obj.account_id), "options": _account_options(obj.entity)})
        kinds = [LedgerAccount.Kind.INCOME] if obj.kind == T.Kind.INCOME else [LedgerAccount.Kind.EXPENSE]
        out.append({"key": "category_id", "label": "Category", "kind": "category", "value": str(obj.category_id),
                    "options": [{"id": str(c.id), "name": c.name} for c in obj.entity.ledger_accounts.filter(kind__in=kinds, is_archived=False)]})
    else:
        out[0]["label"] = "Amount sent"
        out.append({"key": "account_id", "label": "From account", "kind": "account", "value": str(obj.account_id), "options": _account_options(obj.entity)})
        out.append({"key": "to_account_id", "label": "To account", "kind": "account", "value": str(obj.to_account_id), "options": _account_options(obj.entity)})
        if obj.to_account.currency != obj.account.currency:
            out.append({"key": "to_amount", "label": "Amount received", "kind": "money", "value": str(obj.to_amount or obj.amount)})
    return out


def _account_options(entity, outside=False) -> list[dict]:
    out = [{"id": str(a.id), "name": keepers.place_label(a), "currency": a.currency}
           for main in keepers.main_accounts(entity) for a in keepers.leaves(main) if a.status != FinancialAccount.Status.CLOSED]
    return ([{"id": None, "name": "Outside the books", "currency": ""}] if outside else []) + out


def plan(actor, target_type: str, obj, entity, changes: dict) -> tuple[dict, dict]:
    """(before, after) for what was asked, or a plain reason it can't be corrected. Only what really changes is kept."""
    if not changes:
        raise ValidationPlatformError("Say what is wrong and what it should be.")
    if target_type in ("debt", "debt_repayment"):
        from . import family_debt_changes as fdc

        return fdc.plan(actor, target_type, obj, entity, changes)
    if target_type == "investment":
        before, after = _plan_investment(actor, obj, entity, changes)
    elif target_type == "opening_balance":
        before, after = _plan_opening(actor, obj, entity, changes)
    else:
        before, after = _plan_transaction(actor, obj, entity, changes)
    if not after:
        raise ValidationPlatformError("That's what it says already. Nothing to correct.")
    return before, after


def _diff(before_all: dict, after_all: dict) -> tuple[dict, dict]:
    keys = [k for k in after_all if str(after_all[k]) != str(before_all.get(k))]
    return {k: before_all[k] for k in keys}, {k: after_all[k] for k in keys}


def _plan_investment(actor, inv, entity, ch) -> tuple[dict, dict]:
    _unknown(ch, ("amount", "date", "currency", "paid_from_id"))
    r = inv_s.rights(actor, inv)
    if not r["manage"] and not (inv.paid_from_id and keepers.may_move(actor, inv.paid_from)):
        raise ValidationPlatformError("You need manage access to correct it.")
    if inv.status != Investment.Status.ACTIVE:
        raise ValidationPlatformError("It has been closed. Undo the closing record first.")
    try:
        first = money.first_entry(inv)
    except ValidationPlatformError:
        raise ValidationPlatformError("Money has been added or taken out since it was recorded. Undo those records first (newest first), "
                                      "then correct it.") from None
    if Investment.objects.filter(rolled_from=inv).exists():
        raise ValidationPlatformError("It was rolled over into another investment. Correct that one first.")
    old_fa = inv.paid_from
    now_all = {"amount": str(inv.amount_invested), "date": str(inv.invested_on), "currency": inv.currency,
               "paid_from_id": str(inv.paid_from_id) if inv.paid_from_id else None}
    new_all = dict(now_all)
    if "amount" in ch:
        a = _amount(ch["amount"])
        if a <= 0:
            raise ValidationPlatformError("The amount must be more than zero.")
        new_all["amount"] = str(a)
    if "date" in ch:
        d = _date(ch["date"])
        if d > timezone.localdate():
            raise ValidationPlatformError("The date can't be in the future.")
        new_all["date"] = str(d)
    fa = old_fa
    if "paid_from_id" in ch:
        fa = fin._account(entity, ch["paid_from_id"], "account it was paid from") if ch["paid_from_id"] else None
        new_all["paid_from_id"] = str(fa.id) if fa else None
    if fa is not None:
        keepers.require_move(actor, fa, "record money leaving it")
        new_all["currency"] = fa.currency
    elif "currency" in ch:
        new_all["currency"] = ledger.currency(ch["currency"])
    if old_fa is not None and old_fa.id != getattr(fa, "id", None):
        keepers.require_move(actor, old_fa, "take its money back")
    _closed(entity, first.date, _date(new_all["date"]))
    after_inv = _refigure(inv, Decimal(new_all["amount"]), _date(new_all["date"]))
    if _date(new_all["date"]) > (after_inv.maturity_on or datetime.date.max):
        raise ValidationPlatformError("The date can't be after the maturity date.")
    before, after = _diff(now_all, new_all)
    # What the corrected investment will read afterwards, so the approver sees every figure that will change.
    if "amount" in after or "date" in after:
        for key in ("maturity_on", "first_payout_on", "expected_total"):
            was, will = getattr(inv, key), getattr(after_inv, key)
            if will is not None and was != will:
                before[key], after[key] = (str(was) if was is not None else None), str(will)
    _names(before, after, fa, old_fa)
    return before, after


def _refigure(inv, new_amount: Decimal, new_date: datetime.date):
    """The investment as it will read after the amount and date are corrected (on a copy): a maturity worked out from its term keeps
    the term and moves with the start; so does a first interest date that was worked out. Dates the person typed stay."""
    from copy import copy

    c = copy(inv)
    inv_s._pin_typed(c)  # a figure that was typed stays typed
    old_start = inv_s.im.interest_start(inv)
    c.invested_on = new_date
    if inv.start_on is None and new_date != inv.invested_on:
        im = inv_s.im
        if inv.maturity_from_term and inv.term_days:
            c.maturity_on = im.maturity_from_term(new_date, inv.term_days)
        if inv.payout_frequency in im.MONTHS and inv.first_payout_on == im.first_coupon_date(old_start, inv.payout_frequency, inv.maturity_on):
            c.first_payout_on = im.first_coupon_date(new_date, inv.payout_frequency, c.maturity_on)
    _refit(c, new_amount, inv.amount_invested)
    return c


def _refit(inv, new_amount: Decimal, old_amount: Decimal) -> None:
    """The things worked out from the amount follow the new amount (a bond bought at face keeps its face)."""
    if inv.kind == Investment.Kind.BOND and inv.face_value == old_amount:
        inv.face_value = new_amount
    if inv.return_kind != Investment.ReturnKind.NOT_AGREED and inv.expected_total is not None:
        # A typed total moves by the difference and its own interest, a typed payment in proportion (the schedule reads the money
        # put in); what was worked out is worked out again. Nothing typed is thrown away.
        if inv.typed_total is not None:
            diff = new_amount - old_amount
            inv.typed_total += diff if inv.payout_frequency in inv_s.im.MONTHS else inv_s._adj(inv, diff, inv_s.im.interest_start(inv))
        inv.amount_invested = new_amount
        if inv.kind in inv_s.INTEREST_KINDS:
            inv_s._settle(inv, new_amount)
            return
        # Shares, crypto and the like have no schedule: worked out again when it was worked out, else moved by the difference.
        def worked_out(amount):
            return inv_s.im.expected_total(amount=amount, return_kind=inv.return_kind, return_value=inv.return_value,
                                           start=inv_s.im.interest_start(inv), end=inv.maturity_on)

        again = worked_out(new_amount) if worked_out(old_amount) == inv.expected_total else None
        inv.expected_total = again if again is not None else max(inv.expected_total + new_amount - old_amount, Decimal(0))


def _rescale_shares(inv, old_amount: Decimal, new_amount: Decimal) -> None:
    """Amounts people put in follow the corrected amount in proportion, so they still add up to it."""
    rows = [r for r in inv.investors.all() if r.amount]
    if not rows or old_amount == new_amount or not old_amount:
        return
    used = Decimal(0)
    for i, r in enumerate(rows):
        r.amount = (new_amount - used) if i == len(rows) - 1 and len(rows) == inv.investors.count() else inv_s.im.cents(r.amount * new_amount / old_amount)
        used += r.amount
        r.save(update_fields=["amount"])


def _names(before, after, fa=None, old_fa=None):
    if "paid_from_id" in after:
        before["paid_from"], after["paid_from"] = _acct_name(old_fa), _acct_name(fa)


def _plan_opening(actor, tx, entity, ch) -> tuple[dict, dict]:
    _unknown(ch, ("amount", "date"))
    fa = tx.account
    keepers.require_move(actor, fa, "correct its opening balance")
    if tx.status != T.Status.SETTLED:
        raise ValidationPlatformError("It has already been undone or checked against a statement." if tx.status != T.Status.REVERSED
                                      else "It has already been undone.")
    now_all = {"amount": str(_signed_opening(tx)), "date": str(tx.date)}
    new_all = dict(now_all)
    if "amount" in ch:
        a = _amount(ch["amount"])
        if a == 0:
            raise ValidationPlatformError("The opening balance can't be zero. Undo it instead.")
        new_all["amount"] = str(a)
    if "date" in ch:
        new_all["date"] = str(_date(ch["date"]))
    _closed(entity, tx.date, _date(new_all["date"]))
    before, after = _diff(now_all, new_all)
    return before, after


def _due_of(tx):
    """The contribution a payment was recorded against, when it is one."""
    if tx.kind != T.Kind.CONTRIBUTION or tx.source_type != "contribution_due":
        return None
    from .models import ContributionDue

    return ContributionDue.all_objects.filter(id=tx.source_id).select_related("plan").first() if hasattr(ContributionDue, "all_objects") \
        else ContributionDue.objects.filter(id=tx.source_id).select_related("plan").first()


def _plan_transaction(actor, tx, entity, ch) -> tuple[dict, dict]:
    _unknown(ch, ("amount", "date", "account_id", "category_id", "to_amount", "to_account_id"))
    due = _due_of(tx)
    if tx.kind == T.Kind.LOAN_REPAYMENT:
        raise ValidationPlatformError("A loan repayment can't be corrected: the interest on what follows is worked out from its date and "
                                      "amount. Record any later repayment again after the loan's own record is put right by an approver.")
    if tx.charge_of_id:
        raise ValidationPlatformError(f"This is the charge on {tx.charge_of.reference}. Change it on that record, so the two stay together.")
    if tx.source_type == "deal":
        raise ValidationPlatformError("This came from a deal. Undo it there and record it again, so that stays in step.")
    if tx.kind not in OWN_KINDS and due is None:
        raise ValidationPlatformError(f"This came from {WHERE.get(tx.kind, 'where it was recorded')}. Correct it there, so that stays in step.")
    if due is None and (tx.source_type not in ("", "correction") or hasattr(tx, "payment")):
        raise ValidationPlatformError("This came from a payment, loan or investment. Correct it there, so that stays in step.")
    if tx.status == T.Status.RECONCILED:
        raise ValidationPlatformError("It was checked against a bank statement. Mark it as disputed first, then correct it.")
    if tx.status not in (T.Status.SETTLED, T.Status.DISPUTED):
        raise ValidationPlatformError("Only money that was recorded as happened can be corrected." if tx.status != T.Status.REVERSED
                                      else "It has already been undone.")
    keepers.require_move(actor, tx.account, "correct this")
    if tx.to_account_id:
        if not keepers.may_move(actor, tx.to_account):
            raise ValidationPlatformError(f"{keepers.place_label(tx.to_account)} is kept by someone else, who has to correct this.")
    now_all = {"amount": str(tx.amount), "date": str(tx.date), "account_id": str(tx.account_id),
               "category_id": str(tx.category_id) if tx.category_id else None,
               "to_amount": str(tx.to_amount) if tx.to_amount is not None else None}
    if tx.kind == T.Kind.TRANSFER:
        now_all["to_account_id"] = str(tx.to_account_id)
    new_all = dict(now_all)
    new_fa = tx.account
    if due is not None:
        if set(ch) - {"amount", "date", "account_id"}:
            raise ValidationPlatformError("Only the amount, date and account of a contribution can be corrected.")
        if due.status == "waived":
            raise ValidationPlatformError("This contribution was waived afterwards. Undo that first.")
        if "amount" in ch and _amount(ch["amount"]) > due.amount_due - (due.amount_paid - tx.amount):
            raise ValidationPlatformError(f"That is more than is owed on it ({chk.say(due.amount_due - (due.amount_paid - tx.amount))}).")
        if "account_id" in ch and fin._account(entity, ch["account_id"]).currency != due.plan.currency:
            raise ValidationPlatformError(f"Choose a {due.plan.currency} account.")
    if "amount" in ch:
        a = _amount(ch["amount"])
        if a <= 0:
            raise ValidationPlatformError("The amount must be more than zero.")
        new_all["amount"] = str(a)
    if "date" in ch:
        new_all["date"] = str(_date(ch["date"]))
    if "account_id" in ch:
        new_fa = fin._account(entity, ch["account_id"])
        keepers.require_move(actor, new_fa, "record money there")
        new_all["account_id"] = str(new_fa.id)
    if "category_id" in ch:
        if tx.kind == T.Kind.TRANSFER:
            raise ValidationPlatformError("A transfer has no category.")
        kinds = [LedgerAccount.Kind.INCOME] if tx.kind == T.Kind.INCOME else [LedgerAccount.Kind.EXPENSE]
        new_all["category_id"] = str(fin._category(entity, ch["category_id"], kinds).id)
    if "to_account_id" in ch and tx.kind != T.Kind.TRANSFER:
        raise ValidationPlatformError("Only a transfer has a second account.")
    if tx.kind == T.Kind.TRANSFER:
        _plan_transfer_ends(actor, tx, entity, ch, new_fa, new_all)
    elif "to_amount" in ch:
        raise ValidationPlatformError("Only a transfer between two currencies has an amount received.")
    _closed(entity, tx.date, _date(new_all["date"]))
    before, after = _diff(now_all, new_all)
    if "account_id" in after:
        before["account"], after["account"] = keepers.place_label(tx.account), keepers.place_label(new_fa)
    if "to_account_id" in after:
        before["to_account"], after["to_account"] = keepers.place_label(tx.to_account), keepers.place_label(FinancialAccount.objects.get(id=after["to_account_id"]))
    if "category_id" in after:
        before["category"] = tx.category.name if tx.category_id else ""
        after["category"] = LedgerAccount.objects.get(id=after["category_id"]).name
    return before, after


def _plan_transfer_ends(actor, tx, entity, ch, new_from, new_all) -> None:
    """Either end of a transfer, and what arrives when the two accounts hold different currencies."""
    new_to = tx.to_account
    if "to_account_id" in ch:
        new_to = fin._account(entity, ch["to_account_id"], "account to transfer to")
        keepers.require_move(actor, new_to, "receive money")
        new_all["to_account_id"] = str(new_to.id)
    if new_from.id == new_to.id:
        raise ValidationPlatformError("A transfer needs two different accounts.")
    if new_from.currency == new_to.currency:
        if "to_amount" in ch:
            raise ValidationPlatformError("Both accounts hold the same currency, so there is no separate amount received.")
        new_all["to_amount"] = None
        return
    if "to_amount" in ch:
        new_all["to_amount"] = str(_amount(ch["to_amount"], "amount received"))
    elif tx.to_amount is None or new_from.currency != tx.account.currency or new_to.currency != tx.to_account.currency:
        raise ValidationPlatformError(f"The accounts hold different currencies ({new_from.currency} and {new_to.currency}). Say the amount received.")


# --- carrying it out ---------------------------------------------------------------------------------------------------


def apply(change, requester, obj, entity, approver) -> dict:
    """Reverse the original and post the right entry, in one go. Raises, undoing all of it, if anything is no longer right."""
    if change.target_type in ("debt", "debt_repayment"):
        from . import family_debt_changes as fdc

        return fdc.apply(change, requester, obj, entity, approver)
    before, after = plan(requester, change.target_type, obj, entity, _asked(change))
    if before != change.before or after != change.after:
        raise ValidationPlatformError("The books changed after it was asked. Ask again if you still want it.")
    if change.target_type == "investment":
        carry_out = lambda: _apply_investment(change, requester, obj, after)  # noqa: E731
    elif change.target_type == "opening_balance":
        carry_out = lambda: _apply_opening(change, requester, obj, after)  # noqa: E731
    else:
        carry_out = lambda: _apply_transaction(change, requester, obj, after, approver)  # noqa: E731
    with money_notices.quiet():  # one notice for the correction, not one for each side of it
        done = carry_out()
    money_notices.corrected(done, requester, change)
    return done


def _asked(change) -> dict:
    """What was typed, as plan() reads it again."""
    skip = {"account", "category", "paid_from", "expected_total", "to_account", "maturity_on", "first_payout_on"}
    return {k: v for k, v in change.after.items() if k not in skip and not (k == "to_amount" and v is None)}


def _apply_transaction(change, requester, tx, after, approver) -> dict:
    from .services import _post_tx

    tx = T.objects.select_for_update().get(pk=tx.pk)
    entity = tx.entity
    old_journal = tx.journal
    charge = charges.kept(tx)
    reason = f"Corrected: {change.reason}"
    tx.reversal_journal = ledger.reverse(old_journal, actor=requester, reason=reason, date=old_journal.date)
    tx.status, tx.status_reason = T.Status.REVERSED, reason[:500]
    tx.save(update_fields=["reversal_journal", "status", "status_reason", "updated_at"])
    due = _due_of(tx)
    if due is not None:  # the amount owed follows: take the old payment off, record the right one
        fin._unwind_contribution(tx)
        due.refresh_from_db()
        new = fin._record_due_payment(actor=requester, due=due, amount=after.get("amount", tx.amount), date=after.get("date", tx.date),
                                      account_id=after.get("account_id", tx.account_id), external_reference=tx.external_reference)
        marks.carry(tx, new, replace=True)  # what was marked on the record it replaces is what counts
        charges.again(charge, new, requester)
        TransactionRevision.objects.create(transaction=tx, actor=requester, action="corrected", reason=change.reason,
                                           changes={k: [change.before.get(k), v] for k, v in after.items()})
        return {"new_transaction": str(new.id), "reversal_journal": str(tx.reversal_journal_id)}
    fa = FinancialAccount.objects.get(id=after.get("account_id", tx.account_id))
    date = _date(after.get("date", tx.date))
    same_day = date == tx.date  # the rate it was recorded with (perhaps typed) stays unless its day or currency changed
    new = T.objects.create(
        entity=entity, kind=tx.kind, status=T.Status.SETTLED, date=date, amount=Decimal(after.get("amount", tx.amount)), currency=fa.currency,
        exchange_rate=ledger.rate_for(entity, fa.currency, date, tx.exchange_rate if same_day and fa.currency == tx.currency else None),
        description=tx.description, account=fa,
        to_account_id=after.get("to_account_id", tx.to_account_id), to_amount=Decimal(after["to_amount"]) if after.get("to_amount") else None,
        to_exchange_rate=tx.to_exchange_rate,
        category_id=after.get("category_id", tx.category_id), counterparty=tx.counterparty, external_reference=tx.external_reference,
        document_id=tx.document_id, created_by=requester, source_type="correction", source_id=str(tx.id))
    if new.kind == T.Kind.TRANSFER:
        kept = tx.to_exchange_rate if same_day and tx.to_account and tx.to_account.currency == new.to_account.currency else None
        new.to_exchange_rate = ledger.rate_for(entity, new.to_account.currency, date, kept)
        if new.to_account.currency == fa.currency:
            new.to_amount = None
        elif new.to_amount is None:
            new.to_amount = tx.to_amount
        new.save(update_fields=["to_exchange_rate", "to_amount"])
    _post_tx(new, requester, approved_by=approver)
    marks.carry(tx, new, replace=True)
    charges.again(charge, new, requester)
    TransactionRevision.objects.create(transaction=tx, actor=requester, action="corrected", reason=change.reason,
                                       changes={k: [change.before.get(k), v] for k, v in after.items()})
    return {"new_transaction": str(new.id), "reversal_journal": str(tx.reversal_journal_id)}


def _apply_opening(change, requester, tx, after) -> dict:
    tx = T.objects.select_for_update().get(pk=tx.pk)
    reason = f"Corrected: {change.reason}"
    tx.reversal_journal = ledger.reverse(tx.journal, actor=requester, reason=reason, date=tx.journal.date)
    tx.status, tx.status_reason = T.Status.REVERSED, reason[:500]
    tx.save(update_fields=["reversal_journal", "status", "status_reason", "updated_at"])
    date = _date(after.get("date", tx.date))
    amount = Decimal(after.get("amount", change.before.get("amount")))
    new = fin.set_opening_balance(actor=requester, fin_account=tx.account, amount=amount, date=date,
                                  rate=tx.exchange_rate if date == tx.date else None)
    TransactionRevision.objects.create(transaction=tx, actor=requester, action="corrected", reason=change.reason,
                                       changes={k: [change.before.get(k), v] for k, v in after.items()})
    return {"new_transaction": str(new.id), "reversal_journal": str(tx.reversal_journal_id)}


def _apply_investment(change, requester, inv, after) -> dict:
    inv = Investment.objects.select_for_update().get(pk=inv.pk)
    old_amount = inv.amount_invested
    first = money.first_entry(inv)
    info = money.take_back(inv, requester, f"Corrected: {change.reason}")
    charge = info["charge"]
    amount = Decimal(after.get("amount", old_amount))
    if "paid_from_id" in after:
        inv.paid_from = FinancialAccount.objects.get(id=after["paid_from_id"]) if after["paid_from_id"] else None
    inv.currency = after.get("currency", inv.currency)
    inv_s._pin_typed(inv)
    inv.invested_on = _date(after.get("date", inv.invested_on))
    for key in ("maturity_on", "first_payout_on"):  # worked out from the old date: they move with it
        if key in after:
            setattr(inv, key, _date(after[key]))
    start = inv_s.im.interest_start(inv)
    if inv.term_days and not inv.maturity_from_term and inv.maturity_on and inv.maturity_on > start:
        inv.term_days = (inv.maturity_on - start).days  # a maturity date the person gave stays; the term follows it
    _refit(inv, amount, old_amount)
    inv.amount_invested = amount
    _rescale_shares(inv, old_amount, amount)
    inv.save()
    qty = first.quantity
    new = money.post_first(inv, requester, amount=amount, date=inv.invested_on, fa=inv.paid_from, note="Corrected",
                           asset=first.asset, quantity=qty)
    charges.again(charge, new.transaction, requester)
    fin._event(inv.entity, requester, "investment_corrected", f"Investment {inv.reference}: figures corrected", inv)
    people = [a for p in inv.investors.select_related("person") for a in fin.accounts_of(p.person)]
    fin._notify([p for p in people if p.id != requester.id], inv.entity, f"{inv.name}: figures corrected",
                "Open it to see what changed.", inv)
    return {"new_activity": str(new.id), "reversed_activity": info["activity"]}


# --- showing it ---------------------------------------------------------------------------------------------------------


def _show(key: str, value, currency: str) -> str:
    if value in (None, ""):
        return "None"
    if key in ("amount", "to_amount", "expected_total"):
        return f"{currency} {chk.say(value)}".strip()
    if key in ("date", "maturity_on", "first_payout_on"):
        d = datetime.date.fromisoformat(str(value))
        return f"{d.day} {d:%b %Y}"
    return str(value)


def rows(change) -> list[dict]:
    """Old and new side by side, in words. Amounts with commas."""
    if change.target_type in ("debt", "debt_repayment"):
        from . import family_debt_changes as fdc

        return fdc.rows(change)
    cur = ""
    if change.target_type == "investment":
        cur = change.after.get("currency") or change.before.get("currency") or ""
    ent = change.entity_ref
    if not cur and ent:
        from .models import FinancialEntity

        e = FinancialEntity.all_objects.filter(id=ent).first()
        cur = e.primary_currency if e else ""
    if change.target_type in ("transaction", "opening_balance"):
        t = T.objects.filter(id=change.target_id).select_related("account").first()
        cur = t.account.currency if t else cur
    skip = {"account_id", "category_id", "paid_from_id", "to_account_id"}
    out = []
    for key in change.after:
        if key in skip or (key == "to_amount" and change.after[key] is None):  # one currency: what leaves is what arrives
            continue
        label = {"account": "Account", "category": "Category", "paid_from": "Paid from", "to_account": "To account", "expected_total": "Expected back"}.get(key) or PLAIN.get(key, key)
        out.append({"key": key, "label": label, "before": _show(key, change.before.get(key), cur), "after": _show(key, change.after.get(key), cur)})
    return out
