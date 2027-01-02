"""What a delete would take away, what must be settled before it can go, and whether it was ever used.

Used when a delete is asked, again when it is carried out, and by the 30-day clean-up (changes.py). Everything here
reads; nothing changes."""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal

from django.db.models import Count, Q, Sum

from . import keepers, ledger
from .models import (
    AccountHandover,
    Budget,
    ContributionDue,
    ContributionPlan,
    DuePaymentNotice,
    ExpenseClaim,
    FinancialAccount,
    FinancialEntity,
    Investment,
    InvestmentActivity,
    JournalEntry,
    JournalLine,
    Loan,
    MoneySubmission,
    PaymentRequest,
    Reconciliation,
    RegularPayment,
    Transaction,
)

T = Transaction
OPEN_PAYMENTS = [PaymentRequest.Status.PENDING_APPROVAL, PaymentRequest.Status.APPROVED, PaymentRequest.Status.INITIATED,
                 PaymentRequest.Status.REQUESTED, PaymentRequest.Status.RELEASED, PaymentRequest.Status.DISPUTED]
OPEN_CLAIMS = [ExpenseClaim.Status.SUBMITTED, ExpenseClaim.Status.APPROVED, ExpenseClaim.Status.PARTIALLY_APPROVED,
               ExpenseClaim.Status.AWAITING_PAYMENT, ExpenseClaim.Status.DISPUTED]
OPEN_LOANS = [Loan.Status.APPLICATION, Loan.Status.APPROVED, Loan.Status.ACTIVE]
OPEN_DUES = [ContributionDue.Status.DUE, ContributionDue.Status.PARTIALLY_PAID, ContributionDue.Status.DISPUTED]
WAITING_TX = [T.Status.AWAITING, T.Status.PENDING, T.Status.EXPECTED]
LABELS = {"book": "book", "account": "account", "investment": "investment", "budget": "budget", "plan": "contribution plan",
          "transaction": "record", "opening_balance": "opening balance", "debt": "family debt", "debt_repayment": "repayment"}
DELETABLE = ("book", "account", "investment", "budget", "plan")


def say(amount) -> str:
    """1200 -> 1,200.00"""
    return f"{Decimal(str(amount)):,.2f}"


def find(family_group, target_type: str, target_id):
    """(the record, its book), or None when it doesn't exist, is already deleted or isn't in this family."""
    if target_type in ("debt", "debt_repayment"):
        from . import family_debt_changes as fdc

        return fdc.find(family_group, target_type, target_id)
    if target_type == "book":
        e = FinancialEntity.objects.filter(id=target_id, family_group=family_group).first()
        return (e, e) if e else None
    if target_type == "account":
        a = FinancialAccount.objects.select_related("entity", "parent", "keeper").filter(
            id=target_id, entity__family_group=family_group, entity__is_archived=False).first()
        return (a, a.entity) if a else None
    model = {"investment": Investment, "budget": Budget, "plan": ContributionPlan}.get(target_type)
    if model is not None:
        o = model.objects.select_related("entity").filter(id=target_id, entity__family_group=family_group, entity__is_archived=False).first()
        return (o, o.entity) if o else None
    if target_type in ("transaction", "opening_balance"):
        kind = {"opening_balance": [T.Kind.OPENING_BALANCE]}.get(target_type)
        qs = T.objects.select_related("entity", "account", "to_account", "category").filter(
            id=target_id, entity__family_group=family_group, entity__is_archived=False)
        qs = qs.filter(kind__in=kind) if kind else qs.exclude(kind=T.Kind.OPENING_BALANCE)
        t = qs.first()
        return (t, t.entity) if t else None
    return None


def find_deleted(family_group, target_type: str, target_id):
    """The same, for something already deleted (to restore it, or to look at what is left)."""
    if target_type == "book":
        e = FinancialEntity.all_objects.filter(id=target_id, family_group=family_group).first()
        return (e, e) if e else None
    if target_type == "account":
        a = FinancialAccount.all_objects.select_related("entity", "parent").filter(id=target_id, entity__family_group=family_group).first()
        return (a, a.entity) if a else None
    model = {"investment": Investment, "budget": Budget, "plan": ContributionPlan}.get(target_type)
    if model is None:
        return None
    o = model.all_objects.select_related("entity").filter(id=target_id, entity__family_group=family_group).first()
    return (o, o.entity) if o else None


def name_of(target_type: str, obj) -> str:
    if target_type in ("debt", "debt_repayment"):
        from . import family_debt_changes as fdc

        return fdc.name_of(target_type, obj)
    return (getattr(obj, "name", None) or getattr(obj, "description", None) or LABELS.get(target_type, "record"))[:255]


def accounts_of(target_type: str, obj) -> list:
    """The real accounts a delete reaches: a multi-account's places, one account, or all of a book's."""
    if target_type == "book":
        out = []
        for a in obj.accounts.filter(parent__isnull=True):
            out += keepers.leaves(a)
        return out
    return keepers.leaves(obj)


def _money(qs, field="amount") -> dict:
    rows = qs.values("currency").annotate(t=Sum(field))
    return {r["currency"]: str(r["t"] or 0) for r in rows}


def _tx_of(leaves):
    ids = [a.id for a in leaves]
    return T.objects.filter(Q(account_id__in=ids) | Q(to_account_id__in=ids))


def impact(target_type: str, obj) -> dict:
    """What would go, as counts and money moved. Only ever shown to someone who may see the figures."""
    if target_type in ("book", "account"):
        leaves = accounts_of(target_type, obj)
        qs = T.objects.filter(entity=obj) if target_type == "book" else _tx_of(leaves)
        posted = qs.filter(status__in=[T.Status.SETTLED, T.Status.RECONCILED, T.Status.DISPUTED])
        out = {"accounts": len(leaves) if target_type == "book" else len([a for a in leaves if a.id != obj.id] or leaves),
               "records": qs.count(), "moved": _money(posted)}
        if target_type == "book":
            out.update(investments=obj.investments.count(), loans=obj.loans.count(), budgets=obj.budgets.count(),
                       plans=obj.contribution_plans.count())
        return out
    if target_type == "investment":
        return {"records": obj.activity.exclude(kind=InvestmentActivity.Kind.REVERSAL).count(), "moved": {obj.currency: str(obj.amount_invested)}}
    if target_type == "budget":
        return {"records": obj.lines.count(), "moved": {}}
    if target_type == "plan":
        dues = obj.dues.all()
        return {"records": dues.count(), "moved": _money_dues(obj)}
    return {}


def _money_dues(plan) -> dict:
    paid = plan.dues.aggregate(t=Sum("amount_paid"))["t"] or 0
    return {plan.currency: str(paid)} if paid else {}


def describe(target_type: str, data: dict) -> str:
    """"2 accounts, 14 records, GHS 1,200.00" for the person who may see the figures."""
    parts = []
    for key, one, many in (("accounts", "account", "accounts"), ("investments", "investment", "investments"), ("loans", "loan", "loans"),
                           ("budgets", "budget", "budgets"), ("plans", "contribution plan", "contribution plans"), ("records", "record", "records")):
        n = data.get(key)
        if n:
            parts.append(f"{n} {one if n == 1 else many}")
    parts += [f"{cur} {say(v)}" for cur, v in sorted((data.get("moved") or {}).items())]
    return ", ".join(parts) or "nothing else"


# --- what must be settled first -------------------------------------------------------------------------------------


def _only_first_entry(inv) -> bool:
    """A mistaken investment: nothing but the money going in, and perhaps non-money records, was ever recorded."""
    live = live_money_records(inv)
    return len(live) == 1 and live[0].kind == InvestmentActivity.Kind.INVESTED


def live_money_records(inv) -> list:
    """Records that moved money and haven't been reversed, oldest first."""
    A = InvestmentActivity.Kind
    gone = set(inv.activity.filter(kind=A.REVERSAL).values_list("reverses_id", flat=True))
    return [a for a in inv.activity.exclude(kind__in=[A.REVERSAL, A.VALUATION, A.MOVE]).order_by("date", "created_at") if a.id not in gone]


def blockers(target_type: str, obj) -> list[str]:
    """Plain sentences for what must be done first. Empty: it can go."""
    out: list[str] = []
    if target_type in ("book", "account"):
        out += _account_blockers(target_type, obj)
    if target_type == "book":
        out += _book_blockers(obj)
    elif target_type == "investment":
        out += _investment_blockers(obj)
    elif target_type == "plan":
        n = ContributionDue.objects.filter(plan=obj, status__in=OPEN_DUES).count()
        if n:
            out.append(f"{n} {'contribution is' if n == 1 else 'contributions are'} still owed. Collect or waive {'it' if n == 1 else 'them'} first.")
        if DuePaymentNotice.objects.filter(due__plan=obj, status=DuePaymentNotice.Status.WAITING).exists():
            out.append("A payment someone reported is waiting to be answered.")
    return out


def _account_blockers(target_type, obj) -> list[str]:
    out: list[str] = []
    leaves = accounts_of(target_type, obj)
    ids = [a.id for a in leaves]
    for a in leaves:
        bal = keepers.balance(a)
        if bal != 0:
            out.append(f"{keepers.place_label(a)} still holds {a.currency} {say(bal)}. Move the money out first.")
    if T.objects.filter(Q(account_id__in=ids) | Q(to_account_id__in=ids), status__in=WAITING_TX).exists():
        out.append("Money is still waiting to arrive or be confirmed there.")
    if AccountHandover.objects.filter(account__in=[*ids, *([obj.id] if target_type == "account" else [])], status=AccountHandover.Status.WAITING).exists():
        out.append("It is still being handed over to a new keeper.")
    # An approved claim isn't tied to an account until a keeper releases it.
    if PaymentRequest.objects.filter(from_account_id__in=ids, status__in=OPEN_PAYMENTS).exclude(
            kind=PaymentRequest.Kind.REIMBURSEMENT, status__in=(PaymentRequest.Status.PENDING_APPROVAL, PaymentRequest.Status.APPROVED)).exists():
        out.append("A payment from it hasn't been finished.")
    if RegularPayment.objects.filter(account_id__in=ids, is_active=True).exists():
        out.append("A regular payment still comes out of it. Stop it first.")
    if DuePaymentNotice.objects.filter(account_id__in=ids, status=DuePaymentNotice.Status.WAITING).exists():
        out.append("A payment someone reported into it is waiting to be answered.")
    out += _deal_blockers(ids)
    if target_type == "account":
        if obj.entity.default_account_id in {obj.id, *ids}:
            out.append("It is where money requests are paid from. Choose another account for that first.")
        if obj.parent_id and not obj.parent.places.exclude(pk=obj.pk).exclude(status=FinancialAccount.Status.CLOSED).exists():
            out.append(f"It is the last place in {obj.parent.name}. Delete {obj.parent.name} instead.")
    return out


def _deal_blockers(account_ids) -> list[str]:
    """A deal still running through one of these accounts, or waiting for its keeper."""
    from apps.departments.deals.models import Deal, DealMove

    running = Deal.objects.filter(is_archived=False, status__in=(Deal.Status.OPEN, Deal.Status.CLOSING)).filter(
        Q(account_id__in=account_ids) | Q(moves__account_id__in=account_ids, moves__status=DealMove.Status.WAITING)).distinct().count()
    return [f"{running} {'deal still uses' if running == 1 else 'deals still use'} it. Close {'it' if running == 1 else 'them'} first."] if running else []


def _book_blockers(entity) -> list[str]:
    from .area_money import _linked

    out: list[str] = []
    used_by = _linked([entity.id]).get(entity.id)
    if used_by:
        out.append(f"A {used_by} uses it for its money. Take it off the {used_by} first.")
    n = Investment.objects.filter(entity=entity, status=Investment.Status.ACTIVE, capital__gt=0).count()
    if n:
        out.append(f"{n} {'investment still holds' if n == 1 else 'investments still hold'} money. Close {'it' if n == 1 else 'them'} first.")
    n = Loan.objects.filter(entity=entity, status__in=OPEN_LOANS).count()
    if n:
        out.append(f"{n} {'loan is' if n == 1 else 'loans are'} still open. Settle {'it' if n == 1 else 'them'} first.")
    if PaymentRequest.objects.filter(entity=entity, status__in=OPEN_PAYMENTS).exists() or ExpenseClaim.objects.filter(entity=entity, status__in=OPEN_CLAIMS).exists():
        out.append("A payment, money request or claim hasn't been finished.")
    if ContributionDue.objects.filter(plan__entity=entity, status__in=OPEN_DUES).exists():
        out.append("Contributions are still owed. Collect or waive them first.")
    if RegularPayment.objects.filter(entity=entity, is_active=True).exists():
        out.append("A regular payment is still running. Stop it first.")
    if MoneySubmission.objects.filter(entity=entity, status=MoneySubmission.Status.WAITING).exists():
        out.append("Money that was sent to be recorded is waiting for an answer. Confirm it or turn it down first.")
    if T.objects.filter(entity=entity, status__in=WAITING_TX).exists() and not any("waiting" in o for o in out):
        out.append("Money is still waiting to arrive or be confirmed.")
    return out


def _investment_blockers(inv) -> list[str]:
    out: list[str] = []
    if Investment.objects.filter(rolled_from=inv).exists():
        out.append("It was rolled over into another investment. Delete that one first.")
    if inv.status == Investment.Status.ACTIVE and inv.capital > 0 and not _only_first_entry(inv):
        out.append("Money has been added or taken out. Close it, or undo those records, first.")
    return out


# --- has it a history? ----------------------------------------------------------------------------------------------


def has_history(target_type: str, obj) -> bool:
    """Real records depend on it: it stays hidden for good, so other books and past reports keep adding up."""
    if target_type == "budget":
        return False
    if target_type == "plan":
        return obj.dues.exists()
    if target_type == "investment":
        return obj.activity.exists() or Investment.all_objects.filter(rolled_from=obj).exists()
    if target_type == "account":
        return any(_account_history(a) for a in [obj, *FinancialAccount.all_objects.filter(parent=obj)])
    # book
    e = obj
    if any(m.objects.filter(entity=e).exists() for m in (JournalEntry, T, Loan, PaymentRequest, ExpenseClaim, RegularPayment)):
        return True
    if Investment.all_objects.filter(entity=e).exists() or Budget.all_objects.filter(entity=e).exists() \
            or ContributionPlan.all_objects.filter(entity=e).exists():
        return True
    return any(_account_history(a) for a in FinancialAccount.all_objects.filter(entity=e))


def _account_history(a) -> bool:
    if T.objects.filter(Q(account=a) | Q(to_account=a)).exists() or Reconciliation.objects.filter(account=a).exists():
        return True
    if PaymentRequest.objects.filter(from_account=a).exists() or RegularPayment.objects.filter(account=a).exists():
        return True
    if InvestmentActivity.objects.filter(account=a).exists() or Investment.all_objects.filter(paid_from=a).exists():
        return True
    return bool(a.ledger_account_id and JournalLine.objects.filter(ledger_account_id=a.ledger_account_id).exists())


# --- has anything changed since it was asked? -----------------------------------------------------------------------


def fingerprint(target_type: str, obj) -> str:
    """A short mark of what the record holds, so an approval for one state can't finish a different one."""
    if target_type in ("debt", "debt_repayment"):
        from . import family_debt_changes as fdc

        return fdc.fingerprint(target_type, obj)
    if target_type in ("book", "account"):
        leaves = accounts_of(target_type, obj)
        qs = T.objects.filter(entity=obj) if target_type == "book" else _tx_of(leaves)
        agg = qs.aggregate(n=Count("id"), s=Sum("amount"))
        state = {"leaves": sorted(str(a.id) for a in leaves), "tx": agg["n"], "sum": str(agg["s"] or 0),
                 "waiting": qs.filter(status__in=WAITING_TX).count(), "reversed": qs.filter(status=T.Status.REVERSED).count(),
                 "lines": JournalLine.objects.filter(ledger_account_id__in=[a.ledger_account_id for a in leaves if a.ledger_account_id]).count()}
        if target_type == "book":
            state.update(inv=Investment.objects.filter(entity=obj).count(), loans=obj.loans.count(),
                         pay=PaymentRequest.objects.filter(entity=obj).count(), claims=ExpenseClaim.objects.filter(entity=obj).count())
    elif target_type == "investment":
        state = {"act": obj.activity.count(), "capital": str(obj.capital), "status": obj.status, "amount": str(obj.amount_invested)}
    elif target_type == "plan":
        state = {"dues": obj.dues.count(), "owed": obj.dues.filter(status__in=OPEN_DUES).count(), "amount": str(obj.amount)}
    elif target_type == "budget":
        state = {"lines": obj.lines.count(), "status": obj.status}
    else:  # a posted record: any change to it, or to what it posted, changes this
        state = {"status": obj.status, "amount": str(obj.amount), "date": str(obj.date), "account": str(obj.account_id),
                 "category": str(obj.category_id), "journal": str(obj.journal_id), "reversal": str(obj.reversal_journal_id),
                 "to_amount": str(obj.to_amount), "updated": obj.updated_at.isoformat()}
    return hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()

