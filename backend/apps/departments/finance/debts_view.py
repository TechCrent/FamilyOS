"""What the two people on a debt see. Every function here is only ever handed a debt the account is on."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from django.utils import timezone

from . import debts as d
from . import debts_book as book
from . import debts_split as splits
from .models import ZERO
from .models_debts import DebtChange, DebtRepayment, PersonDebt

S, R = PersonDebt.Status, DebtRepayment.Status
LIST_LIMIT = 500


def figures(debt) -> dict:
    """Paid, forgiven, waiting and left, from the repayments (use prefetch_related("repayments") for a list)."""
    paid = forgiven = waiting = ZERO
    for r in debt.repayments.all():
        if r.status == R.CONFIRMED:
            forgiven += r.amount if r.forgiven else ZERO
            paid += ZERO if r.forgiven else r.amount
        elif r.status == R.WAITING and not r.forgiven:
            waiting += r.amount
    return {"paid": paid, "forgiven": forgiven, "waiting": waiting, "left": debt.amount - paid - forgiven}


def _repayment_dict(r, debt, account, side) -> dict:
    mine = r.recorded_by_id == account.id
    return {"id": str(r.id), "amount": str(r.amount), "paid_on": str(r.paid_on), "note": r.note, "status": r.status,
            "status_label": r.get_status_display(), "forgiven": r.forgiven, "reason": r.decided_reason, "by_me": mine,
            "can_answer": r.status == R.WAITING and side == d.LENDER and not r.forgiven,
            "can_withdraw": r.status == R.WAITING and mine,
            "can_add_to_book": r.status == R.CONFIRMED and not r.forgiven and not book.book_state(debt, side, r)}


def _change_dict(c, account) -> dict:
    return {"id": str(c.id), "amount": str(c.amount) if c.amount is not None else None, "reason": c.reason,
            "pay_back_by": str(c.pay_back_by) if c.pay_back_by else None, "why": c.why, "by_me": c.proposed_by_id == account.id,
            "status": c.status}


def _actions(debt, account, side, fig) -> dict:
    status, adder, outside = debt.status, debt.added_by_id == account.id, bool(debt.outside_name)
    open_ = status == S.AGREED
    room = fig["left"] - fig["waiting"]
    waiting_change = any(c.status == DebtChange.Status.WAITING for c in debt.changes.all())
    today = timezone.localdate()
    return {
        "answer": status == S.WAITING and not adder and not outside,
        "edit": adder and status in (S.WAITING, S.DECLINED) and not outside,
        "withdraw": adder and (status in (S.WAITING, S.DECLINED) or (outside and open_ and fig["paid"] + fig["forgiven"] == 0)),
        "repay": open_ and room > 0,
        "forgive": open_ and side == d.LENDER and room > 0,
        "change": open_ and not waiting_change,
        "dispute": open_ and not outside and not debt.disputed_at,
        "close_dispute": bool(debt.disputed_at) and not (debt.dispute_closed_lender if side == d.LENDER else debt.dispute_closed_borrower),
        "remind": open_ and side == d.LENDER and not outside and debt.last_nudged_on != today and fig["left"] > 0,
        "add_to_book": status in (S.AGREED, S.SETTLED, S.FORGIVEN) and not book.book_state(debt, side),
    }


def needs_me(debt, account, side, fig) -> bool:
    if debt.status == S.WAITING and debt.added_by_id != account.id and not debt.outside_name:
        return True
    if side == d.LENDER and any(r.status == R.WAITING and not r.forgiven for r in debt.repayments.all()):
        return True
    return any(c.status == DebtChange.Status.WAITING and c.proposed_by_id != account.id for c in debt.changes.all())


def _bucket(debt, wants_me, fig) -> str:
    if wants_me:
        return "needs_me"
    if debt.status == S.AGREED and fig["left"] > 0:
        return "open"
    return "waiting" if debt.status in (S.WAITING, S.DECLINED) else "closed"


def debt_dict(debt, account) -> dict:
    side, fig, today = d.side_of(account, debt), figures(debt), timezone.localdate()
    wants = needs_me(debt, account, side, fig)
    other = d.other_person(debt, account)
    return {
        "id": str(debt.id), "side": side, "other": d.other_name(debt, account), "other_person_id": str(other.id) if other else None,
        "outside": bool(debt.outside_name), "amount": str(debt.amount), "currency": debt.currency, "reason": debt.reason,
        "happened_on": str(debt.happened_on), "pay_back_by": str(debt.pay_back_by) if debt.pay_back_by else None,
        "status": debt.status, "status_label": debt.get_status_display(), "decline_reason": debt.decline_reason,
        "paid": str(fig["paid"]), "forgiven": str(fig["forgiven"]), "waiting": str(fig["waiting"]), "left": str(fig["left"]),
        "overdue": bool(debt.status == S.AGREED and fig["left"] > 0 and debt.pay_back_by and debt.pay_back_by < today),
        "i_added": debt.added_by_id == account.id, "needs_me": wants, "bucket": _bucket(debt, wants, fig),
        "dispute": {"reason": debt.dispute_reason, "mine": debt.disputed_by_id == account.id,
                    "closed_by_me": debt.dispute_closed_lender if side == d.LENDER else debt.dispute_closed_borrower}
        if debt.disputed_at else None,
        "split": splits.view_for(debt.split, account) if debt.split_id else None,
        "in_my_book": book.book_state(debt, side), "actions": _actions(debt, account, side, fig),
    }


def detail(debt, account, family_group) -> dict:
    side = d.side_of(account, debt)
    out = debt_dict(debt, account)
    out["repayments"] = [_repayment_dict(r, debt, account, side) for r in debt.repayments.all()]
    out["changes"] = [_change_dict(c, account) for c in debt.changes.all() if c.status == DebtChange.Status.WAITING]
    out["events"] = [{"text": e.text, "at": e.created_at} for e in debt.events.all()]
    can_add = out["actions"]["add_to_book"] or any(r["can_add_to_book"] for r in out["repayments"])
    out["places"] = book.own_places(account, family_group) if can_add else []
    out["book_shared"] = book.book_shared(account, family_group) if can_add else False
    return out


def _by_currency(totals: dict) -> list[dict]:
    return [{"currency": c, "total": str(v)} for c, v in sorted(totals.items()) if v]


def overview(account, family_group) -> dict:
    """I owe, owed to me (confirmed, still open, per currency), a net line per person, and every debt I am on."""
    if services_is_off(account):
        return {"allowed": False, "owe": [], "owed": [], "people": [], "debts": []}
    rows = list(d.mine(account, family_group).select_related("lender", "borrower", "split__paid_by", "disputed_by")
                .prefetch_related("repayments", "changes"))
    owe, owed, net = defaultdict(Decimal), defaultdict(Decimal), defaultdict(lambda: defaultdict(Decimal))
    names = {}
    for debt in rows:
        if debt.status != S.AGREED:
            continue
        left = figures(debt)["left"]
        if left <= 0:
            continue
        side, other = d.side_of(account, debt), d.other_person(debt, account)
        who = str(other.id) if other else f"o:{debt.outside_name.lower()}"
        names[who] = (d.other_name(debt, account), other is None)
        mine_side = owed if side == d.LENDER else owe
        mine_side[debt.currency] += left
        net[who][debt.currency] += left if side == d.LENDER else -left
    people = [{"person": k, "name": names[k][0], "outside": names[k][1],
               "net": [{"currency": c, "amount": str(v)} for c, v in sorted(v.items()) if v]} for k, v in net.items()]
    people = [p for p in people if p["net"]]
    return {"allowed": True, "owe": _by_currency(owe), "owed": _by_currency(owed),
            "people": sorted(people, key=lambda p: p["name"].lower()), "debts": [debt_dict(x, account) for x in rows[:LIST_LIMIT]]}


def services_is_off(account) -> bool:
    """Under-18s and Circle people have no debts to show."""
    from . import services

    return services.is_circle(account) or services.is_child(account)
