"""A property's rent, deposits and repairs, put in its Finance book when a person chooses to.

  - Nothing is recorded by itself. Rent verified and repairs finished before this update stay "Not in Finance yet" until
    someone records them.
  - Each is recorded once: the row is locked while it is checked and recorded, and the Finance record it became is kept on
    it. Undoing that record in Finance frees it again.
  - Rent is "Rental income". A deposit goes to the "Deposits held" liability, never to income; paying it back (all or part)
    clears it, and any part kept becomes "Other income" with its reason.
  - The person needs access to the book and the right to move money in the account they choose, as anywhere in Finance.
"""

from __future__ import annotations

import datetime
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.text import money_text

from . import keepers, ledger, marks
from . import services as fin
from .models import FinancialEntity, Transaction

T = Transaction
RENT_CATEGORY, REPAIR_CATEGORY, OTHER_INCOME = "4200", "5400", "4900"
NOT_YET = "not_yet"
WAITING = "waiting"  # recorded, and waiting for the keeper of the account to say yes
RECORDED = "recorded"
MONEY_ZERO = Decimal("0.00")


# --- what is in Finance and what is not ---------------------------------------------------------------------------------------


def _live(ids, book=None, waiting=False) -> set:
    """The Finance records that still count: undone or cancelled ones free what they were made from. With a book, only its own.
    With `waiting`, a record still waiting for its keeper's yes is included (it is spoken for, though it counts for nothing yet)."""
    states = list(T.POSTED) + ([T.Status.AWAITING] if waiting else [])
    rows = T.objects.filter(id__in=[i for i in ids if i], status__in=states)
    return set((rows.filter(entity=book) if book is not None else rows).values_list("id", flat=True))


def _live_journals(ids, book=None) -> set:
    """Journals not yet undone. With a book, only its own."""
    from .models import JournalEntry

    rows = JournalEntry.objects.filter(id__in=[i for i in ids if i], reversed_by__isnull=True)
    return set((rows.filter(entity=book) if book is not None else rows).values_list("id", flat=True))


def _return_counts(r, live_txs, live_journals) -> bool:
    return (r.finance_transaction_id in live_txs) if r.finance_transaction_id else (r.journal_id in live_journals)


def _held_of(book, tenancy, spoken_for=False) -> Decimal:
    """What this tenancy's deposit still has in this book: what came in, less what was paid back or kept from it. Another book's
    records never count, so a property that changed books isn't confused by its old one. With `spoken_for`, a payback still waiting
    for its keeper is taken off too, so the same money can't be paid back twice."""
    from apps.departments.properties.models import DepositReturn, RentPayment

    paid = RentPayment.objects.filter(tenancy=tenancy, kind="deposit", finance_transaction_id__isnull=False)
    live = _live([p.finance_transaction_id for p in paid], book)
    got = sum((p.amount for p in paid if p.finance_transaction_id in live), MONEY_ZERO)
    gone = list(DepositReturn.objects.filter(tenancy=tenancy))
    back_live = _live([r.finance_transaction_id for r in gone], book, waiting=spoken_for)
    kept_live = _live_journals([r.journal_id for r in gone], book)
    back = sum((r.returned + r.kept for r in gone if _return_counts(r, back_live, kept_live)), MONEY_ZERO)
    return got - back


def _held_rows(prop, book) -> list:
    """[(tenancy, amount)] for the property's tenants whose deposit is still held in this book."""
    from apps.departments.properties.models import Tenancy

    rows = [(t, _held_of(book, t)) for t in Tenancy.objects.filter(property=prop, payments__kind="deposit").distinct()]
    return [(t, amount) for t, amount in rows if amount > 0]


def refuse_while_held(area, book) -> None:
    """Before a business or property leaves its book: a deposit held there could no longer be paid back from the property, so it is
    settled first. For a business this covers the properties that keep their money in its book."""
    from apps.departments.properties.models import Property

    from .area_money import book_for

    if isinstance(area, Property):
        props = [area]
    else:
        props = [p for p in Property.objects.filter(business_id=area.id, family_group_id=area.family_group_id) if book_for(p)[1]]
    if any(_held_rows(p, book) for p in props):
        raise ValidationPlatformError("Its book holds a tenant's deposit. Pay the deposit back or keep it first, then change the book.")


def _refuse_repeat(actor, tenancy, returned, kept) -> None:
    """The same payback sent twice, e.g. when the first answer was lost on the way."""
    from .family_debt import DUPLICATE_SECONDS

    recent = tenancy.deposit_returns.filter(created_by=actor, returned=returned, kept=kept,
                                            created_at__gte=timezone.now() - datetime.timedelta(seconds=DUPLICATE_SECONDS))
    rows = list(recent)
    txs, journals = _live([r.finance_transaction_id for r in rows], waiting=True), _live_journals([r.journal_id for r in rows])
    if any(_return_counts(r, txs, journals) for r in rows):
        raise ValidationPlatformError("That was just recorded.")


def items_for(prop, book) -> dict:
    """Rent, deposits and finished repairs with where each stands, for people who work on the property's money."""
    from apps.departments.properties.models import MaintenanceRequest, RentPayment

    pays = list(RentPayment.objects.filter(tenancy__property=prop, status="verified", kind__in=["rent", "deposit"])
                .select_related("tenancy").order_by("-paid_on"))
    fixes = list(MaintenanceRequest.objects.filter(property=prop, status__in=["completed", "verified"], actual_cost__gt=0).order_by("-created_at"))
    ids = [x.finance_transaction_id for x in (*pays, *fixes)]
    live = _live(ids)
    waiting = {t.id: t for t in T.objects.filter(id__in=[i for i in ids if i], status=T.Status.AWAITING).select_related("account__keeper", "account__parent", "to_account")}
    refs = dict(T.objects.filter(id__in=live).values_list("id", "reference"))

    def state(x):
        if x.finance_transaction_id in waiting:
            return {"state": WAITING, "reference": waiting[x.finance_transaction_id].reference,
                    "waiting_for": keepers.waits_on(waiting[x.finance_transaction_id])}
        return {"state": RECORDED if x.finance_transaction_id in live else NOT_YET, "reference": refs.get(x.finance_transaction_id),
                "waiting_for": None}

    held = []
    if book is not None:
        held = [{"tenancy_id": str(t.id), "tenant_name": t.tenant_name, "currency": t.currency, "held": str(amount)}
                for t, amount in _held_rows(prop, book)]
    keeps = []
    if book is not None:
        from apps.departments.properties.models import DepositReturn

        rows = list(DepositReturn.objects.filter(tenancy__property=prop, finance_transaction_id__isnull=True, journal_id__isnull=False)
                    .select_related("tenancy"))
        alive = _live_journals([r.journal_id for r in rows], book)
        keeps = [{"id": str(r.id), "tenant_name": r.tenancy.tenant_name, "currency": r.tenancy.currency, "kept": str(r.kept),
                  "reason": r.kept_reason} for r in rows if r.journal_id in alive]
    return {
        "deposit_keeps": keeps,
        "payments": [{"id": str(p.id), "kind": p.kind, "amount": str(p.amount), "currency": p.tenancy.currency, "paid_on": str(p.paid_on),
                      "tenant_name": p.tenancy.tenant_name, **state(p)} for p in pays],
        "repairs": [{"id": str(r.id), "reference": r.reference, "description": r.description[:120], "amount": str(r.actual_cost),
                     "currency": r.currency, "state": state(r)["state"], "finance_reference": state(r)["reference"],
                     "waiting_for": state(r)["waiting_for"]} for r in fixes],
        "deposits_held": held,
        "building": building_line(prop),
    }


def building_line(prop) -> list:
    """What this property has spent on building, per currency, for its own line "Spent on building": never part of money out as a cost."""
    from apps.departments.properties import building_money

    return building_money.spent(prop)


def is_recorded(row) -> bool:
    """For the property's own rules: has this rent or repair a Finance record that still counts?"""
    return bool(row.finance_transaction_id) and bool(_live([row.finance_transaction_id]))


# --- recording -----------------------------------------------------------------------------------------------------------------


def _property_rights(actor, prop) -> None:
    from apps.departments.properties import services as ps

    acts = ps.actions_for(actor, prop)
    if "basic" not in acts:
        raise PermissionDeniedError("Property not found.")
    if not ({"finance", "owner"} & acts):
        raise PermissionDeniedError("Only people with the property's finance access put its money in Finance.")


def _book(actor, prop):
    """The book the property's money goes in (its own, or its business's), locked, once the person may record money in it."""
    from .area_money import book_for

    prop.refresh_from_db(fields=["finance_entity_id"])  # its book may have changed since this property was loaded
    book, _shared = book_for(prop)
    if book is None:
        raise ValidationPlatformError("This property has no Finance book yet. Create one, or choose one you manage.")
    book = FinancialEntity.all_objects.select_for_update().get(pk=book.pk)
    prop.refresh_from_db(fields=["finance_entity_id"])
    now, _shared = book_for(prop)
    if now is None or now.pk != book.pk:  # changed while this waited for the lock
        raise ValidationPlatformError("Its book was just changed. Look again before you record this.")
    access = fin.access_of(actor, book)
    if not access.summary:
        raise PermissionDeniedError("You don't have access to this financial entity.")
    if access.minor or access.via_emergency or not (access.keeper or access.manage):
        raise PermissionDeniedError("You need to keep an account in its book, or manage the book, to record money in it.")
    ledger.ensure_chart(book)
    return book


def _book_and_account(actor, prop, account_id, currency):
    """The book (locked), and the account the money went in or out of, once the person may use both. An account someone else
    keeps may be chosen by a manager of the book: the record then waits for its keeper."""
    book = _book(actor, prop)
    fa = fin._account(book, account_id)
    if not keepers.may_move(actor, fa) and not fin.access_of(actor, book).manage:
        keepers.require_move(actor, fa, "record money there")  # not theirs to keep, and no manage access to ask for it
    if fa.currency != currency:
        raise ValidationPlatformError(f"Choose a {currency} account.")
    return book, fa


def _waits(actor, fa) -> bool:
    """Someone else keeps this account: the money counts once that keeper says yes, as for any record in it."""
    return not keepers.may_move(actor, fa)


def _category(book, code):
    row = book.ledger_accounts.filter(code=code, is_archived=False).first()
    if row is None:
        raise ValidationPlatformError("The book has no category for this. Add it in Finance first.")
    return row


def _day(value, default) -> datetime.date:
    day = fin._parse_date(value) if value else default
    if day > timezone.localdate():
        raise ValidationPlatformError("The date is in the future.")
    return day


def _make(actor, book, fa, *, kind, amount, date, description, category, source_type, source_id, lines=None) -> Transaction:
    waiting = _waits(actor, fa)
    tx = T.objects.create(
        entity=book, kind=kind, status=T.Status.AWAITING if waiting else T.Status.SETTLED, date=date, amount=amount, currency=fa.currency,
        exchange_rate=ledger.rate_for(book, fa.currency, date), description=description[:255], account=fa, category=category,
        created_by=actor, source_type=source_type, source_id=str(source_id))
    if waiting:
        pass  # nothing is posted until the keeper confirms; confirming builds the lines (see deposit_return_lines)
    elif lines is None:
        fin._post_tx(tx, actor)
    else:
        tx.journal = ledger.post(entity=book, date=date, description=description, lines=lines, actor=actor, source_type="transaction",
                                 source_id=tx.id)
        tx.save(update_fields=["journal", "updated_at"])
        keepers.posted(tx, actor)
        fin._check_large_payment(tx)
    fin._event(book, actor, "transaction_recorded", f"{tx.get_kind_display()} {money_text(tx.currency, tx.amount)}: {tx.description}", tx)
    if waiting:
        fin._notify(keepers.confirmers_of(tx), book, f"{keepers.name(actor)} recorded {money_text(tx.currency, tx.amount)} in {keepers.place_label(fa)}",
                    f"{tx.description}. Confirm it if that's right.", tx)
    return tx


def _free_or_refuse(row) -> None:
    if row.finance_transaction_id and _live([row.finance_transaction_id], waiting=True):
        ref = T.objects.filter(id=row.finance_transaction_id).values_list("reference", flat=True).first()
        raise ValidationPlatformError(f"This is already in Finance ({ref}). Undo that record first if it was a mistake.")


def record_payment(*, actor, prop, payment_id, account_id, date=None) -> Transaction:
    """Verified rent as Rental income, or a verified deposit as a liability. Once, however many click at the same time."""
    from apps.departments.properties import services as ps
    from apps.departments.properties.models import RentPayment

    _property_rights(actor, prop)
    with transaction.atomic():
        payment = RentPayment.objects.select_for_update().select_related("tenancy").filter(id=payment_id, tenancy__property=prop).first() \
            if ps._uuid(payment_id) else None
        if payment is None:
            raise PermissionDeniedError("Not found.")
        if payment.status != RentPayment.Status.VERIFIED:
            raise ValidationPlatformError("Only rent someone has verified goes into Finance.")
        book, fa = _book_and_account(actor, prop, account_id, payment.tenancy.currency)
        _free_or_refuse(payment)
        deposit = payment.kind == "deposit"
        category = ledger.system_account(book, "deposits_held") if deposit else _category(book, RENT_CATEGORY)
        what = "Deposit held for a tenant" if deposit else "Rent"
        tx = _make(actor, book, fa, kind=T.Kind.INCOME, amount=payment.amount, date=_day(date, payment.paid_on),
                   description=f"{what}: {prop.name}", category=category, source_type="deposit" if deposit else "rent", source_id=payment.id)
        if not deposit:
            marks.mark_record(tx, "property", prop.id, actor=actor)  # rent is the property's income; a deposit is held, never income
        payment.finance_transaction_id = tx.id
        payment.save(update_fields=["finance_transaction_id", "updated_at"])
        ps._event(prop, actor, "payment_in_finance", f"{payment.kind} {money_text(payment.tenancy.currency, payment.amount)} recorded in Finance")
    return tx


def record_repair(*, actor, prop, request_id, account_id, date=None) -> Transaction:
    """A finished repair with its actual cost as "Property and maintenance", once."""
    from apps.departments.properties import services as ps
    from apps.departments.properties.models import MaintenanceRequest

    _property_rights(actor, prop)
    with transaction.atomic():
        fix = MaintenanceRequest.objects.select_for_update().filter(id=request_id, property=prop).first() if ps._uuid(request_id) else None
        if fix is None:
            raise PermissionDeniedError("Not found.")
        if fix.status not in (MaintenanceRequest.Status.COMPLETED, MaintenanceRequest.Status.VERIFIED):
            raise ValidationPlatformError("Only finished work goes into Finance.")
        if not fix.actual_cost or fix.actual_cost <= 0:
            raise ValidationPlatformError("Nothing was spent on it, so there is nothing to record.")
        book, fa = _book_and_account(actor, prop, account_id, fix.currency)
        _free_or_refuse(fix)
        tx = _make(actor, book, fa, kind=T.Kind.EXPENSE, amount=fix.actual_cost, date=_day(date, timezone.localdate()),
                   description=f"Repair {fix.reference}: {prop.name}", category=_category(book, REPAIR_CATEGORY),
                   source_type="repair", source_id=fix.id)
        marks.mark_record(tx, "property", prop.id, actor=actor)
        fix.finance_transaction_id = tx.id
        fix.save(update_fields=["finance_transaction_id", "updated_at"])
        ps._event(prop, actor, "repair_in_finance", f"{fix.reference} {money_text(fix.currency, fix.actual_cost)} recorded in Finance")
    if tx.status == T.Status.SETTLED:
        fin._check_budget_alert(tx)  # one that waits for its keeper alerts when they confirm it
    return tx


def may_record(actor, prop) -> bool:
    """Has this person both the property's money access and the right to record money in its book? (A question, not a refusal.)"""
    from apps.departments.properties import services as ps

    from .area_money import book_for

    if not ({"finance", "owner"} & ps.actions_for(actor, prop)):
        return False
    book, _shared = book_for(prop)
    if book is None:
        return False
    access = fin.access_of(actor, book)
    return bool(access.summary and not access.minor and not access.via_emergency and (access.keeper or access.manage))


def record_building(*, actor, prop, payment, account_id, date) -> Transaction:
    """A payment against an agreed building cost, as money out to the book's "Property and building" asset (never a running cost). Once:
    the caller holds the payment's row locked. The keeper rules, closed months, large-payment alerts and notices are Finance's own."""
    _property_rights(actor, prop)
    project = payment.cost.stage.project
    book, fa = _book_and_account(actor, prop, account_id, project.currency)
    day = _day(date, payment.date)
    ledger.require_open(book, day)  # a payment waiting for its keeper would only fail later in a month that is closed now
    from apps.departments.properties import privacy as pv

    what = "Building work" if pv.is_private(prop) else f"Building work: {prop.name}"  # a private property's name never goes into a note
    tx = _make(actor, book, fa, kind=T.Kind.EXPENSE, amount=payment.amount, date=day, description=what,
               category=ledger.system_account(book, "property_building"), source_type="building", source_id=payment.id)
    marks.mark_record(tx, "property", prop.id, actor=actor)
    return tx


def return_deposit(*, actor, prop, tenancy_id, account_id, returned, kept=0, reason="", date=None):
    """Pay back all or part of a deposit (a Transaction). With nothing paid back, the whole of what is kept is a journal entry only. A part kept becomes "Other income" and needs its reason. Never more than is held."""
    from apps.departments.properties import services as ps
    from apps.departments.properties.models import DepositReturn, Tenancy

    _property_rights(actor, prop)
    returned, kept = ledger.money(returned or 0), ledger.money(kept or 0)
    if returned < 0 or kept < 0:
        raise ValidationPlatformError("An amount can't be less than zero.")
    if returned == 0 and kept == 0:
        raise ValidationPlatformError("Say how much is paid back or kept.")
    reason = (reason or "").strip()
    if kept > 0 and len(reason) < 3:
        raise ValidationPlatformError("Say why part of the deposit is kept.")
    if returned == 0:
        return keep_deposit(actor=actor, prop=prop, tenancy_id=tenancy_id, kept=kept, reason=reason, date=date)
    with transaction.atomic():
        tenancy = Tenancy.objects.select_for_update().filter(id=tenancy_id, property=prop).first() if ps._uuid(tenancy_id) else None
        if tenancy is None:
            raise PermissionDeniedError("Not found.")
        book, fa = _book_and_account(actor, prop, account_id, tenancy.currency)
        held = _held_of(book, tenancy, spoken_for=True)
        if returned + kept > held:
            raise ValidationPlatformError(f"Only {money_text(tenancy.currency, held)} of the deposit is held.")
        _refuse_repeat(actor, tenancy, returned, kept)
        held_row = ledger.system_account(book, "deposits_held")
        day = _day(date, timezone.localdate())
        rate = ledger.rate_for(book, fa.currency, day)
        base_returned, base_kept = ledger.to_base(returned, rate), ledger.to_base(kept, rate)
        lines = [ledger.Line(held_row, debit=base_returned + base_kept, currency=fa.currency, original_amount=returned + kept, rate=rate),
                 ledger.Line(ledger.ledger_for(fa), credit=base_returned, currency=fa.currency, original_amount=returned, rate=rate)]
        if kept > 0:
            lines.append(ledger.Line(_category(book, OTHER_INCOME), credit=base_kept, currency=fa.currency, original_amount=kept,
                                     rate=rate, memo=reason[:200]))
        tx = _make(actor, book, fa, kind=T.Kind.EXPENSE, amount=returned, date=day, description=f"Deposit paid back: {prop.name}",
                   category=held_row, source_type="deposit_return", source_id=tenancy.id, lines=lines)
        row = DepositReturn.objects.create(tenancy=tenancy, finance_transaction_id=tx.id, returned=returned, kept=kept, kept_reason=reason,
                                           created_by=actor)
        _mark_kept(row, book, prop, kept, actor)
        ps._event(prop, actor, "deposit_in_finance", f"Deposit paid back {money_text(tenancy.currency, returned)}"
                  + (f", {money_text(tenancy.currency, kept)} kept" if kept > 0 else ""))
    return tx


def _mark_kept(row, book, prop, kept, actor) -> None:
    """Deposit money a property kept is its income: the part kept, marked to the property (the payback itself never counts)."""
    if kept > 0:
        marks.put(carrier_type="deposit_kept", carrier_id=row.id, entity_id=book.id, amount=kept, carrier_amount=kept,
                  target_type="property", target_id=prop.id, actor=actor)


def deposit_return_lines(tx):
    """The journal lines of a deposit payback that waited for its keeper: Deposits held down by all of it, the account down by what
    was paid back, and any part kept as Other income, so the deposit stays a liability until it leaves."""
    from apps.departments.properties.models import DepositReturn

    row = DepositReturn.objects.filter(finance_transaction_id=tx.id).first()
    if row is None:
        raise ValidationPlatformError("This payback can't be confirmed: its deposit record is gone.")
    book, fa, rate = tx.entity, tx.account, tx.exchange_rate
    held_row = ledger.system_account(book, "deposits_held")
    # Each part is rounded on its own, so the total is their sum: rounding it apart could leave the entry a pesewa out.
    total = ledger.to_base(row.returned, rate) + ledger.to_base(row.kept, rate)
    lines = [ledger.Line(held_row, debit=total, currency=fa.currency,
                         original_amount=row.returned + row.kept, rate=rate),
             ledger.Line(ledger.ledger_for(fa), credit=ledger.to_base(row.returned, rate), currency=fa.currency, original_amount=row.returned, rate=rate)]
    if row.kept > 0:
        lines.append(ledger.Line(_category(book, OTHER_INCOME), credit=ledger.to_base(row.kept, rate), currency=fa.currency,
                                 original_amount=row.kept, rate=rate, memo=(row.kept_reason or "")[:200]))
    return lines


def keep_deposit(*, actor, prop, tenancy_id, kept, reason, date=None):
    """Keep part or all of a deposit with nothing paid back. No cash moves, so only a journal entry is posted: Deposits held down,
    Other income up. It counts in what is held, and can be undone with a reason."""
    from apps.departments.properties import services as ps
    from apps.departments.properties.models import DepositReturn, Tenancy

    _property_rights(actor, prop)
    with transaction.atomic():
        tenancy = Tenancy.objects.select_for_update().filter(id=tenancy_id, property=prop).first() if ps._uuid(tenancy_id) else None
        if tenancy is None:
            raise PermissionDeniedError("Not found.")
        book = _book(actor, prop)
        held = _held_of(book, tenancy, spoken_for=True)
        if kept > held:
            raise ValidationPlatformError(f"Only {money_text(tenancy.currency, held)} of the deposit is held.")
        _refuse_repeat(actor, tenancy, MONEY_ZERO, kept)
        day = _day(date, timezone.localdate())
        rate = ledger.rate_for(book, tenancy.currency, day)
        base = ledger.to_base(kept, rate)
        lines = [ledger.Line(ledger.system_account(book, "deposits_held"), debit=base, currency=tenancy.currency, original_amount=kept, rate=rate),
                 ledger.Line(_category(book, OTHER_INCOME), credit=base, currency=tenancy.currency, original_amount=kept, rate=rate,
                             memo=reason[:200])]
        entry = ledger.post(entity=book, date=day, description=f"Deposit kept: {prop.name}", lines=lines, actor=actor,
                            source_type="deposit_kept", source_id=tenancy.id)
        row = DepositReturn.objects.create(tenancy=tenancy, journal_id=entry.id, returned=MONEY_ZERO, kept=kept, kept_reason=reason, created_by=actor)
        _mark_kept(row, book, prop, kept, actor)
        fin._event(book, actor, "deposit_kept", f"Deposit kept {money_text(tenancy.currency, kept)}: {reason}", book)
        ps._event(prop, actor, "deposit_in_finance", f"Deposit kept {money_text(tenancy.currency, kept)}")
    return entry


def undo_keep(*, actor, prop, return_id, reason):
    """Undo a deposit that was kept with nothing paid back, with a reason. It then stops counting and is held again."""
    from apps.departments.properties import services as ps
    from apps.departments.properties.models import DepositReturn
    from .models import JournalEntry

    _property_rights(actor, prop)
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise ValidationPlatformError("Say why you are undoing it.")
    with transaction.atomic():
        row = DepositReturn.objects.select_for_update().select_related("tenancy").filter(
            id=return_id, tenancy__property=prop, finance_transaction_id__isnull=True, journal_id__isnull=False).first() \
            if ps._uuid(return_id) else None
        if row is None:
            raise PermissionDeniedError("Not found.")
        book = _book(actor, prop)
        entry = JournalEntry.objects.filter(id=row.journal_id, entity=book).first()
        if entry is None or hasattr(entry, "reversed_by"):
            raise ValidationPlatformError("It has already been undone.")
        ledger.reverse(entry, actor=actor, reason=reason)
        fin._event(book, actor, "deposit_kept_undone", f"Undid a deposit kept: {reason}", book)
        ps._event(prop, actor, "deposit_in_finance", f"Undid a deposit kept: {reason}")
    return entry


def check_undo(tx) -> None:
    """Call before a Finance record is undone or deleted. Undoing a deposit that came in after part of it was paid back or kept would
    leave less than nothing held, so it is refused until that is undone first. Locks the tenancy so it can't race with paying back."""
    from apps.departments.properties.models import RentPayment, Tenancy

    if tx.source_type == "deposit_return":
        from .area_money import book_for

        with transaction.atomic():
            FinancialEntity.all_objects.select_for_update().get(pk=tx.entity_id)  # the book can't change meanwhile
            tenancy = Tenancy.objects.select_related("property").filter(pk=tx.source_id).first()
            book = book_for(tenancy.property)[0] if tenancy is not None else None
            if tenancy is not None and (book is None or book.pk != tx.entity_id):
                raise ValidationPlatformError("The property no longer uses this book, so its deposit can't be held here again.")
        return
    if tx.source_type != "deposit":
        return

    pay = RentPayment.objects.filter(finance_transaction_id=tx.id, kind="deposit").first()
    if pay is None:
        return
    with transaction.atomic():
        tenancy = Tenancy.objects.select_for_update().get(pk=pay.tenancy_id)
        if tx.id not in _live([tx.id]):
            return
        if _held_of(tx.entity, tenancy, spoken_for=True) - pay.amount < 0:  # a payback still waiting for its keeper counts too
            raise ValidationPlatformError("Part of this deposit was already paid back. Undo that first.")


# --- the property's own part of a book it shares with its business -----------------------------------------------------------


def _own_ids(prop) -> dict:
    from apps.departments.properties.models import MaintenanceRequest, RentPayment, Tenancy

    return {"rent": {str(i) for i in RentPayment.objects.filter(tenancy__property=prop, kind="rent").values_list("id", flat=True)},
            "deposit": {str(i) for i in RentPayment.objects.filter(tenancy__property=prop, kind="deposit").values_list("id", flat=True)},
            "repair": {str(i) for i in MaintenanceRequest.objects.filter(property=prop).values_list("id", flat=True)},
            "deposit_return": {str(i) for i in Tenancy.objects.filter(property=prop).values_list("id", flat=True)}}


def _own_txs(prop, book):
    ids = _own_ids(prop)
    rows = T.objects.filter(entity=book, source_type__in=list(ids), status__in=list(T.POSTED)).select_related("account__parent", "category")
    return [t for t in rows if t.source_id in ids[t.source_type]]


def own_figures(prop, book, params) -> dict:
    """Money in, out and left worked out only from this property's own rent, repairs and deposits in a shared book."""
    from . import periods
    from apps.departments.properties.models import DepositReturn

    start, end, label = periods.period(params)

    def inside(day) -> bool:
        return (start is None or day >= start) and (end is None or day <= end)

    sums: dict = {}

    def add(currency, key, amount):
        row = sums.setdefault(currency, {"in": MONEY_ZERO, "out": MONEY_ZERO})
        row[key] += amount

    for t in _own_txs(prop, book):
        if not inside(t.date):
            continue
        if t.source_type == "rent":
            add(t.currency, "in", t.amount)
        elif t.source_type == "repair":
            add(t.currency, "out", t.amount)
    from .models import JournalEntry

    rows = list(DepositReturn.objects.filter(tenancy__property=prop, kept__gt=0).select_related("tenancy"))
    live_tx = {t.id: t for t in T.objects.filter(id__in=[r.finance_transaction_id for r in rows if r.finance_transaction_id],
                                                  status__in=list(T.POSTED))}
    alive_j = {j.id: j for j in JournalEntry.objects.filter(id__in=[r.journal_id for r in rows if r.journal_id], reversed_by__isnull=True)}
    for r in rows:
        day = live_tx[r.finance_transaction_id].date if r.finance_transaction_id in live_tx else (
            alive_j[r.journal_id].date if r.journal_id in alive_j else None)
        if day is not None and inside(day):
            add(r.tenancy.currency, "in", r.kept)
    held: dict = {}
    for t, amount in _held_rows(prop, book):
        held[t.currency] = held.get(t.currency, MONEY_ZERO) + amount
    currencies = [{"currency": c, "in": str(v["in"]), "out": str(v["out"]), "ended_with": str(v["in"] - v["out"])} for c, v in sorted(sums.items())]
    return {"period": label, "currencies": currencies, "own": True,
            "deposits_held": [{"currency": c, "amount": str(v)} for c, v in sorted(held.items())]}


def own_recent(prop, book, row_of, limit=10) -> list:
    rows = sorted(_own_txs(prop, book), key=lambda t: (t.date, t.created_at), reverse=True)
    return [row_of(t) for t in rows[:limit]]
