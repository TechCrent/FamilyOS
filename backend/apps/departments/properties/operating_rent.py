"""Rent a business pays the owner of the place it leases: two linked records, and neither side sees the other's book.

The business pays from its own Finance book (a money-out record: its keeper rules, closed months and large payments apply) and a
RentPayment "recorded" is made on the lease's tenancy. The owner's side verifies it as for any rent, then records it in its own
book as usual (finance/area_money_records.py). The owner's side never sees the business's account, balance or record; the business
never sees the owner's. Taking the business's record back is refused once the owner's side has verified it."""

from __future__ import annotations

import datetime

from django.db import transaction
from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.text import money_text

from . import operating as op
from . import privacy as pv
from . import services as svc
from .models import RentPayment, Tenancy
from .models_operating import OperatingAgreement

S, K = OperatingAgreement.Status, OperatingAgreement.Kind
DUPLICATE_SECONDS = 20
CATEGORY = "Housing and rent"


def _finance():
    from apps.departments.finance import area_money as am
    from apps.departments.finance import keepers, ledger, marks
    from apps.departments.finance import area_money_records as rec
    from apps.departments.finance import services as fin
    from apps.departments.finance.models import FinancialEntity, Transaction

    return am, keepers, ledger, marks, rec, fin, FinancialEntity, Transaction


def _own_book(a):
    """The business's book, unless it is the same book the owner's side keeps its rent in."""
    am = _finance()[0]
    book = am.book_of(a.business)
    if book is None:
        raise ValidationPlatformError("Your business has no Finance book yet. Make one in Finance first.")
    theirs, _shared = am.book_for(a.property)
    if theirs is not None and theirs.id == book.id:
        raise ValidationPlatformError("It is the same book, so there is nothing to pay.")
    return book


def _running(a, account):
    if not op.runs(account, a.business):
        raise PermissionDeniedError("Not found.")
    if a.status != S.ACTIVE or a.kind != K.LEASE or a.tenancy_id is None or a.tenancy.status not in (Tenancy.Status.ACTIVE, Tenancy.Status.NOTICE):
        raise ValidationPlatformError("There is no rent to pay on this agreement.")


def _place_text(prop) -> str:
    return "a private place" if pv.is_private(prop) else prop.name


def payable_accounts(account, a) -> list:
    """The accounts in the business's own book this person may pay from, in the lease's currency. Names and ids only: no balances."""
    am, keepers, _l, _m, _r, fin, _E, _T = _finance()
    if a.tenancy_id is None or not op.runs(account, a.business):
        return []
    try:
        book = _own_book(a)
    except ValidationPlatformError:
        return []
    access = fin.access_of(account, book)
    if not access.summary or access.minor or access.via_emergency or not (access.keeper or access.manage):
        return []
    rows = book.accounts.filter(is_archived=False, currency=a.tenancy.currency).select_related("parent", "keeper")
    return [{"id": str(x.id), "name": keepers.place_label(x), "currency": x.currency} for x in rows
            if not x.is_multi and x.account_type not in x.LIABILITY_TYPES and x.status not in ("closed", "frozen")
            and (keepers.may_move(account, x) or access.manage)]


@transaction.atomic
def pay(*, account, agreement_id, amount, paid_on, account_id, charge_id=None, family_group=None) -> RentPayment:
    am, keepers, ledger, marks, rec, fin, FinancialEntity, T = _finance()
    a = op._load(agreement_id, family_group)
    _running(a, account)
    prop, t = a.property, a.tenancy
    svc._not_frozen(prop, "record")
    t = Tenancy.objects.select_for_update().get(pk=t.pk)
    amount, day = svc._money(amount, "amount"), svc._date(paid_on, "payment date")
    if day > timezone.localdate():
        raise ValidationPlatformError("The payment date is in the future.")
    reference = ""
    if charge_id not in (None, ""):
        charge = t.charges.filter(id=charge_id).first() if svc._uuid(charge_id) else None
        if charge is None or charge.waived:
            raise ValidationPlatformError("Choose a rent charge of this agreement.")
        reference = f"charge {charge.due_on.isoformat()}"
        if t.payments.filter(reference__iexact=reference).exclude(status=RentPayment.Status.REJECTED).exists():
            raise ValidationPlatformError("A payment for that charge is already recorded.")
    recent = t.payments.filter(amount=amount, paid_on=day, kind="rent", created_at__gte=timezone.now() - datetime.timedelta(seconds=DUPLICATE_SECONDS))
    if recent.exclude(status=RentPayment.Status.REJECTED).exists():
        raise ValidationPlatformError("That was just recorded.")
    book = _own_book(a)
    book = FinancialEntity.all_objects.select_for_update().get(pk=book.pk)
    access = fin.access_of(account, book)
    if not access.summary or access.minor or access.via_emergency or not (access.keeper or access.manage):
        raise PermissionDeniedError("You need to keep an account in your business's book, or manage it, to pay rent from it.")
    ledger.ensure_chart(book)
    fa = fin._account(book, account_id)
    if not keepers.may_move(account, fa) and not access.manage:
        keepers.require_move(account, fa, "pay rent from it")
    if fa.currency != t.currency:
        raise ValidationPlatformError(f"Choose a {t.currency} account.")
    category = book.ledger_accounts.filter(name=CATEGORY, is_archived=False).first()
    if category is None:
        raise ValidationPlatformError("Your business's book has no housing and rent category. Add it in Finance first.")
    payment = RentPayment(tenancy=t, amount=amount, paid_on=day, method="from the business", reference=reference, kind="rent", recorded_by=account)
    tx = rec._make(account, book, fa, kind=T.Kind.EXPENSE, amount=amount, date=day, description=f"Rent: {_place_text(prop)}", category=category,
                   source_type="operator_rent", source_id=payment.id)
    marks.mark_record(tx, "business", a.business_id, actor=account)
    payment.payer_transaction_id = tx.id
    payment.save()
    if tx.status == T.Status.SETTLED:
        fin._check_budget_alert(tx)
    svc._event(prop, account, "payment_recorded", f"{money_text(t.currency, amount)} rent, paid by the operator", unnamed=True)
    svc._notify([x for x in svc._with_action(prop, "finance") if not op._same(x, account)], prop, f"Rent payment to verify on {prop.name}", obj=prop)
    return payment


@transaction.atomic
def undo(*, account, agreement_id, payment_id, reason, family_group=None) -> RentPayment:
    """The business takes its own record back. Refused once the owner's side has verified the payment."""
    am, keepers, ledger, marks, rec, fin, FinancialEntity, T = _finance()
    a = op._load(agreement_id, family_group)
    if not op.runs(account, a.business) or a.tenancy_id is None:
        raise PermissionDeniedError("Not found.")
    payment = (RentPayment.objects.select_for_update(of=("self",)).filter(id=payment_id, tenancy_id=a.tenancy_id).first()
               if svc._uuid(payment_id) else None)
    if payment is None or payment.payer_transaction_id is None:
        raise PermissionDeniedError("Not found.")
    if payment.status == RentPayment.Status.VERIFIED:
        raise ValidationPlatformError("The owner's side has already verified this payment, so it can't be undone here.")
    svc._not_frozen(a.property, "record")
    reason = op._text(reason)
    if not reason:
        raise ValidationPlatformError("Say why you are taking it back.")
    tx = T.objects.select_for_update(of=("self",)).select_related("entity", "account", "journal").get(pk=payment.payer_transaction_id)
    if tx.status in (T.Status.REVERSED, T.Status.CANCELLED):
        raise ValidationPlatformError("This was already taken back.")
    if tx.status == T.Status.AWAITING:
        fin.refuse_waiting(actor=account, tx=tx, reason=reason)
    else:
        fin.require_alter(account, tx.entity)
        fin._check_reversal(account, tx)
        tx.reversal_journal = ledger.reverse(tx.journal, actor=account, reason=reason)
        tx.status, tx.status_reason = T.Status.REVERSED, reason
        tx.save(update_fields=["reversal_journal", "status", "status_reason", "updated_at"])
        fin._event(tx.entity, account, "transaction_reverse", f"{tx.reference} reverse: {reason}", tx)
    if payment.status == RentPayment.Status.RECORDED:
        payment.status, payment.verify_note = RentPayment.Status.REJECTED, f"Taken back by the business: {reason}"
        payment.save(update_fields=["status", "verify_note", "updated_at"])
    prop = a.property
    svc._event(prop, account, "payment_taken_back", f"{money_text(a.tenancy.currency, payment.amount)} rent: {reason}", unnamed=True)
    svc._notify([x for x in svc._with_action(prop, "finance") if not op._same(x, account)], prop,
                f"A rent payment on {prop.name} was taken back by the business", obj=prop)
    return payment


def payer_problem(payment) -> str:
    """Why the owner's side can't verify this yet: the business's own record must be in its book and counted. "" when fine."""
    if payment.payer_transaction_id is None:
        return ""
    T = _finance()[7]
    state = T.objects.filter(id=payment.payer_transaction_id).values_list("status", flat=True).first()
    if state in T.POSTED:
        return ""
    if state == T.Status.AWAITING:
        return "The business's own record of this payment is still waiting for the keeper of its account."
    return "The business has taken this payment back or it was not confirmed, so it can't be verified."


def tell_operator_of_answer(payment, account) -> None:
    a = OperatingAgreement.objects.filter(tenancy_id=payment.tenancy_id).select_related("business", "property").first()
    if a is None or payment.payer_transaction_id is None:
        return
    prop, cur = a.property, payment.tenancy.currency
    said = (f"Your rent payment of {money_text(cur, payment.amount)} for {prop.name} was accepted." if payment.status == RentPayment.Status.VERIFIED
            else f"Your rent payment of {money_text(cur, payment.amount)} for {prop.name} was not accepted: {payment.verify_note}. You can take your record back.")
    op.notify_business([m for m in op.managers_of(a.business) if m is not None and not op._same(m, account)], a.business, said)
