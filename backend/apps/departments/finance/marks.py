"""Marks: which place each piece of money belongs to. The table is models_marks.MoneyMark.

A mark ties part of one record (the carrier) to a business, property, deal or part of a property. The money itself stays once, in the
book. Rules that hold wherever a mark is made or read:

  - a carrier's marks never add up to more than the carrier; the marks of a carrier are in its own currency, and currencies are
    never mixed (a record that becomes another one in a different currency is not carried over);
  - a place's marks are only in the book the place chose; a place of the family never marks money in someone's personal book;
  - only posted income, expense, reimbursement, distribution and contribution records count in a place's figures. Transfers, opening
    balances, loan principal, a tenant's deposit and invested capital never do, whatever is marked; a reversed record stops counting by
    itself;
  - a place nobody may see is never named: it reads "a private business" (`rows_for`).
"""

from __future__ import annotations

import uuid
from collections import defaultdict, namedtuple
from decimal import ROUND_DOWN, Decimal
from importlib import import_module

from django.apps import apps
from django.db import transaction

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import ledger, periods
from .models import FinancialEntity, Transaction
from .models_marks import MoneyMark

T = Transaction
ZERO = Decimal("0.00")
TARGETS = ("business", "property", "deal", "part")
COUNTED_KINDS = (T.Kind.INCOME, T.Kind.EXPENSE, T.Kind.REIMBURSEMENT, T.Kind.DISTRIBUTION, T.Kind.CONTRIBUTION)
NOT_COUNTED_ROLES = ("deposits_held", "held_for_partners", "deals_in_progress", "property_building")  # held for someone else, moved into a deal, or spent on building (an asset)
NOT_FOUND = "Not found."
PLACE_RAW = {"business": ("businesses", "Business"), "property": ("properties", "Property"), "deal": ("deals", "Deal")}
PLACE_SERVICES = {"business": "apps.departments.businesses.services", "property": "apps.departments.properties.services",
                  "deal": "apps.departments.deals.services"}

Carrier = namedtuple("Carrier", "type id entity_id amount currency")
Place = namedtuple("Place", "target_type record kind_name place part")  # record: what is marked; place: the business/property/deal; part: a component or None


# --- the carrier: any record that holds money ---------------------------------------------------------------------------------


def facts_of(carrier) -> Carrier:
    """What marks need to know about a record: its type, id, book, amount and currency."""
    name = type(carrier).__name__
    if name == "Transaction":
        return Carrier("transaction", carrier.id, carrier.entity_id, carrier.amount, carrier.currency)
    if name == "PaymentRequest":
        return Carrier("payment_request", carrier.id, carrier.entity_id, carrier.amount, carrier.currency)
    if name == "ExpenseClaim":
        return Carrier("expense_claim", carrier.id, carrier.entity_id, carrier.amount, carrier.currency)
    if name == "RegularPayment":
        return Carrier("regular_payment", carrier.id, carrier.entity_id, carrier.amount, carrier.currency)
    if name == "PaymentDue":
        return Carrier("payment_due", carrier.id, carrier.plan.entity_id, carrier.amount_due, carrier.plan.currency)
    if name == "ContributionDue":
        return Carrier("contribution_due", carrier.id, carrier.plan.entity_id, carrier.amount_due, carrier.plan.currency)
    if name == "Investment":
        return Carrier("investment", carrier.id, carrier.entity_id, carrier.amount_invested, carrier.currency)
    if name == "MoneySubmission":
        return Carrier("submission", carrier.id, carrier.entity_id, carrier.amount, carrier.currency)
    raise ValidationPlatformError("Money can't be marked on that.")


def _is_uuid(value) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except (ValueError, TypeError, AttributeError):
        return False


def marks_of(carrier) -> list:
    c = facts_of(carrier)
    return list(MoneyMark.objects.filter(carrier_type=c.type, carrier_id=c.id).order_by("created_at", "id"))


def _closed(carrier) -> bool:
    status = getattr(carrier, "status", "")
    return status in (T.Status.REVERSED, T.Status.CANCELLED) if type(carrier).__name__ == "Transaction" else False


# --- places: find one, what a person may do with it, which book it keeps its money in -----------------------------------------


def _kinds():
    from apps.departments.places import registry

    registry.load()
    return registry.kinds()


_DEAL_TABLE_SEEN = []


def deal_model():
    """The Deal model, once deals are installed and their table exists (there are none before then); else None."""
    from django.db import connection

    try:
        model = apps.get_model("deals", "Deal")
    except LookupError:
        return None
    if not _DEAL_TABLE_SEEN:
        if model._meta.db_table not in connection.introspection.table_names():
            return None
        _DEAL_TABLE_SEEN.append(True)
    return model


def _load(target_type, target_id) -> Place | None:
    """The place a mark points at, only while it is there (not deleted or hidden). A part is found through its property."""
    if target_type not in TARGETS or not _is_uuid(target_id):
        return None
    kinds = _kinds()
    try:
        if target_type == "part":
            part = apps.get_model("properties", "PropertyComponent").objects.filter(id=target_id, is_archived=False).select_related("property").first()
            if part is None:
                return None
            prop = kinds["property"].find(part.property.family_group_id, part.property_id)
            return Place("part", part, "property", prop, part) if prop is not None else None
        app, model = PLACE_RAW[target_type]
        raw_model = deal_model() if target_type == "deal" else apps.get_model(app, model)
        raw = raw_model.objects.filter(id=target_id).first() if raw_model is not None else None
    except LookupError:
        return None
    kind = kinds.get(target_type)
    if raw is None or kind is None:
        return None
    found = kind.find(raw.family_group_id, raw.id)
    return Place(target_type, found, target_type, found, None) if found is not None else None


def _actions(account, place: Place) -> set:
    try:
        return set(import_module(PLACE_SERVICES[place.kind_name]).actions_for(account, place.place))
    except (ImportError, KeyError, AttributeError):
        return set()


def _book_id(place: Place):
    """The book this place chose: the one its marks are in."""
    from . import area_money

    if place.kind_name == "property":
        book = area_money.book_for(place.place)[0]
        return book.id if book is not None else None
    if place.kind_name == "business":
        book = area_money.book_of(place.place)
        return book.id if book is not None else None
    return getattr(place.place, "entity_id", None)  # a deal


def _family_id(place: Place):
    return place.place.family_group_id


def _kind(place: Place):
    return _kinds()[place.kind_name]


def can_see(account, place: Place) -> bool:
    return "basic" in _actions(account, place) or _kind(place).may_manage(account, place.place)


def may_mark(actor, target_type, target_id) -> bool:
    """Someone who runs the place, or records in its book, and may know the place is there."""
    from . import services as fin

    place = _load(target_type, target_id)
    if place is None or actor is None:
        return False
    if _kind(place).may_manage(actor, place.place):
        return True
    if "basic" not in _actions(actor, place):
        return False
    book_id = _book_id(place)
    book = FinancialEntity.objects.filter(id=book_id).first() if book_id else None
    if book is None:
        return False
    a = fin.access_of(actor, book)
    return bool((a.keeper or a.manage) and not a.minor and not a.via_emergency)


def _check_book_rules(place: Place, book) -> None:
    """The marks of a place are in its own book, and a family place never sits in someone's personal book."""
    if _book_id(place) != book.id or book.family_group_id != _family_id(place):
        raise ValidationPlatformError("It keeps its money in another book. Choose that book's money for it.")
    if book.is_personal:
        kind = _kind(place)
        owner = kind.owner_person(place.place) if kind.is_private(place.place) else None
        if owner is None or owner.id != book.owner_person_id:
            raise ValidationPlatformError("A family place can't keep its money in someone's personal book.")


# --- setting marks ------------------------------------------------------------------------------------------------------------


def _clean(rows) -> list[dict]:
    out, seen = [], set()
    for r in rows or []:
        key = (r.get("target_type"), str(r.get("target_id")))
        if key[0] not in TARGETS or not _is_uuid(key[1]):
            raise ValidationPlatformError("Choose a business, property, deal or part.")
        if key in seen:
            raise ValidationPlatformError("The same place is chosen twice.")
        seen.add(key)
        out.append({"target_type": key[0], "target_id": uuid.UUID(key[1]), "amount": r.get("amount")})
    if any(r["amount"] in (None, "") for r in out) and len(out) != 1:
        raise ValidationPlatformError("Say how much of it belongs to each.")
    return out


def set_marks(*, actor, carrier, rows) -> list:
    """The places this record belongs to. `rows` replaces the person's own choices: [{"target_type", "target_id", "amount"|None}], amount
    None on the only row meaning all of it. Places the person may not mark (a private place of someone else) are left as they are, and
    count towards the total, so nobody can remove or learn of them. The record is locked while it is checked and written."""
    rows = _clean(rows)
    with transaction.atomic():
        locked = type(carrier)._base_manager.select_for_update().get(pk=carrier.pk)
        if _closed(locked):
            raise ValidationPlatformError("It was cancelled or undone, so nothing can be marked on it.")
        c = facts_of(locked)
        book = FinancialEntity.all_objects.get(pk=c.entity_id)
        existing = {(m.target_type, m.target_id): m for m in MoneyMark.objects.select_for_update().filter(carrier_type=c.type, carrier_id=c.id)}
        kept = {k: m for k, m in existing.items() if not may_mark(actor, *k)}
        kept_total = sum((m.amount for m in kept.values()), ZERO)
        new = []
        for r in rows:
            key = (r["target_type"], r["target_id"])
            if key in kept:
                continue
            place = _load(*key)
            if place is None or place.place.family_group_id != book.family_group_id or not may_mark(actor, *key):
                raise PermissionDeniedError(NOT_FOUND)
            _check_book_rules(place, book)
            amount = (c.amount - kept_total) if r["amount"] in (None, "") else ledger.positive(r["amount"], "part")
            if amount <= 0:
                raise ValidationPlatformError("There is nothing left of it to mark.")
            new.append((key, amount))
        if kept_total + sum((a for _, a in new), ZERO) > c.amount:
            raise ValidationPlatformError("The parts add up to more than the amount.")
        wanted = {k for k, _ in new}
        for k, m in existing.items():
            if k not in kept and k not in wanted:
                m.delete()
        for (target_type, target_id), amount in new:
            MoneyMark.objects.update_or_create(carrier_type=c.type, carrier_id=c.id, target_type=target_type, target_id=target_id,
                                               defaults={"entity": book, "amount": amount, "created_by": actor})
    return marks_of(carrier)


def put(*, carrier_type, carrier_id, entity_id, amount, carrier_amount, target_type, target_id, actor=None, note="") -> MoneyMark | None:
    """Write one mark for a record the caller has already checked, in its book, without asking who may mark it (the rent or repair of a
    property, the existing records marked by the data migration). Still never more than the record: what no longer fits is not written."""
    amount = min(ledger.money(amount), ledger.money(carrier_amount))
    if amount <= 0:
        return None
    others = sum((m.amount for m in MoneyMark.objects.filter(carrier_type=carrier_type, carrier_id=carrier_id).exclude(
        target_type=target_type, target_id=target_id)), ZERO)
    amount = min(amount, ledger.money(carrier_amount) - others)
    if amount <= 0:
        return None
    mark, _ = MoneyMark.objects.update_or_create(carrier_type=carrier_type, carrier_id=carrier_id, target_type=target_type, target_id=target_id,
                                                 defaults={"entity_id": entity_id, "amount": amount, "created_by": actor, "note": note[:255]})
    return mark


def mark_record(carrier, target_type, target_id, amount=None, actor=None) -> MoneyMark | None:
    """For a record that exists because of one place (its rent, its repair): all of it, or `amount`, to that place."""
    c = facts_of(carrier)
    return put(carrier_type=c.type, carrier_id=c.id, entity_id=c.entity_id, amount=c.amount if amount is None else amount,
               carrier_amount=c.amount, target_type=target_type, target_id=target_id, actor=actor)


# --- one record becoming another ----------------------------------------------------------------------------------------------


def split_amounts(parts: list[Decimal], carrier_amount: Decimal, amount: Decimal) -> list[Decimal]:
    """What each of `parts` becomes when `amount` of a record of `carrier_amount` moves on: in proportion, never rounded up, so the sum
    never goes above what moved; the pennies the rounding leaves are settled on the last row, so the sum is exact. All of it (or more)
    moving on keeps every part as it is."""
    if amount >= carrier_amount:
        return list(parts)
    ratio = amount / carrier_amount
    target = (sum(parts, ZERO) * ratio).quantize(ledger.CENT, rounding=ROUND_DOWN)
    out = [(p * ratio).quantize(ledger.CENT, rounding=ROUND_DOWN) for p in parts]
    out[-1] += target - sum(out, ZERO)
    return out


def carry(old, new, amount=None, replace=False) -> None:
    """A record became another (a payment became a transaction, a claim, a due, a correction): the new one takes the old one's marks.
    `amount` is how much of the old record moved on (default: all of the new one). Part of it takes its share of every mark, the
    pennies settled on the last row. Nothing is carried between currencies, to a record that already has marks (unless `replace`), or when nothing is marked."""
    o, n = facts_of(old), facts_of(new)
    if o.currency != n.currency or o.entity_id != n.entity_id or (o.type, o.id) == (n.type, n.id):
        return
    rows = list(MoneyMark.objects.filter(carrier_type=o.type, carrier_id=o.id).order_by("created_at", "id"))
    if not rows or o.amount <= 0:
        return
    held = MoneyMark.objects.filter(carrier_type=n.type, carrier_id=n.id)
    if held.exists():
        if not replace:
            return
        held.delete()  # a correction: what was marked on the record it replaces is what counts
    moved = min(ledger.money(n.amount if amount is None else amount), n.amount)
    for m, share in zip(rows, split_amounts([r.amount for r in rows], o.amount, moved)):
        if share > 0:
            MoneyMark.objects.create(entity_id=n.entity_id, carrier_type=n.type, carrier_id=n.id, target_type=m.target_type,
                                     target_id=m.target_id, amount=share, created_by=m.created_by, note=m.note)


def shrink(carrier, new_amount) -> None:
    """Before a record becomes smaller (what is left of a part-arrived expectation, a regular payment for less): its marks shrink in
    proportion, so they never add up to more than it. Nothing happens when it grows or stays."""
    c = facts_of(carrier)
    new_amount = ledger.money(new_amount)
    rows = list(MoneyMark.objects.select_for_update().filter(carrier_type=c.type, carrier_id=c.id).order_by("created_at", "id"))
    if not rows or new_amount >= c.amount or c.amount <= 0:
        return
    for m, share in zip(rows, split_amounts([r.amount for r in rows], c.amount, new_amount)):
        if share > 0:
            m.amount = share
            m.save(update_fields=["amount", "updated_at"])
        else:
            m.delete()


def first_marked(*carriers):
    """The first of these records that has marks (a due, else the plan it comes from), or None."""
    for c in carriers:
        if c is not None and marks_of(c):
            return c
    return None


# --- what a person is shown ---------------------------------------------------------------------------------------------------


def _shown(account, target_type, target_id) -> dict:
    place = _load(target_type, target_id)
    if place is None:
        return {"target_id": None, "name": "a place that is no longer there"}
    kind = _kind(place)
    if can_see(account, place):
        name = f"{place.record.name}, {place.place.name}" if place.part is not None else place.record.name
        return {"target_id": str(target_id), "name": name}
    words = f"a private {kind.label}" if kind.is_private(place.place) else f"a {kind.label}"
    return {"target_id": None, "name": words}


def rows_for(carrier, account) -> list[dict]:
    """The marks of a record as this person may read them: a place they can't see has no id, and no name but "a private business"."""
    return [{"target_type": m.target_type, **_shown(account, m.target_type, m.target_id), "amount": str(m.amount)} for m in marks_of(carrier)]


# --- a place's figures --------------------------------------------------------------------------------------------------------


def _target_filter(place: Place):
    from django.db.models import Q

    q = Q(target_type=place.target_type, target_id=place.record.id)
    if place.target_type == "property":  # its parts count in it too, each mark once
        parts = apps.get_model("properties", "PropertyComponent").objects.filter(property=place.record).values_list("id", flat=True)
        q |= Q(target_type="part", target_id__in=list(parts))
    return q


def _counted_transactions(place: Place, book_id, start=None, end=None) -> list[tuple]:
    """[(transaction, what of it belongs here)] for the place's marks in its book: posted income, expense, reimbursement, distribution and
    contribution only."""
    per_tx: dict = defaultdict(lambda: ZERO)
    for m in MoneyMark.objects.filter(_target_filter(place), entity_id=book_id, carrier_type="transaction"):
        per_tx[m.carrier_id] += m.amount
    if not per_tx:
        return []
    qs = T.objects.filter(id__in=list(per_tx), entity_id=book_id, status__in=list(T.POSTED), kind__in=COUNTED_KINDS).exclude(
        category__system_role__in=NOT_COUNTED_ROLES)
    if start:
        qs = qs.filter(date__gte=start)
    if end:
        qs = qs.filter(date__lte=end)
    return [(t, min(per_tx[t.id], t.amount)) for t in qs.select_related("account", "journal", "category").prefetch_related("journal__lines")]


def _kept_deposits(place: Place, book_id) -> list[tuple]:
    """[(date, currency, amount)] for deposit money a property kept, while it still stands (its payback posted, or its entry not undone)."""
    if place.target_type != "property":
        return []
    from apps.departments.properties.models import DepositReturn

    from .models import JournalEntry

    mark_of = {m.carrier_id: m.amount for m in MoneyMark.objects.filter(_target_filter(place), entity_id=book_id, carrier_type="deposit_kept")}
    rows = list(DepositReturn.objects.filter(id__in=list(mark_of), kept__gt=0).select_related("tenancy"))
    txs = {t.id: t for t in T.objects.filter(id__in=[r.finance_transaction_id for r in rows if r.finance_transaction_id], status__in=list(T.POSTED))}
    js = {j.id: j for j in JournalEntry.objects.filter(id__in=[r.journal_id for r in rows if r.journal_id], reversed_by__isnull=True)}
    out = []
    for r in rows:
        day = txs[r.finance_transaction_id].date if r.finance_transaction_id in txs else (js[r.journal_id].date if r.journal_id in js else None)
        if day is not None:
            out.append((day, r.tenancy.currency, min(mark_of[r.id], r.kept)))
    return out


def figures(target_type, target_id, account, params) -> dict:
    """Money in, out and left for one place, worked out only from its own marks in its own book, in the shape the Money section reads.
    Refused as "not found" to someone who may not see the place."""
    place = _load(target_type, target_id)
    if place is None or not can_see(account, place):
        raise PermissionDeniedError(NOT_FOUND)
    return figures_of(place, params)


def figures_of(place: Place, params) -> dict:
    """`figures` for a place already found and already allowed (also the check that the data migration changed nothing)."""
    from . import area_money_records as records
    from .views import tx_direction

    start, end, label = periods.period(params)
    book_id = _book_id(place)
    sums: dict = {}

    def add(currency, key, amount):
        row = sums.setdefault(currency, {"in": ZERO, "out": ZERO})
        row[key] += amount

    if book_id is not None:
        for t, share in _counted_transactions(place, book_id, start, end):
            direction = tx_direction(t)
            if direction in ("in", "out"):
                add(t.currency, direction, share)
        for day, currency, amount in _kept_deposits(place, book_id):
            if (start is None or day >= start) and (end is None or day <= end):
                add(currency, "in", amount)
    held: dict = {}
    if place.target_type == "property" and book_id is not None:
        book = FinancialEntity.objects.filter(id=book_id).first()
        for tenancy, amount in (records._held_rows(place.place, book) if book is not None else []):
            held[tenancy.currency] = held.get(tenancy.currency, ZERO) + amount
    return {"period": label, "own": True,
            "currencies": [{"currency": c, "in": str(v["in"]), "out": str(v["out"]), "ended_with": str(v["in"] - v["out"])} for c, v in sorted(sums.items())],
            "deposits_held": [{"currency": c, "amount": str(v)} for c, v in sorted(held.items())]}


def recent_for(target_type, target_id, account, row_of, limit=10) -> list:
    """The latest counted records of one place. Each shows only the part that belongs to it, never the whole of a split."""
    place = _load(target_type, target_id)
    if place is None or not can_see(account, place) or _book_id(place) is None:
        return []
    rows = sorted(_counted_transactions(place, _book_id(place)), key=lambda x: (x[0].date, x[0].created_at), reverse=True)
    return [{**row_of(t), "amount": str(share)} for t, share in rows[:limit]]
