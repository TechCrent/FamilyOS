"""Family debt: money the family has borrowed.

It is a `Loan` with direction "borrowed" in a family book (never a personal one). The money itself is in the ledger:
the debt sits in "Loans taken", repayments take it down, interest paid is an expense. Nothing here is counted twice.

Who sees it: whoever may see the book's records (`view`), never someone under 18, never a Circle person.
Who acts: adding and editing needs manage access; a repayment is recorded by whoever may move money in the account it
comes from (never the lender); letting a debt go, cancelling one nobody repaid and undoing the latest repayment each
need one other adult's approval, through the same finance-changes flow as every other correction (family_debt_changes.py).
"""

from __future__ import annotations

import datetime
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.text import money_text

from . import keepers, ledger
from . import services as fin
from .ledger import Line, positive
from .models import FinanceEvent, FinancialEntity, Loan, Transaction

T = Transaction
L = Loan.Status
ZERO = Decimal("0.00")
SHOWN = (L.ACTIVE, L.SETTLED)
DUPLICATE_SECONDS = 20
REMIND_DAYS_BEFORE = 7
REMIND_EVERY_DAYS = 7


# --- who sees and who acts ----------------------------------------------------------------------------------------


def may_see(account, entity) -> bool:
    """Records of a family book, for someone who may see its records. Never a personal book."""
    if entity.is_personal or fin.is_circle(account):
        return False
    a = fin.access_of(account, entity)
    return bool(a.view and not a.minor)


def _can_manage(account, entity) -> bool:
    return may_see(account, entity) and fin.access_of(account, entity).manage and not fin.access_of(account, entity).via_emergency


def is_lender(account, loan) -> bool:
    return bool(loan.counterparty_person_id and getattr(account, "person_id", None) == loan.counterparty_person_id)


def _movable_accounts(account, entity) -> list:
    return [a for main in keepers.main_accounts(entity) for a in keepers.leaves(main)
            if a.status not in (a.Status.CLOSED, a.Status.FROZEN) and keepers.may_move(account, a)]


def may_repay(account, loan) -> bool:
    if loan.status != L.ACTIVE or not may_see(account, loan.entity) or is_lender(account, loan):
        return False
    return bool(_movable_accounts(account, loan.entity))


def books_for(account, family_group) -> list:
    return [e for e in fin.visible_entities(account=account, family_group=family_group) if may_see(account, e)]


def debts_for(account, family_group) -> list[Loan]:
    """The debts of every book this person may see, newest first."""
    books = books_for(account, family_group)
    return list(Loan.objects.filter(entity__in=books, direction=Loan.Direction.BORROWED, status__in=SHOWN)
                .select_related("entity", "counterparty_person", "created_by"))


def find_debt(account, family_group, loan_id) -> Loan:
    loan = Loan.objects.filter(id=loan_id, entity__family_group=family_group, entity__is_archived=False,
                               direction=Loan.Direction.BORROWED, status__in=(*SHOWN, L.CANCELLED)).select_related("entity", "counterparty_person").first()
    if loan is None or not may_see(account, loan.entity):
        raise PermissionDeniedError("Not found, or you don't have access to it.")
    return loan


# --- the figures --------------------------------------------------------------------------------------------------


def interest_due(loan, on=None) -> Decimal:
    """Interest owed on a day, as a repayment takes it: earlier interest nobody paid, and what has built up since."""
    if loan.status != L.ACTIVE:
        return ZERO
    return fin.loan_interest_due(loan, on or timezone.localdate())


def next_payment(loan) -> dict | None:
    """The next payment and its date: the first instalment not yet covered, or the pay-back date; None when there is no date."""
    if loan.status != L.ACTIVE:
        return None
    owed = loan.principal_outstanding + interest_due(loan)
    if loan.term_months:
        sch = fin.schedule(loan)
        paid, total, row = Decimal(sch["paid_to_date"]), ZERO, None
        for row in sch["rows"]:
            total += Decimal(row["payment"])
            if total > paid:
                return {"on": row["due_on"], "amount": str(min(total - paid, owed))}
        return {"on": row["due_on"], "amount": str(owed)} if row else None
    return {"on": str(loan.repay_by), "amount": str(owed)} if loan.repay_by else None


def is_overdue(loan) -> bool:
    nxt = next_payment(loan)
    return bool(nxt and datetime.date.fromisoformat(nxt["on"]) < timezone.localdate())


def progress(loan) -> str:
    """How much of what was borrowed has been dealt with (0 to 100), repaid or let go."""
    if not loan.principal or loan.status == L.CANCELLED:
        return "0"
    return str(int(((loan.principal - loan.principal_outstanding) / loan.principal * 100).to_integral_value()))


def totals(loans) -> list[dict]:
    """Still owed per currency (what is left to repay plus the interest due today), never added across currencies."""
    owed: dict[str, Decimal] = {}
    for ln in loans:
        if ln.status == L.ACTIVE:
            owed[ln.currency] = owed.get(ln.currency, ZERO) + ln.principal_outstanding + interest_due(ln)
    return [{"currency": c, "owed": str(v)} for c, v in sorted(owed.items())]


# --- showing it ---------------------------------------------------------------------------------------------------


def _name(account) -> str | None:
    from apps.surfaces.console import name_of

    return name_of(account)


def debt_dict(loan, account, detail: bool = False) -> dict:
    from . import family_debt_changes as ch

    due = interest_due(loan)
    can_manage = _can_manage(account, loan.entity)
    active = loan.status == L.ACTIVE
    latest = latest_payment(loan)
    data = {
        "id": str(loan.id), "reference": loan.reference, "lender": loan.counterparty,
        "lender_person_id": str(loan.counterparty_person_id) if loan.counterparty_person_id else None,
        "fund": {"id": str(loan.entity_id), "name": loan.entity.name}, "currency": loan.currency, "purpose": loan.purpose,
        "status": loan.status, "settled": loan.status == L.SETTLED, "borrowed": str(loan.principal),
        "repaid": "0.00" if loan.status == L.CANCELLED else str(loan.principal - loan.principal_outstanding - loan.forgiven), "left": str(loan.principal_outstanding),
        "forgiven": str(loan.forgiven), "interest_due": str(due), "interest_paid": str(loan.interest_paid),
        "owed_now": str(loan.principal_outstanding + due), "rate": pct(loan.annual_interest_rate),
        "term_months": loan.term_months, "first_due_on": str(loan.first_due_on) if loan.first_due_on else None,
        "repay_by": str(loan.repay_by) if loan.repay_by else None, "instalment": str(fin.instalment(loan)) if loan.term_months else None,
        "next": next_payment(loan), "overdue": is_overdue(loan), "progress": progress(loan), "opening": loan.opening,
        "owed_since": str(loan.owed_since) if loan.owed_since else None, "agreement_document_id": str(loan.agreement_document_id) if loan.agreement_document_id else None,
        "reason": loan.status_reason, "recorded_by": _name(loan.created_by) if loan.created_by_id else None, "recorded_on": loan.created_at,
        "waiting": ch.waiting_for_debt(loan, latest),
        "actions": {"repay": may_repay(account, loan), "edit": can_manage and loan.status != L.CANCELLED,
                    "let_go": can_manage and active and not ch.waiting_for_debt(loan, latest),
                    "cancel": can_manage and active and not has_payments(loan) and not ch.waiting_for_debt(loan, latest),
                    "undo": bool(active or loan.status == L.SETTLED) and latest is not None and ch.may_undo(account, latest)
                    and not ch.waiting_for_debt(loan, latest) and not loan.forgiven},
    }
    if detail:
        data.update(payments=[payment_dict(p) for p in loan.payments.select_related("account", "recorded_by")[:100]],
                    schedule=fin.schedule(loan) if loan.term_months else None, history=history(loan),
                    accounts=[{"id": str(a.id), "name": keepers.place_label(a)} for a in _movable_accounts(account, loan.entity)
                              if a.currency == loan.currency])
    return data


def pct(rate) -> str:
    """12.0000 -> "12", 7.5000 -> "7.5"."""
    return format(Decimal(rate).normalize(), "f") if rate else "0"


def payment_dict(p) -> dict:
    return {"id": str(p.id), "paid_on": str(p.paid_on), "amount": str(p.amount), "principal": str(p.principal), "interest": str(p.interest),
            "account": keepers.place_label(p.account), "by": _name(p.recorded_by) if p.recorded_by_id else None, "undone": p.undone_at is not None}


def history(loan) -> list[dict]:
    rows = FinanceEvent.objects.filter(entity_id=loan.entity_id, object_type="Loan", object_id=str(loan.id)).select_related("actor__person")[:60]
    return [{"at": r.created_at, "text": r.summary, "by": _name(r.actor) if r.actor_id else None} for r in rows]


def latest_payment(loan):
    return loan.payments.filter(undone_at__isnull=True).order_by("-created_at", "-paid_on").first()


def has_payments(loan) -> bool:
    return loan.payments.filter(undone_at__isnull=True).exists() or loan.interest_paid > 0 or loan.principal_outstanding != loan.principal


def funds_for(account, family_group) -> list[dict]:
    """The books a debt can be added to (manage access) and the accounts the person may put the money into."""
    out = []
    for e in books_for(account, family_group):
        if not _can_manage(account, e):
            continue
        out.append({"id": str(e.id), "name": e.name, "currency": e.primary_currency,
                    "accounts": [{"id": str(a.id), "name": keepers.place_label(a)} for a in _movable_accounts(account, e) if a.currency == e.primary_currency]})
    return out


def overview(account, family_group) -> dict:
    loans = debts_for(account, family_group)
    loans.sort(key=lambda ln: (ln.status != L.ACTIVE, not is_overdue(ln), (next_payment(ln) or {}).get("on") or "9999", ln.created_at))
    rows = [debt_dict(ln, account) for ln in loans]
    return {"totals": totals(loans), "open": [r for r in rows if r["status"] == L.ACTIVE], "paid": [r for r in rows if r["status"] == L.SETTLED],
            "funds": funds_for(account, family_group)}


# --- adding a debt ------------------------------------------------------------------------------------------------


def _lender(family_group, person_id, name: str):
    from apps.platform.authz.services import has_active_membership
    from apps.platform.identity.models import Person

    if person_id:
        person = Person.objects.filter(id=person_id).first()
        if person is None or not has_active_membership(person=person, family_group=family_group):
            raise ValidationPlatformError("Choose a member of this family.")
        return person, person.display_name[:255]
    name = (name or "").strip()
    if not name:
        raise ValidationPlatformError("Say who lent it.")
    return None, name[:255]


def _rate(value) -> Decimal:
    try:
        rate = Decimal(str(value or 0).replace(",", ""))
    except Exception:  # noqa: BLE001 - any parse failure is a bad rate
        raise ValidationPlatformError("Enter the yearly interest as a number between 0 and 100.") from None
    if not rate.is_finite() or rate < 0 or rate > 100:
        raise ValidationPlatformError("Enter the yearly interest as a number between 0 and 100.")
    return rate


def _terms(plan: str, term_months, first_due_on, repay_by) -> dict:
    """How it will be paid: monthly instalments, one date, or no date."""
    today = timezone.localdate()
    if plan == "instalments":
        try:
            term = int(term_months or 0)
        except (TypeError, ValueError):
            raise ValidationPlatformError("The number of months is between 1 and 600.") from None
        if not 1 <= term <= 600:
            raise ValidationPlatformError("The number of months is between 1 and 600.")
        first = fin._parse_date(first_due_on, "first payment date")
        return {"term_months": term, "first_due_on": first, "repay_by": None}
    if plan == "date":
        day = fin._parse_date(repay_by, "pay-back date")
        if day < today:
            raise ValidationPlatformError("The pay-back date can't have passed.")
        return {"term_months": None, "first_due_on": None, "repay_by": day}
    if plan in ("none", "", None):
        return {"term_months": None, "first_due_on": None, "repay_by": None}
    raise ValidationPlatformError("Choose how it will be paid back.")


def add_debt(*, actor, entity, amount, lender_person_id=None, lender_name="", rate=0, plan="none", term_months=None,
             first_due_on=None, repay_by=None, purpose="", into="account", account_id=None,
             date=None, owed_since=None) -> Loan:
    """Record money the family has borrowed. `into`: "account" (the money came into one of the fund's accounts, on `date`)
    or "existing" (a debt the family already had: what is still owed, from `owed_since`; no money moves, and it isn't income)."""
    if entity.is_personal or fin.is_circle(actor):
        raise PermissionDeniedError("Family debt belongs to a family book.")
    fin.require(actor, entity, "manage")
    if into not in ("account", "existing"):
        raise ValidationPlatformError("Say where the money went.")
    person, lender = _lender(entity.family_group, lender_person_id, lender_name)
    terms = _terms(plan, term_months, first_due_on, repay_by)
    today = timezone.localdate()
    since = fin._parse_date(owed_since, "date it was owed from") if into == "existing" else None
    if into == "existing" and (since is None or since > today):
        raise ValidationPlatformError("Say when it was owed from. It can't be in the future.")
    if into == "account":
        since = fin._parse_date(date) if date else today
    if since > today:
        raise ValidationPlatformError("The money can't have come in on a date that hasn't come yet.")
    with transaction.atomic():
        FinancialEntity.objects.select_for_update().get(pk=entity.pk)
        principal = positive(amount, "amount")
        recent = timezone.now() - datetime.timedelta(seconds=DUPLICATE_SECONDS)
        if Loan.objects.filter(entity=entity, direction=Loan.Direction.BORROWED, counterparty=lender, principal=principal,
                               created_by=actor, created_at__gte=recent).exists():
            raise ValidationPlatformError("That debt was just recorded.")
        loan = Loan.objects.create(
            entity=entity, direction=Loan.Direction.BORROWED, counterparty=lender, counterparty_person=person, principal=principal,
            currency=entity.primary_currency, annual_interest_rate=_rate(rate), purpose=(purpose or "").strip()[:255], created_by=actor,
            approved_by=actor, status=L.APPROVED, opening=into == "existing",
            owed_since=since, **terms)
        fin._event(entity, actor, "family_debt_recorded", f"Debt {loan.reference}: {money_text(loan.currency, principal)} from {lender}"
                   + (" the family already had" if loan.opening else ""), loan)
        if into == "account":
            loan = fin.change_loan(actor=actor, loan=loan, action="receive", account_id=account_id, date=date)
        else:
            _post_opening(loan, actor, since)
    _tell_managers(loan, actor, f"Family debt recorded: {money_text(loan.currency, principal)} from {lender}",
                   f"In {entity.name}. Open it to see the details.")
    return loan


def _post_opening(loan, actor, since) -> None:
    entity = loan.entity
    ledger.post(entity=entity, date=since, description=f"Debt the family already had, {loan.reference} ({loan.counterparty})",
                lines=[Line(ledger.system_account(entity, "opening_equity"), debit=loan.principal),
                       Line(ledger.system_account(entity, "loans_payable"), credit=loan.principal)],
                actor=actor, source_type="loan_opening", source_id=loan.id, approved_by=actor)
    loan.status, loan.principal_outstanding, loan.last_interest_date = L.ACTIVE, loan.principal, since
    loan.save(update_fields=["status", "principal_outstanding", "last_interest_date", "updated_at"])


def _tell_managers(loan, actor, title, body="") -> None:
    """The fund's managers and the keepers of its accounts, other than the person who did it."""
    people = {a.id: a for a in [*(g.account for g in fin.active_grants(loan.entity).filter(access_level=fin.G.MANAGE).select_related("account__person")),
                                *keepers.keepers_of(loan.entity)] if a.is_active and not fin.is_child(a)}
    people.pop(actor.id, None)
    _notify(list(people.values()), loan, title, body)


def _notify(accounts, loan, title, body="") -> None:
    from apps.platform.notifications.services import create_notification

    for a in accounts:
        create_notification(recipient=a, department="D07", family_group=loan.entity.family_group, title=title[:255], body=body,
                            locked_preview="Family debt update", source_object_type="FamilyDebt", source_object_id=str(loan.id))


# --- repaying -----------------------------------------------------------------------------------------------------


def repay(*, actor, loan, account_id, amount, date=None) -> Loan:
    """A repayment, in parts, from an account the person may move money in. Interest due is taken first."""
    with transaction.atomic():
        # The book first, then the debt: the same order as an approved change, so the two can't block each other.
        FinancialEntity.all_objects.select_for_update().get(pk=loan.entity_id)
        loan = Loan.objects.select_for_update(of=("self",)).select_related("entity").get(pk=loan.pk)
        entity = loan.entity
        if loan.direction != Loan.Direction.BORROWED or entity.is_personal:
            raise PermissionDeniedError("Not found, or you don't have access to it.")
        if not may_see(actor, entity):
            raise PermissionDeniedError("Not found, or you don't have access to it.")
        if is_lender(actor, loan):
            raise PermissionDeniedError("You can't record a repayment to yourself. Someone else records it.")
        if loan.status != L.ACTIVE:
            raise ValidationPlatformError("Only a debt that is still owed can be repaid.")
        fa = fin._account(entity, account_id, "account to pay from")
        keepers.require_move(actor, fa, "record a repayment from it")
        if fa.currency != loan.currency:
            raise ValidationPlatformError(f"Pay it from a {loan.currency} account.")
        when = fin._parse_date(date) if date else timezone.localdate()
        fin.check_repaid_on(loan, when)
        paid = positive(amount)
        owed_interest = interest_due(loan, when)
        interest = min(paid, owed_interest)
        principal = paid - interest
        if principal > loan.principal_outstanding:
            raise ValidationPlatformError(f"That's more than the {money_text(loan.currency, loan.principal_outstanding + owed_interest)} needed to settle it.")
        recent = timezone.now() - datetime.timedelta(seconds=DUPLICATE_SECONDS)
        if loan.payments.filter(amount=paid, account=fa, paid_on=when, recorded_by=actor, created_at__gte=recent, undone_at__isnull=True).exists():
            raise ValidationPlatformError("That repayment was just recorded.")
        lines = [Line(ledger.system_account(entity, "loans_payable"), debit=principal)] if principal else []
        if interest:
            lines.append(Line(ledger.system_account(entity, "interest_expense"), debit=interest))
        lines.append(Line(ledger.ledger_for(fa), credit=paid))
        tx = fin._loan_tx(actor, loan, fa, when, T.Kind.LOAN_REPAYMENT, paid, lines)
        fin.keep_payment(loan, fa, tx, paid, principal, interest, when, actor)
        loan.principal_outstanding -= principal
        loan.interest_paid += interest
        loan.interest_unpaid = owed_interest - interest
        loan.last_interest_date = when
        if loan.principal_outstanding == 0:
            loan.status = L.SETTLED
        loan.save()
        fin._event(entity, actor, "family_debt_repaid", f"Debt {loan.reference}: repaid {money_text(loan.currency, paid)}"
                   f" (interest {money_text('', interest)}); {money_text(loan.currency, loan.principal_outstanding)} left", loan)
    done = "It is paid off." if loan.status == L.SETTLED else f"{money_text(loan.currency, loan.principal_outstanding)} left."
    _tell_managers(loan, actor, f"Repaid {money_text(loan.currency, paid)} to {loan.counterparty}", done)
    return loan


# --- editing a mistake --------------------------------------------------------------------------------------------

EDITABLE = ("lender_person_id", "lender_name", "purpose", "rate", "first_due_on", "repay_by")


def edit_debt(*, actor, loan, reason: str, values: dict) -> Loan:
    """Lender, purpose, rate and dates, by a manager, with a reason. Kept in the history. A new rate applies from the last interest date."""
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise ValidationPlatformError("Say why, in a few words.")
    unknown = set(values) - set(EDITABLE)
    if unknown:
        raise ValidationPlatformError("Only the lender, purpose, interest and dates can be changed here.")
    with transaction.atomic():
        loan = Loan.objects.select_for_update().select_related("entity").get(pk=loan.pk)
        entity = loan.entity
        if not _can_manage(actor, entity) or loan.direction != Loan.Direction.BORROWED:
            raise PermissionDeniedError("You need manage access to change this.")
        if loan.status not in (L.ACTIVE, L.SETTLED):
            raise ValidationPlatformError("This debt can't be changed any more.")
        changes = _apply_edit(loan, values)
        if not changes:
            raise ValidationPlatformError("That's what it says already.")
        loan.save()
        fin._event(entity, actor, "family_debt_edited", f"Debt {loan.reference} changed ({'; '.join(changes)}). Reason: {reason}", loan)
    return loan


def _apply_edit(loan, v: dict) -> list[str]:
    done: list[str] = []
    if "lender_person_id" in v or "lender_name" in v:
        person, name = _lender(loan.entity.family_group, v.get("lender_person_id"), v.get("lender_name", ""))
        if name != loan.counterparty or (person.id if person else None) != loan.counterparty_person_id:
            done.append(f"lender {loan.counterparty} -> {name}")
            loan.counterparty, loan.counterparty_person = name, person
    if "purpose" in v and (v["purpose"] or "").strip()[:255] != loan.purpose:
        loan.purpose = (v["purpose"] or "").strip()[:255]
        done.append("purpose")
    live = loan.status == L.ACTIVE
    if "rate" in v and _rate(v["rate"]) != loan.annual_interest_rate:
        if not live:
            raise ValidationPlatformError("The interest can't be changed on a debt that is paid off.")
        done.append(f"interest {pct(loan.annual_interest_rate)}% -> {pct(_rate(v['rate']))}%")
        loan.annual_interest_rate = _rate(v["rate"])
    if "first_due_on" in v and loan.term_months:
        day = fin._parse_date(v["first_due_on"], "first payment date")
        if day != loan.first_due_on:
            done.append(f"first payment {loan.first_due_on} -> {day}")
            loan.first_due_on = day
    if "repay_by" in v and not loan.term_months:
        day = fin._parse_date(v["repay_by"], "pay-back date") if v["repay_by"] else None
        if day != loan.repay_by:
            done.append(f"pay back by {loan.repay_by} -> {day}")
            loan.repay_by = day
    return done


# --- reminders ----------------------------------------------------------------------------------------------------


def _stage(days_left: int, loan, due, today):
    """Which reminder is due: 7 days before, on the day, the first day it is late, then weekly. None when nothing is."""
    if days_left < 0:
        first = loan.reminder_mark != f"{due}:late"
        return "late" if first or not loan.last_reminded_on or (today - loan.last_reminded_on).days >= REMIND_EVERY_DAYS else None
    if days_left == 0:
        return "today"
    return "soon" if days_left <= REMIND_DAYS_BEFORE else None


def remind(today=None) -> int:
    """Daily. Tells the fund's managers and account keepers about a payment 7 days before, on the day and weekly when late.
    Never twice in a day. Safe to run again and again."""
    today = today or timezone.localdate()
    sent = 0
    for loan in Loan.objects.filter(direction=Loan.Direction.BORROWED, status=L.ACTIVE, entity__is_archived=False,
                                    entity__owner_person__isnull=True).exclude(entity__entity_type=FinancialEntity.EntityType.PERSON).select_related("entity"):
        nxt = next_payment(loan)
        if not nxt or loan.last_reminded_on == today:
            continue
        due = datetime.date.fromisoformat(nxt["on"])
        stage = _stage((due - today).days, loan, due, today)
        mark = f"{due}:{stage}"
        if stage is None or (stage != "late" and loan.reminder_mark == mark):
            continue
        with transaction.atomic():
            fresh = Loan.objects.select_for_update().get(pk=loan.pk)
            if fresh.last_reminded_on == today or (stage != "late" and fresh.reminder_mark == mark):
                continue
            fresh.last_reminded_on, fresh.reminder_mark = today, mark
            fresh.save(update_fields=["last_reminded_on", "reminder_mark", "updated_at"])
        sent += _remind_one(loan, nxt, due, stage, today)
    return sent


def _remind_one(loan, nxt, due, stage, today) -> int:
    amount = money_text(loan.currency, Decimal(nxt["amount"]))
    if stage == "late":
        title, body = f"Overdue: payment to {loan.counterparty}", f"{amount} was due on {due:%d %b %Y}. {loan.entity.name}."
    elif stage == "today":
        title, body = f"Due today: payment to {loan.counterparty}", f"{amount} is due today. {loan.entity.name}."
    else:
        n = (due - today).days
        title, body = f"Due in {n} {'day' if n == 1 else 'days'}: payment to {loan.counterparty}", f"{amount} is due on {due:%d %b %Y}. {loan.entity.name}."
    people = {a.id: a for a in [*(g.account for g in fin.active_grants(loan.entity).filter(access_level=fin.G.MANAGE).select_related("account__person")),
                                *keepers.keepers_of(loan.entity)] if a.is_active and not fin.is_child(a)}
    _notify(list(people.values()), loan, title, body)
    return len(people)
