"""Family debt in the finance-changes flow (changes.py): the three things that need one other adult's approval.

  - let go: the lender lets the rest of the debt go. What is left becomes "Other income", with the reason.
  - cancel: a debt recorded by mistake that nobody has repaid. The money that came in goes back out.
  - undo: the latest repayment, put back exactly as it was.

They are "correct" requests on the target types `debt` and `debt_repayment`, so they use the same approvals, the same
approver rules, notices, history and lapse rules as every other correction. changes.py, changes_checks.py and
changes_correct.py call the functions here for these two types only."""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal

from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.text import money_text

from . import family_debt as fd
from . import keepers, ledger
from . import services as fin
from .ledger import Line
from .models import Loan, LoanPayment, Transaction
from .models_changes import FinanceChange

L = Loan.Status
T = Transaction
TYPES = ("debt", "debt_repayment")
ACTIONS = {"debt": ("let_go", "cancel"), "debt_repayment": ("undo",)}
OTHER_INCOME = "4900"


def owns(target_type: str) -> bool:
    return target_type in TYPES


def find(family_group, target_type: str, target_id):
    if target_type == "debt":
        o = Loan.objects.select_related("entity", "counterparty_person").filter(
            id=target_id, entity__family_group=family_group, entity__is_archived=False, direction=Loan.Direction.BORROWED).first()
    else:
        o = LoanPayment.objects.select_related("loan__entity", "account").filter(
            id=target_id, loan__entity__family_group=family_group, loan__entity__is_archived=False).first()
    if o is None:
        return None
    entity = o.entity if target_type == "debt" else o.loan.entity
    return (o, entity) if not entity.is_personal else None


def _loan(target_type, obj):
    return obj if target_type == "debt" else obj.loan


def name_of(target_type: str, obj) -> str:
    if target_type == "debt":
        return f"debt to {obj.counterparty}"[:255]
    return f"repayment of {money_text(obj.loan.currency, obj.amount)} to {obj.loan.counterparty}"[:255]


def action_of(change) -> str:
    return str((change.after or {}).get("action") or ACTIONS[change.target_type][0])


def title(change, name=None) -> str:
    who = (name or change.target_name).removeprefix("debt to ")
    return {"let_go": f"Let go of the debt to {who}", "cancel": f"Cancel the debt to {who}",
            "undo": f"Undo {name or change.target_name}"}[action_of(change)][:200]


def sentence(change, who: str, name: str) -> str:
    what = {"let_go": "let go of what is left of", "cancel": "cancel", "undo": "undo the latest"}[action_of(change)]
    target = f"the {name}" if action_of(change) != "undo" else name
    return f"{who} asks to {what} {target}.\nReason: {change.reason}"


def done_words(change) -> tuple[str, str]:
    action = action_of(change)
    if action == "let_go":
        return f"Let go: {change.target_name}", "What was left is now Other income."
    if action == "cancel":
        return f"Cancelled: {change.target_name}", "The money that came in has gone back out of the books."
    return f"Undone: {change.target_name}", "The repayment is put back as it was."


def labels(target_type: str) -> str:
    return "family debt" if target_type == "debt" else "repayment"


def kind_label(change) -> str:
    return {"let_go": "Let go", "cancel": "Cancel", "undo": "Undo"}[action_of(change)]


# --- who and what ---------------------------------------------------------------------------------------------------


def may_undo(account, payment) -> bool:
    if payment is None or payment.undone_at is not None or not fd.may_see(account, payment.loan.entity) or fd.is_lender(account, payment.loan):
        return False
    return fd._can_manage(account, payment.loan.entity) or keepers.may_move(account, payment.account)


def waiting_for_debt(loan, latest) -> dict | None:
    ids = [loan.id, *([latest.id] if latest is not None else [])]
    c = FinanceChange.objects.filter(target_type__in=TYPES, target_id__in=ids, status=FinanceChange.Status.WAITING).first()
    return {"id": str(c.id), "what": kind_label(c)} if c else None


def fingerprint(target_type: str, obj) -> str:
    loan = _loan(target_type, obj)
    state = {"status": loan.status, "left": str(loan.principal_outstanding), "interest": str(loan.interest_paid), "forgiven": str(loan.forgiven),
             "payments": loan.payments.count(), "latest": str(getattr(fd.latest_payment(loan), "id", "")), "rate": str(loan.annual_interest_rate)}
    if target_type == "debt_repayment":
        state["undone"] = str(obj.undone_at)
    return hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()


# --- planning: what it would do, or why it can't ---------------------------------------------------------------------


def plan(actor, target_type: str, obj, entity, changes: dict) -> tuple[dict, dict]:
    action = str((changes or {}).get("action") or "")
    if action not in ACTIONS[target_type]:
        raise ValidationPlatformError("Choose what to do.")
    loan = _loan(target_type, obj)
    cur = loan.currency
    if loan.status != L.ACTIVE and not (action == "undo" and loan.status == L.SETTLED):
        raise ValidationPlatformError("This debt isn't being repaid any more.")
    if action == "let_go":
        if loan.principal_outstanding <= 0:
            raise ValidationPlatformError("Nothing is left to let go of.")
        left = money_text(cur, loan.principal_outstanding)
        return {"left": left}, {"action": action, "left": money_text(cur, 0), "other_income": left}
    if action == "cancel":
        if fd.has_payments(loan):
            raise ValidationPlatformError("Somebody has repaid some of it, so it can't be cancelled. Undo the repayments first, newest first.")
        return {"owed": money_text(cur, loan.principal)}, {"action": action, "owed": money_text(cur, 0)}
    return _plan_undo(loan, obj)


def _plan_undo(loan, payment) -> tuple[dict, dict]:
    cur = loan.currency
    if payment.undone_at is not None or fd.latest_payment(loan) is None or fd.latest_payment(loan).id != payment.id:
        raise ValidationPlatformError("Only the latest repayment can be undone. Undo the newer ones first.")
    if loan.forgiven:
        raise ValidationPlatformError("The rest of this debt was let go after that repayment, so it can't be undone.")
    return ({"left": money_text(cur, loan.principal_outstanding)},
            {"action": "undo", "left": money_text(cur, loan.principal_outstanding + payment.principal), "put_back": money_text(cur, payment.amount)})


def rows(change) -> list[dict]:
    names = {"left": "Still owed", "owed": "Debt", "other_income": "Added to Other income", "put_back": "Taken out of the account again"}
    out = []
    for key, after in change.after.items():
        if key == "action":
            continue
        out.append({"key": key, "label": names.get(key, key), "before": change.before.get(key, "-"), "after": after})
    return out


# --- carrying it out ------------------------------------------------------------------------------------------------


def apply(change, requester, obj, entity, approver) -> dict:
    """Does it, inside the request that approved it. Raises (undoing all of it) if anything is no longer right."""
    before, after = plan(requester, change.target_type, obj, entity, {"action": action_of(change)})
    if before != change.before or after != change.after:
        raise ValidationPlatformError("The books changed after it was asked. Ask again if you still want it.")
    loan = Loan.objects.select_for_update().get(pk=_loan(change.target_type, obj).pk)
    action = action_of(change)
    if action == "let_go":
        return _let_go(change, requester, approver, loan)
    if action == "cancel":
        return _cancel(change, requester, approver, loan)
    return _undo(change, requester, LoanPayment.objects.select_for_update().get(pk=obj.pk), loan)


def _reverse(tx_or_journal, actor, reason):
    return ledger.reverse(tx_or_journal, actor=actor, reason=reason, date=timezone.localdate())


def _let_go(change, requester, approver, loan) -> dict:
    entity, today, left = loan.entity, timezone.localdate(), loan.principal_outstanding
    ledger.ensure_chart(entity)
    income = entity.ledger_accounts.get(code=OTHER_INCOME)
    entry = ledger.post(entity=entity, date=today, description=f"Let go by {loan.counterparty}, {loan.reference}: {change.reason}",
                        lines=[Line(ledger.system_account(entity, "loans_payable"), debit=left), Line(income, credit=left)],
                        actor=requester, source_type="loan_let_go", source_id=loan.id, approved_by=approver)
    loan.forgiven += left
    loan.interest_unpaid = Decimal("0.00")
    loan.principal_outstanding, loan.status, loan.last_interest_date = Decimal("0.00"), L.SETTLED, today
    loan.status_reason = change.reason[:500]
    loan.save()
    fin._event(entity, requester, "family_debt_let_go", f"Debt {loan.reference}: {money_text(loan.currency, left)} let go by {loan.counterparty}. Reason: {change.reason}", loan)
    return {"journal": str(entry.id)}


def _cancel(change, requester, approver, loan) -> dict:
    reason = f"Cancelled: {change.reason}"
    tx = T.objects.select_for_update().filter(source_type="loan", source_id=str(loan.id), kind=T.Kind.LOAN_RECEIVED).exclude(status=T.Status.REVERSED).first()
    if tx is not None:
        tx.reversal_journal = _reverse(tx.journal, requester, reason)
        tx.status, tx.status_reason = T.Status.REVERSED, reason[:500]
        tx.save(update_fields=["reversal_journal", "status", "status_reason", "updated_at"])
    else:
        from .models import JournalEntry

        opening = JournalEntry.objects.filter(entity=loan.entity, source_type="loan_opening", source_id=str(loan.id)).first()
        if opening is not None:
            _reverse(opening, requester, reason)
    loan.principal_outstanding, loan.status, loan.status_reason = Decimal("0.00"), L.CANCELLED, change.reason[:500]
    loan.save()
    fin._event(loan.entity, requester, "family_debt_cancelled", f"Debt {loan.reference} cancelled. Reason: {change.reason}", loan)
    return {"cancelled": str(loan.id)}


def _undo(change, requester, payment, loan) -> dict:
    reason = f"Undone: {change.reason}"
    tx = T.objects.select_for_update().get(pk=payment.transaction_id)
    tx.reversal_journal = _reverse(tx.journal, requester, reason)
    tx.status, tx.status_reason = T.Status.REVERSED, reason[:500]
    tx.save(update_fields=["reversal_journal", "status", "status_reason", "updated_at"])
    loan.principal_outstanding += payment.principal
    loan.interest_paid -= payment.interest
    loan.last_interest_date, loan.interest_unpaid = payment.before_last_interest_date, payment.before_interest_unpaid
    loan.status = L.ACTIVE
    loan.save()
    payment.undone_at = timezone.now()
    payment.save(update_fields=["undone_at", "updated_at"])
    fin._event(loan.entity, requester, "family_debt_repayment_undone",
               f"Debt {loan.reference}: repayment of {money_text(loan.currency, payment.amount)} undone. Reason: {change.reason}", loan)
    return {"reversal_journal": str(tx.reversal_journal_id)}
