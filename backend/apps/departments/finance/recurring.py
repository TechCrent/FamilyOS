"""Expected money out: wages and other regular payments.

Money in has expected entries and contribution plans; this is the same for money out. Each date a payment falls due is
marked by whoever holds the money: paid (which records the money out), part paid or not paid, with a reason. An
approver then takes note: they acknowledge it or raise a concern. Nothing here moves money until it's marked paid."""

from __future__ import annotations

import datetime

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.text import money_text

from . import ledger, marks, services
from .models import ZERO, LedgerAccount, PaymentDue, RegularPayment, Transaction

F = RegularPayment.Frequency
S = PaymentDue.Status
MONTHS = {F.MONTHLY: 1, F.QUARTERLY: 3, F.ANNUAL: 12}
AHEAD = datetime.timedelta(days=31)
REMIND_BEFORE = datetime.timedelta(days=3)
REMIND_AGAIN = datetime.timedelta(days=7)
OPEN = (S.EXPECTED, S.PART_PAID)
PAYABLE = (*OPEN, S.NOT_PAID)
CHANGEABLE = {"name", "payee", "amount", "account_id", "category_id", "ends_on", "note"}


def _text(value, what: str, limit: int = 255) -> str:
    value = (value or "").strip()
    if not value:
        raise ValidationPlatformError(what)
    return value[:limit]


def _category(entity, category_id) -> LedgerAccount:
    found = services._release_category(entity, category_id)
    if found is None:
        raise ValidationPlatformError("This book has no spending category to record it under.")
    return found


def create(*, actor, entity, name, payee, amount, frequency, starts_on, account_id=None, category_id=None, ends_on=None,
           note="", marks_rows=None) -> RegularPayment:
    services.require(actor, entity, "manage")
    if frequency not in F.values:
        raise ValidationPlatformError("Choose how often it's paid.")
    start = services._parse_date(starts_on, "first date")
    end = services._parse_date(ends_on, "last date") if ends_on else None
    if end and end < start:
        raise ValidationPlatformError("The last date is before the first.")
    account = services._account(entity, account_id or entity.default_account_id, multi=True)  # its keeper picks the place
    with transaction.atomic():
        plan = RegularPayment.objects.create(
            entity=entity, name=_text(name, "Name the payment.", 128), payee=_text(payee, "Say who is paid."),
            amount=services.positive(amount), currency=account.currency, frequency=frequency, starts_on=start, ends_on=end,
            account=account, category=_category(entity, category_id), note=(note or "").strip(), created_by=actor)
        if marks_rows:  # the places it belongs to: each date paid carries them (its part, if only part is paid)
            marks.set_marks(actor=actor, carrier=plan, rows=marks_rows)
        generate(plan)
        services._event(entity, actor, "regular_created",
                        f"{plan.name} for {plan.payee}: {money_text(plan.currency, plan.amount)} {plan.get_frequency_display().lower()}", plan)
    services._notify(services.approvers(entity, exclude=[actor]), entity, f"New regular payment: {plan.name}",
                     f"{money_text(plan.currency, plan.amount)} to {plan.payee}, {plan.get_frequency_display().lower()}, from {services._day(start)}.", plan.entity)
    return plan


def _dates(plan: RegularPayment, until: datetime.date):
    if plan.frequency == F.ONE_TIME:
        yield plan.starts_on
        return
    n, day = 0, plan.starts_on
    while day <= until and (plan.ends_on is None or day <= plan.ends_on):
        yield day
        n += 1
        # Counted from the first date each time, so a month-end payment stays at the month end.
        day = (plan.starts_on + datetime.timedelta(days=7 * n) if plan.frequency == F.WEEKLY
               else services._add_months(plan.starts_on, MONTHS[plan.frequency] * n))


def generate(plan: RegularPayment, until: datetime.date | None = None) -> int:
    """Adds the dates up to about a month ahead. Safe to repeat."""
    if not plan.is_active:
        return 0
    wanted = set(_dates(plan, until or timezone.localdate() + AHEAD)) - set(plan.dues.values_list("due_on", flat=True))
    PaymentDue.objects.bulk_create([PaymentDue(plan=plan, due_on=d, amount_due=plan.amount) for d in sorted(wanted)],
                                   ignore_conflicts=True)
    return len(wanted)


def change(*, actor, plan: RegularPayment, changes: dict, reason: str) -> RegularPayment:
    """A new amount applies to dates nobody has marked yet."""
    entity = plan.entity
    services.require(actor, entity, "manage")
    reason = _text(reason, "Say why it's changing.")
    unknown = set(changes) - CHANGEABLE
    if unknown:
        raise ValidationPlatformError(f"These can't be changed: {', '.join(sorted(unknown))}.")
    with transaction.atomic():
        plan = RegularPayment.objects.select_for_update(of=("self",)).select_related("entity", "account").get(pk=plan.pk)
        if not plan.is_active:
            raise ValidationPlatformError("This payment has been stopped.")
        if "name" in changes:
            plan.name = _text(changes["name"], "Name the payment.", 128)
        if "payee" in changes:
            plan.payee = _text(changes["payee"], "Say who is paid.")
        if "note" in changes:
            plan.note = (changes["note"] or "").strip()
        if "category_id" in changes:
            plan.category = _category(entity, changes["category_id"])
        if "account_id" in changes:
            account = services._account(entity, changes["account_id"], multi=True)
            if account.currency != plan.currency:
                raise ValidationPlatformError(f"Choose a {plan.currency} account.")
            plan.account = account
        unmarked = plan.dues.filter(status=S.EXPECTED, marked_at__isnull=True)
        if "ends_on" in changes:
            plan.ends_on = services._parse_date(changes["ends_on"], "last date") if changes["ends_on"] else None
            if plan.ends_on:
                if plan.ends_on < plan.starts_on:
                    raise ValidationPlatformError("The last date is before the first.")
                unmarked.filter(due_on__gt=plan.ends_on).delete()
        if "amount" in changes:
            new_amount = services.positive(changes["amount"])
            marks.shrink(plan, new_amount)  # its marks never add up to more than it
            plan.amount = new_amount
            unmarked.update(amount_due=plan.amount)
        plan.save()
        generate(plan)
        services._event(entity, actor, "regular_changed", f"{plan.name} changed ({', '.join(sorted(changes))}): {reason}", plan)
    services._notify(services.approvers(entity, exclude=[actor]), entity, f"Regular payment changed: {plan.name}", reason, plan.entity)
    return plan


def stop(*, actor, plan: RegularPayment, reason: str) -> RegularPayment:
    """No more dates. What's already fallen due, and everything marked, stays."""
    services.require(actor, plan.entity, "manage")
    reason = _text(reason, "Say why it's stopping.")
    with transaction.atomic():
        plan = RegularPayment.objects.select_for_update(of=("self",)).select_related("entity").get(pk=plan.pk)
        if not plan.is_active:
            raise ValidationPlatformError("This payment has already been stopped.")
        plan.is_active, plan.stopped_reason = False, reason
        plan.save(update_fields=["is_active", "stopped_reason", "updated_at"])
        plan.dues.filter(status=S.EXPECTED, marked_at__isnull=True, due_on__gt=timezone.localdate()).delete()
        services._event(plan.entity, actor, "regular_stopped", f"{plan.name} stopped: {reason}", plan)
    services._notify(services.approvers(plan.entity, exclude=[actor]), plan.entity, f"Regular payment stopped: {plan.name}", reason, plan.entity)
    return plan


# --- marking (who holds the money) ------------------------------------------------------------------


def _locked(due: PaymentDue) -> PaymentDue:
    return PaymentDue.objects.select_for_update(of=("self",)).select_related(
        "plan__entity", "plan__account", "plan__category", "marked_by").get(pk=due.pk)


def _may_mark(account, due) -> bool:
    return services.may_move(account, due.plan.account)


def _check_marker(actor, due):
    if not _may_mark(actor, due):
        raise PermissionDeniedError("Only the keeper of the account that pays it marks this.")


def _noters(due, marker) -> list:
    """The approvers who take note: never whoever marked it. A personal book has none."""
    entity = due.plan.entity
    return [] if entity.is_personal else services.approvers(entity, exclude=[marker])


def _marked(due, actor, status, reason) -> list:
    """Saves the marking and starts a new wait for an approver. Returns who to tell."""
    tell = _noters(due, actor)
    due.status, due.reason, due.marked_by, due.marked_at = status, reason, actor, timezone.now()
    due.waiting, due.acknowledged_by, due.acknowledged_at, due.concern, due.reminded_at = bool(tell), None, None, "", None
    due.save()
    return tell


@transaction.atomic  # with its own notices, so nobody hears about the same money twice (money_notices)
def mark_paid(*, actor, due: PaymentDue, amount=None, date=None, account_id=None, reference="", reason="") -> PaymentDue:
    """Records the money out. Less than what's owed needs a reason, and the rest stays payable."""
    reason = (reason or "").strip()
    with transaction.atomic():
        due = _locked(due)
        plan, entity = due.plan, due.plan.entity
        _check_marker(actor, due)
        if due.status not in PAYABLE:
            raise ValidationPlatformError("This has already been paid.")
        day = services._parse_date(date) if date else timezone.localdate()
        if day > timezone.localdate():
            raise ValidationPlatformError("It can't have been paid on a date that hasn't come yet.")
        paid = services.positive(amount) if amount not in (None, "") else due.outstanding
        if paid > due.outstanding:
            raise ValidationPlatformError(f"That's more than the {due.outstanding} still to pay.")
        if paid < due.outstanding and not reason:
            raise ValidationPlatformError("Say why it isn't the full amount.")
        account = services._account(entity, account_id or plan.account_id)
        services.require_move(actor, account, "pay from it")
        if account.currency != plan.currency:
            raise ValidationPlatformError(f"Pay it from a {plan.currency} account.")
        tx = Transaction.objects.create(
            entity=entity, kind=Transaction.Kind.EXPENSE, status=Transaction.Status.SETTLED, date=day, amount=paid,
            currency=account.currency, exchange_rate=ledger.rate_for(entity, account.currency, day, None),
            description=f"{plan.name}, due {services._day(due.due_on)}"[:255], account=account, category=plan.category,
            counterparty=plan.payee, external_reference=(reference or "").strip()[:128], created_by=actor,
            source_type="payment_due", source_id=str(due.id))
        services._post_tx(tx, actor)
        marks.carry(marks.first_marked(due, plan) or plan, tx, amount=paid)
        due.amount_paid += paid
        tell = _marked(due, actor, S.PAID if due.amount_paid >= due.amount_due else S.PART_PAID, reason)
        words = "paid" if due.status == S.PAID else "part paid"
        services._event(entity, actor, "regular_paid",
                        f"{plan.name} due {services._day(due.due_on)}: {money_text(plan.currency, paid)} {words}" + (f": {reason}" if reason else ""), due)
    services._check_budget_alert(tx)
    services._notify(tell, entity, f"{plan.name} {words}: {money_text(plan.currency, paid)}",
                     f"To {plan.payee}, due {services._day(due.due_on)}, marked by {actor.username}. {reason}".strip(), due.plan.entity)
    return due


def mark_not_paid(*, actor, due: PaymentDue, reason: str) -> PaymentDue:
    """Nothing is recorded in the book. It can still be paid later."""
    with transaction.atomic():
        due = _locked(due)
        plan = due.plan
        _check_marker(actor, due)
        reason = _text(reason, "Say why it wasn't paid.", 2000)
        if due.status not in OPEN:
            raise ValidationPlatformError("This has already been marked.")
        if due.amount_paid > 0:
            raise ValidationPlatformError("Part of it was paid. The rest can still be paid.")
        tell = _marked(due, actor, S.NOT_PAID, reason)
        services._event(plan.entity, actor, "regular_not_paid", f"{plan.name} due {services._day(due.due_on)} not paid: {reason}", due)
    services._notify(tell, plan.entity, f"{plan.name} not paid", f"Due {services._day(due.due_on)}, marked by {actor.username}: {reason}", due.plan.entity)
    return due


def unwind(tx: Transaction) -> None:
    """The money-out entry was reversed: the payment is owed again. Called inside the reversal's own transaction."""
    due = PaymentDue.objects.select_for_update().filter(id=tx.source_id).first()
    if due is None:
        return
    due.amount_paid = max(due.amount_paid - tx.amount, ZERO)
    due.status = S.PART_PAID if due.amount_paid > 0 else S.EXPECTED
    due.waiting, due.acknowledged_by, due.acknowledged_at, due.concern = False, None, None, ""
    due.save()


# --- taking note (the approvers) --------------------------------------------------------------------


def _may_note(account, due) -> bool:
    if not due.waiting or services._same(due.marked_by, account):
        return False
    a = services.access_of(account, due.plan.entity)
    return a.approve and not a.minor and not a.via_emergency


def _check_noter(actor, due):
    if not services.access_of(actor, due.plan.entity).approve:
        raise PermissionDeniedError("Only an approver of this fund does this.")
    if not due.waiting:
        raise ValidationPlatformError("This isn't waiting for an approver.")
    if not _may_note(actor, due):
        raise PermissionDeniedError("Another approver has to look at this.")


def _noted(*, actor, due, action: str, concern: str = "") -> PaymentDue:
    with transaction.atomic():
        due = _locked(due)
        _check_noter(actor, due)
        due.waiting, due.acknowledged_by, due.acknowledged_at, due.concern = False, actor, timezone.now(), concern
        due.save()
        services._event(due.plan.entity, actor, action, f"{due.plan.name} due {services._day(due.due_on)}: "
                        + (f"concern: {concern}" if concern else "acknowledged"), due)
    return due


def acknowledge(*, actor, due: PaymentDue) -> PaymentDue:
    due = _noted(actor=actor, due=due, action="regular_acknowledged")
    services._notify([due.marked_by], due.plan.entity, f"{actor.username} acknowledged {due.plan.name}",
                     f"Due {services._day(due.due_on)}.", due.plan.entity)
    return due


def raise_concern(*, actor, due: PaymentDue, reason: str) -> PaymentDue:
    """Recorded and told to the keepers and the other approvers; nothing is reversed automatically."""
    reason = _text(reason, "Say what the concern is.", 2000)
    due = _noted(actor=actor, due=due, action="regular_concern", concern=reason)
    entity = due.plan.entity
    services._notify([due.marked_by, *services.keeper_or_managers(due.plan.account), *services.approvers(entity, exclude=[actor])], entity,
                     f"Concern raised about {due.plan.name}", f"Due {services._day(due.due_on)}: {reason}", due.plan.entity)
    return due


# --- what people see --------------------------------------------------------------------------------


def actions(account, due) -> dict:
    mine = _may_mark(account, due)
    return {"pay": mine and due.status in PAYABLE, "not_paid": mine and due.status in OPEN and due.amount_paid == 0,
            "acknowledge": _may_note(account, due)}


def to_act(*, account, family_group) -> list[PaymentDue]:
    """What waits for this person across their books: to mark (due by now) or to acknowledge."""
    books = [e.id for e in services.visible_entities(account=account, family_group=family_group)]
    rows = PaymentDue.objects.filter(plan__entity__in=books).select_related("plan__entity", "plan__account", "marked_by", "acknowledged_by")
    due = [d for d in rows.filter(status__in=OPEN, due_on__lte=timezone.localdate()) if _may_mark(account, d)]
    note = [d for d in rows.filter(waiting=True) if _may_note(account, d)]
    return sorted({d.id: d for d in (*due, *note)}.values(), key=lambda d: d.due_on)


def upcoming(*, account, family_group) -> list[PaymentDue]:
    """Money still to go out, or marked and waiting for an approver, in the books this person may look into."""
    books = [e.id for e in services.visible_entities(account=account, family_group=family_group)
             if (a := services.access_of(account, e)).view and not a.minor]
    return list(PaymentDue.objects.filter(Q(status__in=OPEN) | Q(waiting=True), plan__entity__in=books)
                .select_related("plan__entity", "marked_by").order_by("due_on")[:100])


# --- every day -------------------------------------------------------------------------------------


def remind() -> int:
    """Adds the coming dates; reminds the keepers of what's due and the approvers of what waits for them, weekly."""
    today, now, sent = timezone.localdate(), timezone.now(), 0
    for plan in RegularPayment.objects.filter(is_active=True, entity__is_archived=False).select_related("entity"):
        generate(plan)
    rows = PaymentDue.objects.filter(plan__entity__is_archived=False).exclude(reminded_at__gt=now - REMIND_AGAIN).select_related(
        "plan__entity__owner_person", "plan__account__keeper", "marked_by")
    for due in rows.filter(status__in=OPEN, due_on__lte=today + REMIND_BEFORE, waiting=False):
        entity = due.plan.entity
        late = due.due_on < today
        who = services.owner_side(entity) if entity.is_personal else services.keeper_or_managers(due.plan.account)
        services._notify(who, entity, f"{'Not marked yet' if late else 'To pay'}: {due.plan.name}",
                         f"{money_text(due.plan.currency, due.outstanding)} to {due.plan.payee}, due {services._day(due.due_on)}.", due.plan.entity)
        sent += _reminded(due, now, len(who))
    for due in rows.filter(waiting=True, marked_at__lt=now - REMIND_AGAIN):
        who = _noters(due, due.marked_by)
        services._notify(who, due.plan.entity, f"Still to acknowledge: {due.plan.name}", f"Due {services._day(due.due_on)}.", due.plan.entity)
        sent += _reminded(due, now, len(who))
    return sent


def _reminded(due, now, told: int) -> int:
    PaymentDue.objects.filter(pk=due.pk).update(reminded_at=now)
    return told
