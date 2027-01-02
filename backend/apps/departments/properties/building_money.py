"""Paying for building work, against costs that were agreed first (building.py).

  - A payment is never more than is left of its cost: what is asked for plus what is paid (and waiting for its account's keeper) is
    counted, with the cost locked, so a second tap or two people at once can't pay it twice or past the cost.
  - Someone with the property's money access and the right to record in its book pays at once: a finance Transaction through
    `area_money_records` (the keeper's rules, closed months, large payments and notices are Finance's own), out to the book's asset
    "Property and building", never a running cost. Anyone else who plans the work only ASKS: the payment waits for whoever keeps the
    property's money, who pays or turns it down with a reason. Paying needs no second approval.
  - A payment that is waiting for its account's keeper counts as spoken for; once the keeper says no it counts for nothing and the
    money is left again. Undo is only from here, through the opposite journal; Finance refuses to reverse such a record itself.
Amounts are shown only to people who may read them (building.Rights); a hidden amount is null, never 0."""

from __future__ import annotations

import datetime
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.departments.places import people
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.text import money_text

from . import building as b
from . import services as svc
from .models_building import BuildCost, BuildPayment

PAY, CS = BuildPayment.Status, BuildCost.Status
TWICE_SECONDS = 20
ZERO = Decimal("0.00")


def _T():
    from apps.departments.finance.models import Transaction

    return Transaction


# --- what a payment is worth ---------------------------------------------------------------------------------------------------


def transactions_of(payments) -> dict:
    """{payment id: its finance Transaction} for payments that made one."""
    ids = {p.finance_transaction_id: p.id for p in payments if p.finance_transaction_id}
    return {ids[t.id]: t for t in _T().objects.filter(id__in=list(ids)).select_related("account__keeper", "account__parent")}


def state_of(payment, tx) -> str:
    """asked | waiting (for the account's keeper) | paid | not_confirmed (the keeper said no) | undone | declined | withdrawn."""
    if payment.status != PAY.PAID:
        return payment.status
    T = _T()
    if tx is None:
        return "not_confirmed"
    if tx.status == T.Status.AWAITING:
        return "waiting"
    if tx.status in T.POSTED:
        return "paid"
    return "undone" if tx.status == T.Status.REVERSED else "not_confirmed"


SPOKEN_FOR = ("asked", "waiting", "paid")


def spoken_for(cost, payments=None, txs=None) -> Decimal:
    """What of this cost is asked, waiting for a keeper or paid."""
    rows = list(cost.payments.all()) if payments is None else payments
    txs = transactions_of(rows) if txs is None else txs
    return sum((p.amount for p in rows if state_of(p, txs.get(p.id)) in SPOKEN_FOR), ZERO)


def paid_of(cost, payments=None, txs=None) -> Decimal:
    rows = list(cost.payments.all()) if payments is None else payments
    txs = transactions_of(rows) if txs is None else txs
    return sum((p.amount for p in rows if state_of(p, txs.get(p.id)) == "paid"), ZERO)


# --- paying --------------------------------------------------------------------------------------------------------------------


def _lock(cost_id):
    project = b._lock_project(BuildCost.objects.values_list("stage__project_id", flat=True).get(pk=cost_id))
    return project, BuildCost.objects.select_for_update(of=("self",)).select_related("stage", "contractor").get(pk=cost_id)


def _date(value, default=None) -> datetime.date:
    day = svc._date(value, "date", required=False) or default or timezone.localdate()
    if day > timezone.localdate():
        raise ValidationPlatformError("Record what has happened: the date can't be in the future.")
    return day


def _not_twice(actor, cost, amount, day) -> None:
    just = timezone.now() - datetime.timedelta(seconds=TWICE_SECONDS)
    rows = list(cost.payments.filter(amount=amount, date=day, created_at__gte=just).select_related("asked_by"))
    txs = transactions_of(rows)
    if any(people.same(actor, p.asked_by) and state_of(p, txs.get(p.id)) in SPOKEN_FOR for p in rows if p.asked_by_id):
        raise ValidationPlatformError("You just recorded exactly this. If it really happened twice, wait a moment and record it again.")


def _check_open(cost) -> None:
    if cost.status != CS.AGREED:
        said = {CS.WAITING: "It is waiting for a yes, so nothing can be paid yet.", CS.CLOSED: "It is closed: nothing more will be paid on it."}
        raise ValidationPlatformError(said.get(cost.status, "Only an agreed cost can be paid."))


def left_of(cost, payments=None, txs=None) -> Decimal:
    return cost.amount - spoken_for(cost, payments, txs)


@transaction.atomic
def pay_cost(*, account, prop, cost, d: dict) -> BuildPayment:
    """`d`: {amount, date?, account_id?, note?}. Pays at once for someone with the money access, else asks."""
    from apps.departments.finance import area_money_records as rec

    project, cost = _lock(cost.id)
    rt = b.rights(account, prop, project)
    b._need(rt.edit or rt.paid, "You don't have 'edit' access to this property.")
    svc._not_frozen(prop, "record")
    _check_open(cost)
    amount = svc._money(d.get("amount"), "amount")
    day = _date(d.get("date"))
    left = left_of(cost)
    if amount > left and not rt.paid:  # they aren't told what was paid, so not what is left either
        raise ValidationPlatformError("That is more than can still be paid on this cost.")
    if amount > left:
        raise ValidationPlatformError(f"Only {money_text(project.currency, left)} is left of this cost." if left > 0 else "Nothing is left to pay on this cost.")
    _not_twice(account, cost, amount, day)
    payment = BuildPayment(cost=cost, amount=amount, date=day, note=b._text(d.get("note"), "note"), asked_by=account)
    if rt.pay and rec.may_record(account, prop):
        payment.status, payment.decided_by = PAY.PAID, account
        payment.save()
        tx = rec.record_building(actor=account, prop=prop, payment=payment, account_id=d.get("account_id"), date=day)
        payment.finance_transaction_id = tx.id
        payment.save(update_fields=["finance_transaction_id", "updated_at"])
        b._event(prop, account, "payment_made", f"{project.name}: {cost.stage.name}")
        return payment
    payment.save()
    b._event(prop, account, "payment_asked", f"{project.name}: {cost.stage.name}")
    b.tell(prop, _payers(prop, account), f"A building payment of {money_text(project.currency, amount)} on {prop.name} is asked for")
    return payment


def _payers(prop, asker) -> list:
    """Whoever keeps the property's money: the people with its money access who may record in its book, never the asker."""
    from apps.departments.finance import area_money_records as rec

    seen = svc._with_action(prop, "finance")
    return [a for a in {x.id: x for x in seen if x is not None}.values()
            if not people.same(a, asker) and b.rights(a, prop).pay and rec.may_record(a, prop)]


def _locked_payment(payment_id):
    row = BuildPayment.objects.select_related("cost__stage__project").get(pk=payment_id)
    project, cost = _lock(row.cost_id)
    return project, cost, BuildPayment.objects.select_for_update(of=("self",)).get(pk=payment_id)


@transaction.atomic
def pay_asked(*, account, prop, payment, d: dict) -> BuildPayment:
    """Whoever keeps the money pays what was asked. `d`: {account_id, date?}."""
    from apps.departments.finance import area_money_records as rec

    project, cost, payment = _locked_payment(payment.id)
    rt = b.rights(account, prop, project)
    b._need(rt.pay, "Only people who work on the property's money pay for it.")
    svc._not_frozen(prop, "record")
    if payment.status != PAY.ASKED:
        raise ValidationPlatformError("It isn't waiting to be paid any more.")
    _check_open(cost)
    day = _date(d.get("date"), payment.date)
    payment.status, payment.decided_by, payment.date = PAY.PAID, account, day
    payment.save()
    tx = rec.record_building(actor=account, prop=prop, payment=payment, account_id=d.get("account_id"), date=day)
    payment.finance_transaction_id = tx.id
    payment.save(update_fields=["finance_transaction_id", "updated_at"])
    b._event(prop, account, "payment_made", f"{project.name}: {cost.stage.name}")
    b.tell(prop, [payment.asked_by], f"A building payment on {prop.name} was paid")
    return payment


@transaction.atomic
def decline_payment(*, account, prop, payment, reason) -> BuildPayment:
    project, cost, payment = _locked_payment(payment.id)
    b._need(b.rights(account, prop, project).pay, "Only people who work on the property's money answer a payment.")
    svc._not_frozen(prop, "record")
    if payment.status != PAY.ASKED:
        raise ValidationPlatformError("It isn't waiting to be paid any more.")
    reason = b._text(reason, "the reason", required=True, limit=1000)
    if len(reason) < 3:
        raise ValidationPlatformError("Say why, so they know what to do.")
    payment.status, payment.decided_by, payment.reason = PAY.DECLINED, account, reason
    payment.save(update_fields=["status", "decided_by", "reason", "updated_at"])
    b._event(prop, account, "payment_turned_down", f"{project.name}: {cost.stage.name}")
    b.tell(prop, [payment.asked_by], f"A building payment on {prop.name} was not paid", )
    return payment


@transaction.atomic
def withdraw_payment(*, account, prop, payment) -> BuildPayment:
    project, cost, payment = _locked_payment(payment.id)
    if not people.same(account, payment.asked_by):
        raise PermissionDeniedError("Only the person who asked can take it back.")
    svc._not_frozen(prop, "record")
    if payment.status != PAY.ASKED:
        raise ValidationPlatformError("It isn't waiting to be paid any more.")
    payment.status = PAY.WITHDRAWN
    payment.save(update_fields=["status", "updated_at"])
    b._event(prop, account, "payment_withdrawn", f"{project.name}: {cost.stage.name}")
    return payment


@transaction.atomic
def undo_payment(*, account, prop, payment, reason) -> BuildPayment:
    """Undo a payment that was made: through the opposite journal, with the reason. One still waiting for its keeper is taken back."""
    from apps.departments.finance import keepers, ledger
    from apps.departments.finance import services as fin

    project, cost, payment = _locked_payment(payment.id)
    b._need(b.rights(account, prop, project).pay, "Only people who work on the property's money undo a payment.")
    svc._not_frozen(prop, "record")
    reason = b._text(reason, "the reason", required=True, limit=1000)
    if len(reason) < 3:
        raise ValidationPlatformError("Say why you are undoing it.")
    T = _T()
    tx = T.objects.select_for_update(of=("self",)).select_related("entity", "account__keeper", "account__parent", "created_by").filter(
        pk=payment.finance_transaction_id).first() if payment.finance_transaction_id else None
    state = state_of(payment, tx)
    if state not in ("waiting", "paid"):
        raise ValidationPlatformError("There is nothing to undo: it was not paid, or is undone already.")
    if state == "waiting":
        fin.refuse_waiting(actor=account, tx=tx, reason=reason)
    else:
        if tx.status == T.Status.RECONCILED:
            raise ValidationPlatformError("It was checked against a bank statement. Mark it as disputed in Finance first, then undo it here.")
        fin.require_alter(account, tx.entity)
        keepers.require_move(account, tx.account, "undo this")
        tx.reversal_journal = ledger.reverse(tx.journal, actor=account, reason=reason)
        tx.status, tx.status_reason = T.Status.REVERSED, reason
        tx.save(update_fields=["reversal_journal", "status", "status_reason", "updated_at"])
        fin._event(tx.entity, account, "transaction_reverse", f"{tx.reference} undone from its building project: {reason}", tx)
    payment.reason = reason
    payment.save(update_fields=["reason", "updated_at"])
    b._event(prop, account, "payment_undone", f"{project.name}: {cost.stage.name}")
    return payment


# --- figures -------------------------------------------------------------------------------------------------------------------


def spent(prop) -> list[dict]:
    """What has been paid on this property's building work, per currency, counting only payments that stand: for the Money page's
    own line "Spent on building". Never part of money out as a cost."""
    rows = list(BuildPayment.objects.filter(cost__stage__project__property=prop, status=PAY.PAID).select_related("cost__stage__project"))
    txs = transactions_of(rows)
    totals: dict[str, Decimal] = {}
    for p in rows:
        if state_of(p, txs.get(p.id)) == "paid":
            cur = p.cost.stage.project.currency
            totals[cur] = totals.get(cur, ZERO) + p.amount
    return [{"currency": c, "amount": str(v)} for c, v in sorted(totals.items())]


def totals_for(account, books) -> list[dict]:
    """[{currency, amount}] building money standing in the books this person counts, for totals.building. A project linked to an
    investment or a loan is left out (it is counted there); a private property's payments only for people who work on its money."""
    book_ids = {e.id for e in books}
    if not book_ids:
        return []
    T = _T()
    pays = list(BuildPayment.objects.filter(status=PAY.PAID, finance_transaction_id__isnull=False, cost__stage__project__investment_id__isnull=True,
                                            cost__stage__project__loan_id__isnull=True).select_related("cost__stage__project__property"))
    txs = {t.id: t for t in T.objects.filter(id__in=[p.finance_transaction_id for p in pays], entity_id__in=book_ids, status__in=list(T.POSTED))}
    from . import privacy as pv

    seen: dict = {}
    totals: dict[str, Decimal] = {}
    for p in pays:
        tx = txs.get(p.finance_transaction_id)
        if tx is None:
            continue
        prop = p.cost.stage.project.property
        if prop.id not in seen:
            acts = svc.actions_for(account, prop)
            seen[prop.id] = "basic" in acts and (not pv.is_private(prop) or bool({"finance", "owner"} & acts))
        if seen[prop.id]:
            totals[tx.currency] = totals.get(tx.currency, ZERO) + p.amount
    return [{"currency": c, "amount": str(v)} for c, v in sorted(totals.items())]
