"""Business and property money: a business or a property has one Finance book.

Finance is the only place money is kept. This file only decides who may link a book to a business or property, what each
side may see of the other, and what the "Money" section of the business or property shows. Recording rent, deposits and
repairs in the book is in area_money_records.py.

The two sides never lend their rights to each other:
  - seeing a business or property says nothing about its book (not its name, balance or records);
  - seeing the book opens nothing of the business or property but that it exists, and its name when the person may see it.
"""

from __future__ import annotations

from decimal import Decimal

from django.db import IntegrityError, transaction

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.home import home_currency

from . import keepers, ledger, marks, periods
from . import services as fin
from .models import FinancialEntity, Transaction
from .place_ownership import shared_with_others
from .private_names import scrub

KINDS = ("business", "property")
GROUPS = ("funds", "businesses", "properties", "personal")
GROUP_LABELS = {"funds": "Funds", "businesses": "Businesses", "properties": "Properties", "personal": "Personal"}
RECENT = 10
NOT_FOUND = "Not found."


# --- which group a book is in (the Finance overview) ---------------------------------------------------------------------------


def places_using(entity_ids, deleted=False) -> dict:
    """{book id: [(kind, place id)]}: the businesses, properties and deals that chose each book (their own link; a property that
    follows its business's book is not counted). Deleted ones count only with `deleted`:
    their records are still in the book, so a question about privacy has to ask for them."""
    from apps.departments.businesses.models import Business
    from apps.departments.properties.models import Property

    ids = list(entity_ids)
    out: dict = {}
    for model, kind in ((Property, "property"), (Business, "business")):
        for eid, pid in model.objects.filter(finance_entity_id__in=ids, **({} if deleted else {"is_archived": False})).values_list("finance_entity_id", "id"):
            out.setdefault(eid, []).append((kind, pid))
    deal = marks.deal_model()  # None until deals exist
    if deal is not None:
        deals = deal.objects.filter(entity_id__in=ids)
        if not deleted:
            deals = deals.filter(is_archived=False)
        for eid, pid in deals.values_list("entity_id", "id"):
            out.setdefault(eid, []).append(("deal", pid))
    return out


def areas_using(entity_ids) -> dict:
    """`places_using` without deals. A deal run from a business's book is that business's own money at work, like an investment: it never
    turns the book into a shared one, so the business keeps its figures, its history and its group."""
    return {eid: kept for eid, rows in places_using(entity_ids).items() if (kept := [r for r in rows if r[0] in KINDS])}


def _linked(entity_ids) -> dict:
    """{book id: "business" | "property"} for the books that exactly one business or property uses."""
    return {eid: rows[0][0] for eid, rows in areas_using(entity_ids).items() if len(rows) == 1}


def _group(entity, linked_kind, several=False) -> str:
    if several and not entity.is_personal:
        return "funds"  # a book several places share stays a fund
    kind = linked_kind or entity.entity_type
    if entity.is_personal and entity.entity_type not in KINDS:
        return "personal"  # whatever keeps its money there: someone let into the book never learns of a private place from it
    return {"business": "businesses", "property": "properties"}.get(kind, "funds")


def groups_of(entities) -> dict:
    """{book id: group} for the overview. A book that exactly one business or property uses is shown with it (as before); one that
    several places use, or a family fund, is under Funds."""
    books = list(entities)
    used = areas_using([e.id for e in books])
    out = {}
    for e in books:
        rows = used.get(e.id, [])
        out[e.id] = _group(e, rows[0][0] if len(rows) == 1 else None, several=len(rows) > 1)
    return out


def group_of(entity) -> str:
    return groups_of([entity])[entity.id]


def group_filter(books: list, group: str | None) -> list:
    """Narrow [(book, access)] to one group; an unknown group is refused."""
    if not group:
        return books
    if group not in GROUPS:
        raise ValidationPlatformError("Choose Funds, Businesses, Properties or Personal.")
    wanted = groups_of([e for e, _ in books])
    return [(e, a) for e, a in books if wanted[e.id] == group]


def group_totals(books) -> list[dict]:
    """A subtotal for each group of the books already counted for a person: [{group, label, books, currencies}], empty groups left out.
    Different currencies are never added. Uses the same per-book figures as the overview's "Total in funds"."""
    from .totals import _held

    books = list(books)
    where = groups_of(books)
    out = []
    for group in GROUPS:
        mine = [b for b in books if where[b.id] == group]
        if mine:
            out.append({"group": group, "label": GROUP_LABELS[group], "books": len(mine), "currencies": _held(mine)})
    return out


# --- the business or property, and what the person may do with it --------------------------------------------------------------


def _model(kind):
    from apps.departments.businesses.models import Business
    from apps.departments.properties.models import Property

    if kind not in KINDS:
        raise PermissionDeniedError(NOT_FOUND)
    return Business if kind == "business" else Property


def _services(kind):
    from apps.departments.businesses import services as bs
    from apps.departments.properties import services as ps

    return bs if kind == "business" else ps


def area_for(account, family, kind, area_id) -> tuple:
    """(row, rights). Rights: know = may be told its money is kept in Finance; manage = may link and unlink its book;
    finance = works on its rent and repairs. Someone who could not know gets the same answer as for a missing one."""
    model, svc = _model(kind), _services(kind)
    row = model.objects.filter(id=area_id, family_group=family, is_archived=False).first() if svc._uuid(area_id) else None
    if row is None:
        raise PermissionDeniedError(NOT_FOUND)
    acts = svc.actions_for(account, row)
    if "basic" not in acts:
        raise PermissionDeniedError(NOT_FOUND)
    if kind == "business":
        rights = {"know": bool({"manage", "read:finance"} & acts), "manage": "manage" in acts, "finance": False}
    else:
        rights = {"know": bool({"view", "finance", "owner"} & acts), "manage": "owner" in acts, "finance": bool({"finance", "owner"} & acts)}
    if not rights["know"]:
        raise PermissionDeniedError(NOT_FOUND)
    return row, rights


def book_of(area):
    """Its own book, unless it was deleted."""
    if not area.finance_entity_id:
        return None
    return FinancialEntity.objects.filter(id=area.finance_entity_id, family_group_id=area.family_group_id).first()


def whole_book(area, book) -> bool:
    """Is all of this book the money of this one place? Only while the book was made for it (a business or property book) and no other
    place uses it. A fund, or a book more places use, is shown by each place's own marks."""
    from .place_ownership import PLACE_TYPES

    if book is None or area.finance_entity_id != book.id or book.entity_type not in PLACE_TYPES:
        return False
    return len(areas_using([book.id]).get(book.id, [])) == 1


def book_for(area) -> tuple:
    """(book, shared). A property with no book of its own that a business owns uses that business's book. Nothing is written for
    this: it follows the business's book, and giving the property its own book ends it."""
    own = book_of(area)
    if own is not None or not hasattr(type(area), "Ownership"):  # only a property can be owned by a business (a business has its own, private or family, "ownership")
        return own, False
    from apps.departments.businesses.models import Business

    if area.ownership != type(area).Ownership.BUSINESS or not area.business_id:
        return None, False
    biz = Business.objects.filter(id=area.business_id, family_group_id=area.family_group_id, is_archived=False).first()
    book = book_of(biz) if biz is not None else None
    return book, book is not None


# --- linking -------------------------------------------------------------------------------------------------------------------


def _lock(model, pk):
    return model.objects.select_for_update().get(pk=pk)


def may_choose_book(actor, area) -> bool:
    """A family place's book is chosen by whoever runs it; a private one's only by its owner, or the guardian of an owner under 18."""
    from apps.departments.businesses.privacy import owner_authority

    owner = _private_owner(area)
    return owner is None or owner_authority(actor, owner, area.family_group) in ("owner", "guardian")


def _private_owner(area):
    """Whose a private business or property is, else None."""
    from apps.departments.places import registry

    registry.load()
    kind = registry.kind_of("business" if type(area).__name__ == "Business" else "property")
    return kind.owner_person(area) if kind.is_private(area) else None


def _chosen_book(actor, area, entity_id) -> FinancialEntity:
    """The book to use, found and checked under its lock. Anything the person may not use reads as one that isn't there."""
    row = FinancialEntity.all_objects.select_for_update().filter(id=entity_id, family_group_id=area.family_group_id).first() \
        if _svc_uuid(entity_id) else None
    if row is None or row.is_archived:
        raise PermissionDeniedError("You don't have access to this financial entity.")
    access = fin.access_of(actor, row)
    if not access.manage or access.minor or access.via_emergency:
        raise PermissionDeniedError("You need manage access to that book to use it here.")
    owner = _private_owner(area)
    if owner is not None:
        if row.owner_person_id != owner.id or row.entity_type not in (*KINDS, FinancialEntity.EntityType.PERSON):
            raise ValidationPlatformError("A private one keeps its money in its own private book, or its owner's personal book. Create one for it.")
        if row.entity_type in KINDS and shared_with_others(area, row):
            raise ValidationPlatformError("Another private one keeps its money in that book. Use your own personal book, or create one for this.")
    elif row.is_personal:
        raise ValidationPlatformError("A personal book can't be used for a business or property.")
    return row


def _svc_uuid(value) -> bool:
    import uuid

    try:
        uuid.UUID(str(value))
        return True
    except (ValueError, TypeError):
        return False


def _leave(area) -> None:
    """Its present book, locked so nothing is recorded meanwhile, may be left only when it holds no tenant's deposit."""
    from .area_money_records import refuse_while_held

    book, _shared = book_for(area)
    if book is not None:
        refuse_while_held(area, FinancialEntity.all_objects.select_for_update().get(pk=book.pk))


def _tell_area(kind, area, actor, action, note) -> None:
    """The business's or property's own history. Never names the book, so those who can't see it learn nothing."""
    _services(kind)._event(area, actor, action, note)


def set_book(*, actor, family, kind, area_id, entity_id=None, create=False, name="", currency="", reason="") -> FinancialEntity:
    """Create a book for it, or use one the person manages. Changing an existing link needs a reason; all records stay in
    the book they were made in."""
    area, rights = area_for(actor, family, kind, area_id)
    if not rights["manage"] or not may_choose_book(actor, area):
        raise PermissionDeniedError("Only someone who manages it can choose its book." if _private_owner(area) is None
                                    else "Only its owner can choose its book.")
    reason = (reason or "").strip()
    try:
        with transaction.atomic():
            area = _lock(type(area), area.pk)
            if not may_choose_book(actor, area):  # again, now that it is locked (it may have been made private meanwhile)
                raise PermissionDeniedError("Only its owner can choose its book.")
            current = book_of(area)
            if create:
                entity = fin.create_financial_entity(
                    account=actor, family_group=family, name=name or area.name, entity_type=kind,
                    primary_currency=(currency or getattr(area, "currency", "") or home_currency()), description=f"Money of a {kind}.",
                    place_owner=_private_owner(area))
                entity = FinancialEntity.all_objects.select_for_update().get(pk=entity.pk)
            else:
                entity = _chosen_book(actor, area, entity_id)
            if current is not None and current.id == entity.id:
                raise ValidationPlatformError("It already uses that book.")
            if current is not None and not reason:
                raise ValidationPlatformError("Say why you are changing its book. Everything recorded stays where it is.")
            _leave(area)
            from . import marks_existing

            marks_existing.adopt_book(entity)  # a place that had this book alone keeps what was its own, once another shares it
            area.finance_entity_id = entity.id
            area.save(update_fields=["finance_entity_id", "updated_at"])
            what = "changed" if current is not None else "set"
            _tell_area(kind, area, actor, "finance_linked", f"Its Finance book was {what}." + (f" {reason}" if reason else ""))
            fin._event(entity, actor, "area_linked", f"Now keeps the money of a {kind}." + (f" {reason}" if reason else ""), entity)
    except IntegrityError as exc:  # two people at once linking the same new book
        raise ValidationPlatformError("That book was just changed. Look again.") from exc
    return entity


def remove_book(*, actor, family, kind, area_id, reason) -> None:
    area, rights = area_for(actor, family, kind, area_id)
    if not rights["manage"] or not may_choose_book(actor, area):
        raise PermissionDeniedError("Only someone who manages it can remove its book." if _private_owner(area) is None
                                    else "Only its owner can remove its book.")
    reason = (reason or "").strip()
    if not reason:
        raise ValidationPlatformError("Say why you are removing its book. Everything recorded stays in the book.")
    with transaction.atomic():
        area = _lock(type(area), area.pk)
        if not may_choose_book(actor, area):
            raise PermissionDeniedError("Only its owner can remove its book.")
        current = book_of(area)
        if area.finance_entity_id is None:
            raise ValidationPlatformError("It has no book.")
        _leave(area)
        area.finance_entity_id = None
        area.save(update_fields=["finance_entity_id", "updated_at"])
        _tell_area(kind, area, actor, "finance_unlinked", f"Its Finance book was removed. {reason}")
        if current is not None:
            fin._event(current, actor, "area_unlinked", f"No longer keeps the money of a {kind}. {reason}", current)


def books_to_use(actor, family, kind=None, area_id=None) -> list[dict]:
    """The books this person manages that a business or property may use. Several may share a book (`used_by_places` says how many).
    A family place is offered no personal book; a private place, given with `area_id`, only its owner's own books (its own, or the
    owner's personal book)."""
    owner = None
    if kind in KINDS and area_id:
        area, _rights = area_for(actor, family, kind, area_id)
        if not may_choose_book(actor, area):
            return []
        owner = _private_owner(area)
    allowed = (*KINDS, FinancialEntity.EntityType.PERSON)
    mine = [e for e in fin.visible_entities(account=actor, family_group=family)
            if ((e.owner_person_id == owner.id and e.entity_type in allowed) if owner is not None else not e.is_personal)
            and (a := fin.access_of(actor, e)).manage and not a.minor and not a.via_emergency]
    if owner is not None:  # a private place's own book goes with that place alone
        mine = [e for e in mine if e.entity_type not in KINDS or not shared_with_others(area, e)]
    used = places_using([e.id for e in mine])
    return [{"id": str(e.id), "name": e.name, "currency": e.primary_currency, "type": e.get_entity_type_display(),
             "used_by_places": len(used.get(e.id, []))} for e in mine]


def area_of_book(actor, family, entity_id) -> dict:
    """From the book: whether a business or property uses it, and which only to someone who may see that one."""
    entity, _ = fin.get_entity(actor, family, entity_id, "summary")
    using = [(k, pid) for k, pid in places_using([entity.id]).get(entity.id, []) if k in KINDS]
    if not using:
        return {"linked": False}
    out = {"linked": True, "kind": using[0][0], "places": []}  # `places`: only those this person may see, never a private one they can't
    for k, pid in using:
        model, svc = _model(k), _services(k)
        area = model.objects.filter(id=pid, finance_entity_id=entity.id, is_archived=False).first()
        if area is not None and "basic" in svc.actions_for(actor, area):
            out["places"].append({"kind": k, "id": str(area.id), "name": area.name})
    if entity.is_personal and not out["places"]:
        return {"linked": False}  # never that a private place keeps its money here
    if len(using) == 1 and out["places"]:
        out.update(id=out["places"][0]["id"], name=out["places"][0]["name"])  # as 3.2.0 reads it
    return out


# --- the Money section ---------------------------------------------------------------------------------------------------------


def _row(t, viewer) -> dict:
    from .views import tx_direction

    return {"id": str(t.id), "reference": t.reference, "date": str(t.date), "direction": tx_direction(t), "amount": str(t.amount),
            "currency": t.currency, "account": keepers.place_label(t.account), "description": scrub(t.description, viewer, t.entity.family_group),
            "category": t.category.name if t.category_id else None, "kind_label": t.get_kind_display(), "status": t.status,
            "source": t.source_type if t.source_type in ("rent", "deposit", "deposit_return", "repair") else ""}


def deposits_held(book) -> str:
    row = book.ledger_accounts.filter(system_role="deposits_held").first()
    return str(ledger.money(ledger.balances(book).get(row.id, Decimal("0.00")))) if row else "0.00"


def _figures(book, params) -> dict:
    start, end, label = periods.period(params)
    qs = periods.moved(Transaction.objects.filter(entity=book), start, end).select_related("account", "journal", "to_account")
    totals = periods.summarize(qs.prefetch_related("journal__lines"))
    held = deposits_held(book)
    return {"period": label, "currencies": periods.balances_over(totals, [book.id], start, end),
            "deposits_held": [{"currency": book.primary_currency, "amount": held}] if Decimal(held) > 0 else []}


def _recent(book, viewer) -> list[dict]:
    qs = periods.moved(Transaction.objects.filter(entity=book).exclude(kind=Transaction.Kind.OPENING_BALANCE), None, None)
    qs = qs.select_related("account__parent", "category", "journal").prefetch_related("journal__lines").order_by("-date", "-created_at")
    return [_row(t, viewer) for t in qs[:RECENT]]


def _investments(actor, family, kind, area) -> list[dict]:
    from . import investments as inv_s

    field = "business_id" if kind == "business" else "property_id"
    rows = inv_s.visible_investments(actor, family).filter(**{field: area.id})
    out = []
    for inv in rows:
        r = inv_s.rights(actor, inv)
        if r["see"]:
            out.append({"id": str(inv.id), "name": inv.name, "entity_id": str(inv.entity_id), "currency": inv.currency,
                        "amount": str(inv.capital) if r["amounts"] else None})
    return out


def _accounts_to_use(actor, book) -> list[dict]:
    """The accounts this person may record money in or out of: the ones they keep, or any no one keeps when they manage the book.
    A manager may also choose an account someone else keeps: the record then waits for that keeper's yes (`waiting_for` names them)."""
    out = []
    manages = fin.access_of(actor, book).manage
    for fa in keepers.main_accounts(book):
        for leaf in keepers.leaves(fa):
            if leaf.status in ("closed", "frozen"):
                continue
            mine = keepers.may_move(actor, leaf)
            if not mine and not manages:
                continue
            out.append({"id": str(leaf.id), "name": keepers.place_label(leaf), "currency": leaf.currency,
                        "waiting_for": None if mine else keepers.answers_for(leaf)})
    return out


def _may_create(actor, family) -> bool:
    from apps.platform.authz.services import has_permission

    return bool(has_permission(account=actor, family_group=family, permission_code=fin.PERM_CREATE_COLLECTIVE))


def _book_card(actor, book, access) -> dict:
    card = {"exists": True}
    if not access.summary:
        return card
    can_record = bool((access.keeper or access.manage) and not access.minor and not access.via_emergency)
    card.update(id=str(book.id), name=book.name, currency=book.primary_currency, can_record=can_record,
                can_see_records=bool(access.view and not access.minor))
    if can_record:
        card["accounts"] = _accounts_to_use(actor, book)
    return card


def section(*, actor, family, kind, area_id, params) -> dict:
    """What the business's or property's Money section shows this person. Their rights to the book decide every figure.
    In a book the property shares with its business, only the property's own records and what comes from them are shown."""
    from . import area_money_records as records

    area, rights = area_for(actor, family, kind, area_id)
    book, _follows = book_for(area)
    whole = whole_book(area, book)  # the book was made for it alone: all of it is its money. Otherwise only its own marks are.
    chooser = rights["manage"] and may_choose_book(actor, area)
    out = {"kind": kind, "area_id": str(area.id), "can_link": chooser, "can_create": chooser and (_private_owner(area) is not None or _may_create(actor, family)),
           "shared": book is not None and not whole, "book": None, "figures": None, "recent": None, "investments": _investments(actor, family, kind, area)}
    if book is not None:
        out["book"] = {"exists": True}
        access = fin.access_of(actor, book)
        out["book"] = _book_card(actor, book, access)
        if access.summary and not access.minor and not (access.member and not access.view):
            out["figures"] = _figures(book, params) if whole else marks.figures(kind, area.id, actor, params)
        if access.summary and access.view and not access.minor:
            out["recent"] = _recent(book, actor) if whole else marks.recent_for(kind, area.id, actor, lambda t: _row(t, actor))
    if kind == "property" and rights["finance"]:
        out["rent"] = records.items_for(area, book)
    return out
