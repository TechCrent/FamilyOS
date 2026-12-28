"""Splitting one cost between people.

The payer is the person adding it. Each family sharer gets their own debt to agree to and sees only the total, their own part and
who paid. A sharer outside the family makes a private outside debt for the payer: nothing is sent to anyone."""

from __future__ import annotations

from decimal import Decimal

from django.db import IntegrityError, transaction

from apps.platform.common.exceptions import ValidationPlatformError

from . import debts as d
from . import ledger
from .models import ZERO
from .models_debts import CostSplit, PersonDebt

MAX_SHARERS = 30
CENT = ledger.CENT


def equal_parts(total: Decimal, count: int) -> Decimal:
    """Each sharer's part, rounded down to the cent. What is left over goes to the payer."""
    return (total / count).quantize(CENT, rounding="ROUND_DOWN")


def _sharers(actor, family_group, rows) -> list[dict]:
    """[{person, name, amount}] from the request, each family person once, checked to be an adult member."""
    if not isinstance(rows, list) or not rows:
        raise ValidationPlatformError("Choose who shares it.")
    if len(rows) > MAX_SHARERS:
        raise ValidationPlatformError(f"A cost can be shared between at most {MAX_SHARERS} people.")
    seen, out = set(), []
    for row in rows:
        row = row if isinstance(row, dict) else {}
        person = None
        if row.get("person_id"):
            person = d.member_person(row["person_id"], family_group, "A sharer")
            if person.id in seen:
                raise ValidationPlatformError("Each person can only be there once.")
            seen.add(person.id)
        out.append({"person": person, "name": "" if person else d.text(row.get("outside_name"), "who it is", 120),
                    "amount": row.get("amount")})
    return out


def _amounts(total, method, payer, sharers) -> tuple[list[Decimal], Decimal]:
    """(each sharer's part in order, the payer's own part). The parts always add up to the total."""
    paying = [s["person"] is not None and s["person"].id == payer.id for s in sharers]
    if method == CostSplit.Method.EQUAL:
        each = equal_parts(total, len(sharers))
        if each <= 0:
            raise ValidationPlatformError("That is too little to share between so many.")
        parts = [each] * len(sharers)
        own = total - each * (len(sharers) - sum(paying))  # the cents left over are the payer's
    else:
        parts = [ledger.positive(s["amount"], "part") for s in sharers]
        if sum(parts, ZERO) != total:
            raise ValidationPlatformError(f"The parts add up to {sum(parts, ZERO)}, not {total}.")
        own = sum((p for p, me in zip(parts, paying) if me), ZERO)
    return [ZERO if me else p for p, me in zip(parts, paying)], own


def split_cost(*, actor, family_group, total, currency, reason, sharers, method="equal", happened_on=None, client_key=None) -> CostSplit:
    """Who paid (the actor), the total, who shares it, and equal parts or exact amounts."""
    d.check_actor(actor, family_group)
    key = d.key_of(client_key)
    done = CostSplit.objects.filter(created_by=actor, client_key=key).first() if key else None
    if done is not None:
        return done
    if method not in (CostSplit.Method.EQUAL, CostSplit.Method.EXACT):
        raise ValidationPlatformError("Choose equal parts or exact amounts.")
    terms = d._new_terms(amount=total, currency=currency, reason=reason, happened_on=happened_on, pay_back_by=None)
    rows = _sharers(actor, family_group, sharers)
    if not any(r["person"] is None or r["person"].id != actor.person.id for r in rows):
        raise ValidationPlatformError("Choose at least one other person to share it with.")
    parts, own = _amounts(terms["amount"], method, actor.person, rows)
    try:
        with transaction.atomic():
            split = CostSplit.objects.create(
                family_group=family_group, paid_by=actor.person, created_by=actor, total=terms["amount"], payer_share=own,
                currency=terms["currency"], reason=terms["reason"], happened_on=terms["happened_on"], method=method, client_key=key)
            made = [_debt_for(split, actor, family_group, row, part) for row, part in zip(rows, parts)
                    if not (row["person"] is not None and row["person"].id == actor.person.id)]
    except IntegrityError:
        if key and (done := CostSplit.objects.filter(created_by=actor, client_key=key).first()):
            return done
        raise
    for debt in made:
        if debt.borrower_id:
            d.tell(debt.borrower, debt, f"{actor.person.display_name} says you share a cost of {d.amount_text(debt, split.total)}",
                   f"Your part is {d.amount_text(debt, debt.amount)}. {split.reason}", asks=True)
    return split


def _debt_for(split, actor, family_group, row, part) -> PersonDebt:
    outside = row["person"] is None
    debt = PersonDebt.objects.create(
        family_group=family_group, lender=split.paid_by, borrower=row["person"], outside_name=row["name"], added_by=actor,
        amount=part, currency=split.currency, reason=split.reason, happened_on=split.happened_on, split=split,
        status=PersonDebt.Status.AGREED if outside else PersonDebt.Status.WAITING)
    d.event(debt, actor, f"{split.paid_by.display_name} paid {d.amount_text(debt, split.total)}; this is a part of it.")
    return debt


def view_for(split, account) -> dict | None:
    """What this person may know of a split: the payer sees every part; a sharer only the total, their own part and the payer."""
    if split is None:
        return None
    base = {"id": str(split.id), "total": str(split.total), "currency": split.currency, "paid_by": split.paid_by.display_name,
            "method": split.method, "payer_share": str(split.payer_share)}
    if split.paid_by_id != account.person_id:
        return {k: base[k] for k in ("id", "total", "currency", "paid_by")}
    shares = split.debts.select_related("borrower").order_by("created_at")
    return {**base, "i_paid": True, "shares": [
        {"debt_id": str(x.id), "who": x.borrower.display_name if x.borrower_id else x.outside_name, "amount": str(x.amount),
         "status": x.status, "outside": bool(x.outside_name)} for x in shares]}


def mine_splits(account, family_group):
    return CostSplit.objects.filter(family_group=family_group, paid_by_id=account.person_id).order_by("-created_at")
