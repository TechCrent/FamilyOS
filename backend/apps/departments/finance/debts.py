"""Debts between people: who may see and do what, the sums, and the plain steps.

Privacy first. Only the two people on a debt ever see it, its amount, its note, or that it exists. Anyone else who asks for its id
gets the same answer as for an id that was never there (`get_debt`), the console and administrators included. Nothing here is
written to the activity log (the routes are in the recorder's SKIP_ROUTES): its lines show who acted, which would tell the console
that a debt exists. DebtEvent is the history, and only the two people read it.

What is still owed is never stored: it is worked out here from the confirmed repayments, and every money step locks the debt row."""

from __future__ import annotations

import datetime
import uuid
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.text import money_text
from apps.platform.identity.models import Person

from . import ledger, services
from .models import ZERO
from .models_debts import CostSplit, DebtChange, DebtEvent, DebtRepayment, PersonDebt

S, R, C = PersonDebt.Status, DebtRepayment.Status, DebtChange.Status
LENDER, BORROWER = "lender", "borrower"
NOT_FOUND = "Not found, or you don't have access to it."
ASK_PREVIEW, NEWS_PREVIEW = "A debt needs your answer", "A debt has news"  # what a locked screen shows: no name, no amount
OPEN_STATUSES = (S.AGREED,)


# --- who may see and act -------------------------------------------------------------------------------------------------


def side_of(account, debt) -> str | None:
    """Which side of this debt the account's person is, or None for everyone else. An outside debt is only its writer's."""
    person_id = getattr(account, "person_id", None)
    if person_id is None or (debt.outside_name and debt.added_by_id != account.id):
        return None
    if debt.lender_id == person_id:
        return LENDER
    return BORROWER if debt.borrower_id == person_id else None


def can_see(account, debt) -> bool:
    return side_of(account, debt) is not None


def mine(account, family_group):
    """Every debt this person is on, whatever its state (someone who left keeps reading their own)."""
    from django.db.models import Q

    person_id = getattr(account, "person_id", None)
    if person_id is None:
        return PersonDebt.objects.none()
    both = Q(lender_id=person_id) | Q(borrower_id=person_id)
    return PersonDebt.objects.filter(both, family_group=family_group).exclude(~Q(outside_name="") & ~Q(added_by=account))


def get_debt(account, family_group, debt_id, *, lock=False) -> PersonDebt:
    """The debt if this account is on it. Missing and not-yours look exactly the same."""
    qs = mine(account, family_group).filter(id=debt_id)
    debt = (qs.select_for_update(of=("self",)) if lock else qs).first()
    if debt is None:
        raise PermissionDeniedError(NOT_FOUND)
    return debt


def check_actor(account, family_group, who="You") -> None:
    """Writing needs an active adult family member. Circle people and under-18s are out."""
    if services.is_circle(account):
        raise ValidationPlatformError("Debts are for members of the family.")
    services._adult_member(account, family_group, who)


def other_person(debt, account) -> Person | None:
    return debt.borrower if side_of(account, debt) == LENDER else debt.lender


def other_name(debt, account) -> str:
    other = other_person(debt, account)
    return other.display_name if other is not None else debt.outside_name


def account_of(person):
    found = services.accounts_of(person)
    return found[0] if found else None


def candidates(account, family_group) -> list[dict]:
    """Who this person may name: active adult members with a sign-in, not themselves. For the picker."""
    from apps.departments.families.models import FamilyMembership

    rows = FamilyMembership.objects.filter(family_group=family_group, status=FamilyMembership.MembershipStatus.ACTIVE).exclude(
        person_id=account.person_id).select_related("person")
    out = []
    for row in rows:
        other = account_of(row.person)
        if other is not None and other.is_active and not services.is_circle(other) and not services.is_child(other):
            out.append({"person_id": str(row.person_id), "name": row.person.display_name})
    return sorted(out, key=lambda x: x["name"].lower())


# --- sums ----------------------------------------------------------------------------------------------------------------


def _sum(qs) -> Decimal:
    return qs.aggregate(t=Sum("amount"))["t"] or ZERO


def confirmed(debt) -> Decimal:
    return _sum(debt.repayments.filter(status=R.CONFIRMED))


def waiting(debt) -> Decimal:
    return _sum(debt.repayments.filter(status=R.WAITING, forgiven=False))


def left(debt) -> Decimal:
    return debt.amount - confirmed(debt)


def room(debt) -> Decimal:
    """What may still be recorded: what is left, less what is already waiting for a yes."""
    return left(debt) - waiting(debt)


def resettle(debt) -> None:
    """Closed when nothing is left; open again if a change or an undo brought something back."""
    if debt.status not in (S.AGREED, S.SETTLED, S.FORGIVEN):
        return
    done = debt.repayments.filter(status=R.CONFIRMED)
    if _sum(done) >= debt.amount:
        debt.status = S.SETTLED if done.filter(forgiven=False).exists() else S.FORGIVEN
    else:
        debt.status = S.AGREED
    debt.save(update_fields=["status", "updated_at"])


# --- small helpers -------------------------------------------------------------------------------------------------------


def text(value, what, limit=255) -> str:
    value = (value or "").strip()
    if not value:
        raise ValidationPlatformError(f"Say {what}.")
    return value[:limit]


def key_of(value) -> str | None:
    value = (str(value).strip() if value else "")[:64]
    return value or None


def date_of(value, what="date") -> datetime.date:
    return services._parse_date(value, what)


def person_of(person_id) -> Person:
    try:
        person = Person.objects.filter(id=uuid.UUID(str(person_id))).first()
    except (ValueError, ValidationError):
        person = None
    if person is None:
        raise ValidationPlatformError("Choose a member of the family.")
    return person


def member_person(person_id, family_group, what="That person") -> Person:
    person = person_of(person_id)
    account = account_of(person)
    if account is None or services.is_circle(account):
        raise ValidationPlatformError("Choose a member of the family.")
    services._adult_member(account, family_group, what)
    return person


def event(debt, by, words) -> None:
    DebtEvent.objects.create(debt=debt, by=by, text=words[:500])


def tell(person, debt, title, body="", *, asks=False) -> None:
    """Tell the other person. The title may name who did it; a locked screen only ever says that something needs them."""
    from apps.platform.notifications.services import create_notification

    account = account_of(person) if person is not None else None
    if account is None or not account.is_active:
        return
    create_notification(recipient=account, department="D07", title=title[:255], body=body, family_group=debt.family_group,
                        locked_preview=ASK_PREVIEW if asks else NEWS_PREVIEW, source_object_type="PersonDebt",
                        source_object_id=str(debt.id))


def amount_text(debt, value) -> str:
    return money_text(debt.currency, value)


# --- adding, answering, changing --------------------------------------------------------------------------------------


def _new_terms(*, amount, currency, reason, happened_on, pay_back_by) -> dict:
    today = timezone.localdate()
    when = date_of(happened_on, "date") if happened_on else today
    if when > today:
        raise ValidationPlatformError("The date can't be in the future.")
    due = date_of(pay_back_by, "pay-back date") if pay_back_by else None
    if due is not None and due < when:
        raise ValidationPlatformError("Pay-back can't be before the day it happened.")
    return {"amount": ledger.positive(amount), "currency": ledger.currency(currency), "reason": text(reason, "what it was for"),
            "happened_on": when, "pay_back_by": due}


def add_debt(*, actor, family_group, direction, person_id=None, outside_name="", amount, currency, reason, happened_on=None,
             pay_back_by=None, client_key=None) -> PersonDebt:
    """direction: "lent" (I lent) or "borrowed" (I owe them). A name instead of a person makes a private outside debt."""
    check_actor(actor, family_group)
    key = key_of(client_key)
    done = PersonDebt.objects.filter(added_by=actor, client_key=key).first() if key else None
    if done is not None:
        return done
    if direction not in ("lent", "borrowed"):
        raise ValidationPlatformError("Say whether you lent it or owe it.")
    terms = _new_terms(amount=amount, currency=currency, reason=reason, happened_on=happened_on, pay_back_by=pay_back_by)
    me = actor.person
    other, outside = None, ""
    if person_id:
        other = member_person(person_id, family_group)
        if other.id == me.id:
            raise ValidationPlatformError("Choose someone other than yourself.")
    else:
        outside = text(outside_name, "who it is with", 120)
    lender, borrower = (me, other) if direction == "lent" else (other, me)
    try:
        with transaction.atomic():
            debt = PersonDebt.objects.create(
                family_group=family_group, lender=lender, borrower=borrower, outside_name=outside, added_by=actor, client_key=key,
                status=S.AGREED if outside else S.WAITING, **terms)
            event(debt, actor, f"{me.display_name} added this: {amount_text(debt, debt.amount)}, {debt.reason}.")
    except IntegrityError:
        if key and (done := PersonDebt.objects.filter(added_by=actor, client_key=key).first()):
            return done
        raise
    if other is not None:
        tell(other, debt, f"{me.display_name} says {'you owe them' if direction == 'lent' else 'they owe you'} "
             f"{amount_text(debt, debt.amount)}", debt.reason, asks=True)
    return debt


def answer(*, actor, family_group, debt_id, accept: bool, reason="") -> PersonDebt:
    """The other person says yes or no to a debt someone added with them."""
    check_actor(actor, family_group)
    with transaction.atomic():
        debt = get_debt(actor, family_group, debt_id, lock=True)
        if debt.outside_name or debt.added_by_id == actor.id:
            raise ValidationPlatformError("It is for the other person to answer.")
        if debt.status != S.WAITING:
            raise ValidationPlatformError("This isn't waiting for an answer any more.")
        reason = (reason or "").strip()
        if not accept and not reason:
            raise ValidationPlatformError("Say why, so they know what to change.")
        debt.status, debt.decided_at = (S.AGREED, timezone.now()) if accept else (S.DECLINED, timezone.now())
        debt.decline_reason = "" if accept else reason[:255]
        debt.save(update_fields=["status", "decline_reason", "decided_at", "updated_at"])
        who = actor.person.display_name
        event(debt, actor, f"{who} agreed." if accept else f"{who} said no: {reason}")
    adder = debt.added_by.person if debt.added_by_id else None
    tell(adder, debt, f"{actor.person.display_name} {'agreed to' if accept else 'said no to'} a debt of "
         f"{amount_text(debt, debt.amount)}", "" if accept else reason)
    return debt


def change_before_yes(*, actor, family_group, debt_id, **fields) -> PersonDebt:
    """The person who added it may change it and ask again, while it waits or after a no."""
    check_actor(actor, family_group)
    with transaction.atomic():
        debt = get_debt(actor, family_group, debt_id, lock=True)
        if debt.added_by_id != actor.id or debt.status not in (S.WAITING, S.DECLINED):
            raise ValidationPlatformError("It can only be changed by whoever added it, before it is agreed.")
        terms = _merged_terms(debt, fields)
        if debt.split_id and terms["amount"] != debt.amount:  # the parts of a shared cost add up to its total
            raise ValidationPlatformError("This is a part of a shared cost, so its amount can't change. Withdraw it and split the cost again.")
        for name, value in terms.items():
            setattr(debt, name, value)
        debt.status, debt.decline_reason, debt.decided_at = S.WAITING, "", None
        debt.save()
        event(debt, actor, f"{actor.person.display_name} changed it and asked again: {amount_text(debt, debt.amount)}, {debt.reason}.")
    tell(other_person(debt, actor), debt, f"{actor.person.display_name} changed a debt and asks again",
         f"{amount_text(debt, debt.amount)}, {debt.reason}", asks=True)
    return debt


def _merged_terms(debt, fields) -> dict:
    """The debt's terms with the given ones changed, checked together."""
    return _new_terms(
        amount=fields.get("amount") or debt.amount, currency=debt.currency, reason=fields.get("reason") or debt.reason,
        happened_on=fields.get("happened_on") or debt.happened_on,
        pay_back_by=(None if fields.get("clear_pay_back_by") else (fields.get("pay_back_by") or debt.pay_back_by)))


def withdraw(*, actor, family_group, debt_id) -> PersonDebt:
    """Take back what you added: before it is agreed, or an outside one you no longer want. Nothing counted is ever deleted."""
    check_actor(actor, family_group)
    with transaction.atomic():
        debt = get_debt(actor, family_group, debt_id, lock=True)
        allowed = debt.status in (S.WAITING, S.DECLINED) or (debt.outside_name and debt.status in OPEN_STATUSES)
        if debt.added_by_id != actor.id or not allowed:
            raise ValidationPlatformError("This can't be withdrawn now.")
        if debt.repayments.filter(status=R.CONFIRMED).exists():
            raise ValidationPlatformError("Something was already paid on it, so it can't be withdrawn.")
        debt.status = S.WITHDRAWN
        debt.save(update_fields=["status", "updated_at"])
        event(debt, actor, f"{actor.person.display_name} withdrew it.")
    tell(other_person(debt, actor), debt, f"{actor.person.display_name} withdrew a debt they added", "")
    return debt


# --- changes to an agreed debt -----------------------------------------------------------------------------------------


def propose_change(*, actor, family_group, debt_id, why="", **fields) -> PersonDebt:
    """An agreed debt changes only with the other person's yes. An outside one has no one to ask."""
    check_actor(actor, family_group)
    with transaction.atomic():
        debt = get_debt(actor, family_group, debt_id, lock=True)
        if debt.status != S.AGREED:
            raise ValidationPlatformError("Only an agreed debt that is still open can be changed.")
        terms = _merged_terms(debt, fields)
        if terms["amount"] < confirmed(debt) + waiting(debt):
            raise ValidationPlatformError("It can't be less than what has been paid back or is waiting to be.")
        if debt.outside_name:
            return _apply(debt, actor, terms)
        if debt.changes.filter(status=C.WAITING).exists():
            raise ValidationPlatformError("A change is already waiting for an answer.")
        change = DebtChange.objects.create(
            debt=debt, proposed_by=actor, amount=terms["amount"], reason=terms["reason"], happened_on=terms["happened_on"],
            pay_back_by=terms["pay_back_by"], clear_pay_back_by=terms["pay_back_by"] is None, why=(why or "").strip()[:255])
        event(debt, actor, f"{actor.person.display_name} asks to change it to {amount_text(debt, terms['amount'])}, {terms['reason']}.")
    tell(other_person(debt, actor), debt, f"{actor.person.display_name} asks to change a debt", change.why, asks=True)
    return debt


def _apply(debt, actor, terms) -> PersonDebt:
    for name, value in terms.items():
        setattr(debt, name, value)
    debt.save()
    resettle(debt)
    event(debt, actor, f"Changed to {amount_text(debt, debt.amount)}, {debt.reason}.")
    return debt


def answer_change(*, actor, family_group, debt_id, change_id, accept: bool, reason="") -> PersonDebt:
    check_actor(actor, family_group)
    with transaction.atomic():
        debt = get_debt(actor, family_group, debt_id, lock=True)
        change = debt.changes.filter(id=change_id, status=C.WAITING).first()
        if change is None or change.proposed_by_id == actor.id:
            raise ValidationPlatformError("There is no change here waiting for you.")
        reason = (reason or "").strip()
        if not accept and not reason:
            raise ValidationPlatformError("Say why, so they know what to change.")
        change.status, change.decided_reason = (C.ACCEPTED if accept else C.DECLINED), reason[:255]
        change.save(update_fields=["status", "decided_reason", "updated_at"])
        who = actor.person.display_name
        if accept:
            terms = _merged_terms(debt, {"amount": change.amount, "reason": change.reason, "happened_on": change.happened_on,
                                         "pay_back_by": change.pay_back_by, "clear_pay_back_by": change.clear_pay_back_by})
            if terms["amount"] < confirmed(debt) + waiting(debt):
                raise ValidationPlatformError("More was paid back since it was asked. It would have to be asked again.")
            _apply(debt, actor, terms)
        else:
            event(debt, actor, f"{who} didn't agree to the change: {reason}")
    tell(change.proposed_by.person if change.proposed_by_id else None, debt,
         f"{actor.person.display_name} {'agreed to' if accept else 'said no to'} your change", "" if accept else reason)
    return debt


def withdraw_change(*, actor, family_group, debt_id, change_id) -> PersonDebt:
    check_actor(actor, family_group)
    with transaction.atomic():
        debt = get_debt(actor, family_group, debt_id, lock=True)
        change = debt.changes.filter(id=change_id, status=C.WAITING, proposed_by=actor).first()
        if change is None:
            raise ValidationPlatformError("There is no change of yours waiting.")
        change.status = C.WITHDRAWN
        change.save(update_fields=["status", "updated_at"])
        event(debt, actor, f"{actor.person.display_name} took back the change.")
    return debt


# --- disputes, reminders ---------------------------------------------------------------------------------------------


def dispute(*, actor, family_group, debt_id, reason) -> PersonDebt:
    """Either person may say something is wrong. It stays in the totals, marked, until both close it."""
    check_actor(actor, family_group)
    reason = text(reason, "what is wrong")
    with transaction.atomic():
        debt = get_debt(actor, family_group, debt_id, lock=True)
        if debt.outside_name or debt.status != S.AGREED or debt.disputed_at:
            raise ValidationPlatformError("This can't be disputed now.")
        debt.disputed_by, debt.dispute_reason, debt.disputed_at = actor, reason, timezone.now()
        debt.dispute_closed_lender = debt.dispute_closed_borrower = False
        debt.save()
        event(debt, actor, f"{actor.person.display_name} says something is wrong: {reason}")
    tell(other_person(debt, actor), debt, f"{actor.person.display_name} says something is wrong with a debt", reason, asks=True)
    return debt


def close_dispute(*, actor, family_group, debt_id) -> PersonDebt:
    check_actor(actor, family_group)
    with transaction.atomic():
        debt = get_debt(actor, family_group, debt_id, lock=True)
        if not debt.disputed_at:
            raise ValidationPlatformError("Nothing is in dispute.")
        if side_of(actor, debt) == LENDER:
            debt.dispute_closed_lender = True
        else:
            debt.dispute_closed_borrower = True
        both = debt.dispute_closed_lender and debt.dispute_closed_borrower
        if both:
            debt.disputed_by, debt.dispute_reason, debt.disputed_at = None, "", None
            debt.dispute_closed_lender = debt.dispute_closed_borrower = False
        debt.save()
        event(debt, actor, f"{actor.person.display_name} closed the dispute." + (" Both have, so it is closed." if both else ""))
    if both:
        tell(other_person(debt, actor), debt, "The dispute on a debt is closed", "")
    return debt


def nudge(*, actor, family_group, debt_id) -> PersonDebt:
    """The lender's own reminder, once a day."""
    check_actor(actor, family_group)
    today = timezone.localdate()
    with transaction.atomic():
        debt = get_debt(actor, family_group, debt_id, lock=True)
        if side_of(actor, debt) != LENDER or debt.outside_name or debt.status != S.AGREED:
            raise ValidationPlatformError("You can remind someone of a debt they owe you.")
        if debt.last_nudged_on == today:
            raise ValidationPlatformError("You already sent a reminder today.")
        debt.last_nudged_on = today
        debt.save(update_fields=["last_nudged_on", "updated_at"])
        event(debt, actor, f"{actor.person.display_name} sent a reminder.")
    tell(debt.borrower, debt, f"{actor.person.display_name} reminds you of a debt", f"{amount_text(debt, left(debt))} left")
    return debt


def merged(keep, dup) -> None:
    """Two records of one person became one: their debts go with them. One between the two can't be owed to themselves, so it stays."""
    PersonDebt.objects.filter(lender=dup).exclude(borrower=keep).update(lender=keep)
    PersonDebt.objects.filter(borrower=dup).exclude(lender=keep).update(borrower=keep)
    CostSplit.objects.filter(paid_by=dup).update(paid_by=keep)
