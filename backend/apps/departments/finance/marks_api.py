"""What the screens and endpoints need around marks (the rules are in marks.py): reading a request's `marks`, adding `marks` to a record's
answer, the places a person may mark for a book, and changing the marks of a record that is already there."""

from __future__ import annotations

from collections import defaultdict

from django.apps import apps

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import charges, ledger, marks
from . import services as fin
from .models import FinancialEntity, Transaction
from .models_marks import MoneyMark


# An ordinary record marked for a deal would count as income or a cost, and the deal's own figures would never see it.
DEAL_MONEY = "Add a deal's money from the deal itself, so its figures count it."


def parse(value) -> list | None:
    """The `marks` an old client never sends: None, so nothing changes for it. Else a list of {target_type, target_id, amount?}."""
    if value in (None, ""):
        return None
    if not isinstance(value, list) or not all(isinstance(r, dict) for r in value):
        raise ValidationPlatformError("Give the places it belongs to as a list.")
    if any(r.get("target_type") == "deal" for r in value):
        raise ValidationPlatformError(DEAL_MONEY)
    return [{"target_type": r.get("target_type"), "target_id": r.get("target_id"), "amount": r.get("amount")} for r in value]


def _rows(by_carrier, ids, account) -> dict:
    """{carrier id: rows} for many records at once: one query for the marks, and each place worked out once."""
    seen: dict = {}
    out: dict = defaultdict(list)
    for m in by_carrier:
        key = (m.target_type, m.target_id)
        if key not in seen:
            seen[key] = marks._shown(account, *key)
        out[str(m.carrier_id)].append({"target_type": m.target_type, **seen[key], "amount": str(m.amount)})
    return {str(i): out.get(str(i), []) for i in ids}


def rows_by_id(carrier_type, ids, account) -> dict:
    ids = list(ids)
    found = MoneyMark.objects.filter(carrier_type=carrier_type, carrier_id__in=ids).order_by("created_at", "id")
    return _rows(found, ids, account)


def add_marks(data: dict, carrier, account, hidden=False) -> dict:
    """`data` with `marks` added (no amounts for someone who may not see amounts)."""
    data["marks"] = [] if hidden else marks.rows_for(carrier, account)
    return data


def places_to_mark(actor, family, book: FinancialEntity) -> list[dict]:
    """[{id, kind, name}]: the businesses and properties that chose this book and that this person may mark money for. A part is listed with
    its property. Never a deal: its money is added from the deal."""
    from apps.departments.places import registry

    registry.load()
    out = []
    for kind_name in marks.TARGETS:
        if kind_name in ("part", "deal"):
            continue
        rows = apps.get_model(*marks.PLACE_RAW[kind_name]).objects.filter(family_group=family, is_archived=False)
        for row in rows:
            place = marks._load(kind_name, row.id)
            if place is None or marks._book_id(place) != book.id or not marks.may_mark(actor, kind_name, row.id):
                continue
            out.append({"id": str(row.id), "kind": kind_name, "name": row.name})
            if kind_name == "property":
                for part in row.components.filter(is_archived=False):
                    out.append({"id": str(part.id), "kind": "part", "name": f"{part.name}, {row.name}"})
    return sorted(out, key=lambda r: (r["kind"], r["name"].lower()))


def may_change(actor, tx) -> bool:
    """Someone who records in the book and may alter its records (a personal book: its owner, or whoever looks after a child's money)."""
    a = fin.access_of(actor, tx.entity)
    return bool((a.manage or a.keeper) and not a.minor and not a.via_emergency and fin.may_alter_records(actor, tx.entity))


def change(*, actor, tx: Transaction, rows) -> list:
    """Replace the places a record belongs to. Not for a cancelled or undone one, one checked against a statement, one in a closed month,
    or one a loan, investment or deal made (its places are set there)."""
    if not may_change(actor, tx):
        raise PermissionDeniedError("You can't change this record's places.")
    if tx.status in (Transaction.Status.REVERSED, Transaction.Status.CANCELLED):
        raise ValidationPlatformError("It was cancelled or undone, so nothing can be marked on it.")
    if tx.status == Transaction.Status.RECONCILED:
        raise ValidationPlatformError("It was checked against a statement, so its places can't be changed.")
    if tx.source_type in fin.WORKFLOW_SOURCES and tx.source_type != "payment":  # a payment's places may be put right; the rest are set where they were made
        raise ValidationPlatformError("It was made somewhere else in the app, so its places are changed there.")
    ledger.require_open(tx.entity, tx.date)
    parsed = parse(rows)
    if parsed is None:
        raise ValidationPlatformError("Give the places it belongs to.")
    out = marks.set_marks(actor=actor, carrier=tx, rows=parsed)
    charges.remark(tx)
    fin._event(tx.entity, actor, "marks_changed", f"Changed which places {tx.reference} belongs to.", tx)
    return out
