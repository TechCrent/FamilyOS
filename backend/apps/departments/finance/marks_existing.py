"""Marks for the records that were made before marks existed, and the proof that nothing changed.

`mark_existing()` is plain and can be run again and again (it only adds or tops up marks; it never removes one and never moves money).
It marks:
  - every countable transaction of a book that was made for exactly one place (a business or property book that one place uses),
    with what no other mark has taken, to that place;
  - the rent and the repairs of properties, and the deposit money properties kept, wherever they are recorded.
It never marks a whole family fund.

`rehearse()` is for a copy of the real data: it takes what every book and every place shows, runs `mark_existing()`, takes it again,
and lists every difference. Differences are only expected for a place that kept its money in a family fund (it now shows only its own
marks, as it should), or in a book that two places use.
"""

from __future__ import annotations

from collections import namedtuple
from decimal import Decimal

from django.db import transaction

from . import ledger

ZERO = Decimal("0.00")
ALL_TIME = {"period": "all"}
# Written out here (not imported) so a migration that runs this never depends on code that may change later.
COUNTED_KINDS = ("income", "expense", "reimbursement", "distribution", "contribution")
NOT_COUNTED_ROLES = ("deposits_held", "held_for_partners", "deals_in_progress", "property_building")
PLACE_TYPES = ("business", "property")

Models = namedtuple("Models", "Transaction MoneyMark FinancialEntity JournalEntry Business Property RentPayment MaintenanceRequest DepositReturn")


def live_models() -> Models:
    """The real models, for the app and for a rehearsal on a copy."""
    from apps.departments.businesses.models import Business
    from apps.departments.properties.models import DepositReturn, MaintenanceRequest, Property, RentPayment

    from .models import FinancialEntity, JournalEntry, Transaction
    from .models_marks import MoneyMark

    return Models(Transaction, MoneyMark, FinancialEntity, JournalEntry, Business, Property, RentPayment, MaintenanceRequest, DepositReturn)


def historical_models(apps) -> Models:
    """The models as a migration sees them (`apps.get_model`), so a column added later never breaks it."""
    get = apps.get_model
    return Models(get("finance", "Transaction"), get("finance", "MoneyMark"), get("finance", "FinancialEntity"), get("finance", "JournalEntry"),
                  get("businesses", "Business"), get("properties", "Property"), get("properties", "RentPayment"),
                  get("properties", "MaintenanceRequest"), get("properties", "DepositReturn"))


def _others(m, carrier_ids) -> dict:
    """{carrier id: {(target_type, target_id): amount}} for transaction marks already there."""
    out: dict = {}
    for cid, tt, tid, amount in m.MoneyMark.objects.filter(carrier_type="transaction", carrier_id__in=list(carrier_ids)).values_list(
            "carrier_id", "target_type", "target_id", "amount"):
        out.setdefault(cid, {})[(tt, tid)] = amount
    return out


def _write(m, tx_id, book_id, tx_amount, target_type, target_id, existing) -> bool:
    """Give the place what is left of the transaction (never above it). True when a mark was added or changed."""
    taken = sum((a for k, a in existing.items() if k != (target_type, target_id)), ZERO)
    wanted = ledger.money(tx_amount) - taken
    if wanted <= 0 or existing.get((target_type, target_id)) == wanted:
        return False
    m.MoneyMark.objects.update_or_create(carrier_type="transaction", carrier_id=tx_id, target_type=target_type, target_id=target_id,
                                         defaults={"entity_id": book_id, "amount": wanted})
    existing[(target_type, target_id)] = wanted
    return True


def places_with_a_book(m=None) -> dict:
    """{book id: [(kind, place id)]} for places that keep their own link (businesses and properties not deleted)."""
    m = m or live_models()
    out: dict = {}
    for model, kind in ((m.Business, "business"), (m.Property, "property")):
        for eid, pid in model.objects.filter(finance_entity_id__isnull=False, is_archived=False).values_list("finance_entity_id", "id"):
            out.setdefault(eid, []).append((kind, pid))
    return out


def mark_book_for(book_id, target_type, target_id, m=None) -> int:
    """Everything countable in the book that no other mark has taken belongs to this place: it was made for it alone."""
    m = m or live_models()
    txs = list(m.Transaction.objects.filter(entity_id=book_id, kind__in=COUNTED_KINDS).exclude(category__system_role__in=NOT_COUNTED_ROLES)
               .values_list("id", "amount"))
    marks = _others(m, [i for i, _ in txs])
    return sum(1 for tx_id, amount in txs if _write(m, tx_id, book_id, amount, target_type, target_id, marks.setdefault(tx_id, {})))


def adopt_book(book) -> int:
    """Called just before a second place uses a book: the one place that had it alone keeps, as marks, what was its own."""
    if book.entity_type not in PLACE_TYPES:
        return 0
    using = places_with_a_book().get(book.id, [])
    return mark_book_for(book.id, *using[0]) if len(using) == 1 else 0


def _rent_and_repairs(m, counts) -> None:
    """Rent and finished repairs recorded in Finance, to their property, whichever book they are in."""
    for label, rows in (
            ("rent", m.RentPayment.objects.filter(kind="rent", finance_transaction_id__isnull=False).values_list(
                "finance_transaction_id", "tenancy__property_id")),
            ("repairs", m.MaintenanceRequest.objects.filter(finance_transaction_id__isnull=False).values_list("finance_transaction_id", "property_id"))):
        pairs = list(rows)
        txs = {i: (e, a) for i, e, a in m.Transaction.objects.filter(id__in=[p[0] for p in pairs], kind__in=COUNTED_KINDS).values_list(
            "id", "entity_id", "amount")}
        marks = _others(m, txs)
        for tx_id, prop_id in pairs:
            if tx_id in txs and _write(m, tx_id, txs[tx_id][0], txs[tx_id][1], "property", prop_id, marks.setdefault(tx_id, {})):
                counts[label] += 1


def _deposits_kept(m, counts) -> None:
    rows = list(m.DepositReturn.objects.filter(kept__gt=0).values_list("id", "kept", "finance_transaction_id", "journal_id", "tenancy__property_id"))
    tx_book = dict(m.Transaction.objects.filter(id__in=[r[2] for r in rows if r[2]]).values_list("id", "entity_id"))
    j_book = dict(m.JournalEntry.objects.filter(id__in=[r[3] for r in rows if r[3]]).values_list("id", "entity_id"))
    for rid, kept, tx_id, journal_id, prop_id in rows:
        book_id = tx_book.get(tx_id) or j_book.get(journal_id)
        if book_id is None:
            continue
        _, made = m.MoneyMark.objects.update_or_create(
            carrier_type="deposit_kept", carrier_id=rid, target_type="property", target_id=prop_id,
            defaults={"entity_id": book_id, "amount": ledger.money(kept)})
        counts["deposits_kept"] += int(made)


def mark_existing(*, models=None, dry_run=False) -> dict:
    """Marks for what was recorded before marks existed. Repeatable: it only adds or tops up marks. `models`: a Models tuple (a migration
    passes historical_models(apps)); the real models by default. With `dry_run` everything is done and then undone, for the counts."""
    m = models or live_models()
    counts = {"books_made_for_one_place": 0, "transactions_marked": 0, "rent": 0, "repairs": 0, "deposits_kept": 0,
              "places_on_a_family_fund": 0, "books_used_by_two_places": 0}
    with transaction.atomic():
        _rent_and_repairs(m, counts)  # first: a property's rent in its business's book is the property's, and the business gets what is left
        _deposits_kept(m, counts)
        used = places_with_a_book(m)
        books = {b.id: b for b in m.FinancialEntity._base_manager.filter(id__in=list(used))}
        for book_id, places in used.items():
            book = books.get(book_id)
            if book is None:
                continue
            if len(places) > 1:
                counts["books_used_by_two_places"] += 1
            elif book.entity_type in PLACE_TYPES:
                counts["books_made_for_one_place"] += 1
                counts["transactions_marked"] += mark_book_for(book_id, *places[0], m=m)
            else:
                counts["places_on_a_family_fund"] += 1  # never a whole family fund
        if dry_run:
            transaction.set_rollback(True)
    return counts


# --- the proof: what every book and place showed before, and after -------------------------------------------------------------


def _currencies(figs) -> list:
    return [{k: row[k] for k in ("currency", "in", "out")} for row in figs.get("currencies", [])]


def snapshot(*, legacy: bool) -> dict:
    """What every book, and every place, shows for all time. `legacy`: how places worked out their figures before marks (a property in
    a book it shares from its business: from its own rent and repairs, else the whole book); otherwise as they do now."""
    from apps.departments.businesses.models import Business
    from apps.departments.properties.models import Property

    from . import area_money, area_money_records, marks
    from .models import FinancialEntity

    out: dict = {}
    for book in FinancialEntity.all_objects.all():
        out[("book", str(book.id))] = _currencies(area_money._figures(book, ALL_TIME))
    for model, kind in ((Business, "business"), (Property, "property")):
        for area in model.objects.filter(is_archived=False):
            book, follows = area_money.book_for(area)
            if book is None:
                continue
            if legacy:
                figs = area_money_records.own_figures(area, book, ALL_TIME) if follows else area_money._figures(book, ALL_TIME)
            elif area_money.whole_book(area, book):
                figs = area_money._figures(book, ALL_TIME)
            else:
                figs = marks.figures_of(marks._load(kind, area.id), ALL_TIME)
            held = {r["currency"]: r["amount"] for r in figs.get("deposits_held", [])}
            out[(kind, str(area.id))] = _currencies(figs)
            out[(kind + "_deposits", str(area.id))] = sorted(held.items())
    return out


def rehearse() -> dict:
    """On a copy: counts, and every place or book whose figures are not the same before and after. Nothing is left undone; run it only on
    a copy of the data."""
    before = snapshot(legacy=True)
    counts = mark_existing()
    after = snapshot(legacy=False)
    differences = [{"what": key, "before": before[key], "after": after.get(key)} for key in before if before[key] != after.get(key)]
    return {"counts": counts, "checked": len(before), "differences": differences}
