"""Repayments and forgiving, for debts between people (see debts.py for the rules every step here keeps).

A repayment never takes more than `debts.room`: what is left, less what is already waiting for the lender's yes."""

from __future__ import annotations

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.platform.common.exceptions import ValidationPlatformError

from . import debts as d
from . import ledger
from .models_debts import DebtRepayment, PersonDebt

R, S = DebtRepayment.Status, PersonDebt.Status


def _require_open(debt):
    if debt.status != S.AGREED:
        raise ValidationPlatformError("This debt isn't open for payments.")
    return debt


def _amount_within(debt, amount):
    amount = ledger.positive(amount)
    free = d.room(debt)
    if amount > free:
        waiting = d.waiting(debt)
        extra = f", with {d.amount_text(debt, waiting)} already waiting for a yes" if waiting else ""
        raise ValidationPlatformError(f"That is more than the {d.amount_text(debt, max(free, 0))} that can still be recorded{extra}.")
    return amount


def _existing(debt, key):
    return debt.repayments.filter(client_key=key).first() if key else None


def repay(*, actor, family_group, debt_id, amount, paid_on=None, note="", client_key=None) -> DebtRepayment:
    """A part paid back. The lender's own record counts at once; the borrower's waits for the lender's yes."""
    d.check_actor(actor, family_group)
    key = d.key_of(client_key)
    try:
        with transaction.atomic():
            debt = d.get_debt(actor, family_group, debt_id, lock=True)
            if (done := _existing(debt, key)) is not None:
                return done
            _require_open(debt)
            amount = _amount_within(debt, amount)
            when = d.date_of(paid_on, "date") if paid_on else timezone.localdate()
            if when > timezone.localdate():
                raise ValidationPlatformError("The date can't be in the future.")
            counts_now = d.side_of(actor, debt) == d.LENDER or bool(debt.outside_name)
            row = DebtRepayment.objects.create(
                debt=debt, amount=amount, paid_on=when, note=(note or "").strip()[:255], recorded_by=actor, client_key=key,
                status=R.CONFIRMED if counts_now else R.WAITING)
            who = actor.person.display_name
            d.event(debt, actor, f"{who} recorded {d.amount_text(debt, amount)} paid back" + ("." if counts_now else ", waiting for a yes."))
            if counts_now:
                d.resettle(debt)
    except IntegrityError:
        if key and (done := DebtRepayment.objects.filter(debt_id=debt_id, client_key=key).first()):
            return done
        raise
    if not debt.outside_name:
        _tell_repayment(actor, debt, row)
    return row


def _tell_repayment(actor, debt, row) -> None:
    who, money = actor.person.display_name, d.amount_text(debt, row.amount)
    if row.status == R.WAITING:
        d.tell(debt.lender, debt, f"{who} says they paid you {money}", "Say yes if you got it.", asks=True)
    else:
        d.tell(debt.borrower, debt, f"{who} recorded {money} paid back by you", d.amount_text(debt, d.left(debt)) + " left")


def _waiting_row(debt, repayment_id) -> DebtRepayment:
    row = debt.repayments.select_for_update().filter(id=repayment_id, status=R.WAITING, forgiven=False).first()
    if row is None:
        raise ValidationPlatformError("This isn't waiting for an answer any more.")
    return row


def answer_repayment(*, actor, family_group, debt_id, repayment_id, accept: bool, reason="") -> DebtRepayment:
    """The lender says yes (it counts) or no, with a reason."""
    d.check_actor(actor, family_group)
    with transaction.atomic():
        debt = d.get_debt(actor, family_group, debt_id, lock=True)
        if d.side_of(actor, debt) != d.LENDER:
            raise ValidationPlatformError("Only the person who lent it can answer.")
        row = _waiting_row(debt, repayment_id)
        reason = (reason or "").strip()
        if not accept and not reason:
            raise ValidationPlatformError("Say why, so they know what to do.")
        if accept and row.amount > d.left(debt):
            raise ValidationPlatformError("That is more than is left now. Say no, and they can record what is right.")
        row.status, row.decided_reason = (R.CONFIRMED if accept else R.REFUSED), reason[:255]
        row.save(update_fields=["status", "decided_reason", "updated_at"])
        who = actor.person.display_name
        d.event(debt, actor, f"{who} confirmed {d.amount_text(debt, row.amount)}." if accept
                else f"{who} did not agree to {d.amount_text(debt, row.amount)}: {reason}")
        d.resettle(debt)
    d.tell(debt.borrower, debt, f"{actor.person.display_name} {'confirmed' if accept else 'did not agree to'} "
           f"{d.amount_text(debt, row.amount)}", "" if accept else reason)
    return row


def withdraw_repayment(*, actor, family_group, debt_id, repayment_id) -> DebtRepayment:
    """The borrower takes back a payment still waiting."""
    d.check_actor(actor, family_group)
    with transaction.atomic():
        debt = d.get_debt(actor, family_group, debt_id, lock=True)
        row = _waiting_row(debt, repayment_id)
        if row.recorded_by_id != actor.id:
            raise ValidationPlatformError("Only whoever recorded it can take it back.")
        row.status = R.WITHDRAWN
        row.save(update_fields=["status", "updated_at"])
        d.event(debt, actor, f"{actor.person.display_name} took back {d.amount_text(debt, row.amount)}.")
    d.tell(debt.lender, debt, f"{actor.person.display_name} took back a payment they had recorded", "")
    return row


def forgive(*, actor, family_group, debt_id, amount=None, note="", client_key=None) -> DebtRepayment:
    """The lender lets go of all or part. It can't be undone, so the same request sent twice counts once."""
    d.check_actor(actor, family_group)
    key = d.key_of(client_key)
    with transaction.atomic():
        debt = d.get_debt(actor, family_group, debt_id, lock=True)
        if (done := _existing(debt, key)) is not None:
            return done
        _require_open(debt)
        if d.side_of(actor, debt) != d.LENDER:
            raise ValidationPlatformError("Only the person who lent it can forgive it.")
        amount = _amount_within(debt, amount if amount not in (None, "") else d.room(debt))
        row = DebtRepayment.objects.create(debt=debt, amount=amount, paid_on=timezone.localdate(), forgiven=True,
                                           note=(note or "").strip()[:255], recorded_by=actor, status=R.CONFIRMED, client_key=key)
        d.event(debt, actor, f"{actor.person.display_name} forgave {d.amount_text(debt, amount)}.")
        d.resettle(debt)
    if not debt.outside_name:
        d.tell(debt.borrower, debt, f"{actor.person.display_name} forgave {d.amount_text(debt, amount)} of what you owed",
               d.amount_text(debt, d.left(debt)) + " left")
    return row
