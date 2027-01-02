"""Set up the book of a business, property or deal in one step ("Set up its book").

One transaction makes the book, its first account with its keeper, access for the people who run the place, and the approver, or
nothing at all. Whoever runs a FAMILY place may do it, with no create-funds permission. A PRIVATE place gets a private book (the
same `owner_person`), made only by its owner or the guardian of a child who owns it, never the console, with no approver and no
keeper (a private book has none). A place that already has a book is refused. Frozen or looked-after places are refused too.

A deal's book and account are set by the deals services (`update_deal`), which check the currency and who may use the book."""

from __future__ import annotations

import uuid

from django.db import transaction

from apps.platform.authz.authority import is_minor
from apps.platform.authz.services import has_active_membership
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.home import home_currency

from . import area_money, marks
from . import services as fin
from .models import FinancialAccessGrant, FinancialEntity

KINDS = ("business", "property", "deal")
NOT_FOUND = "Not found."
ACCOUNT_TYPES = ("bank", "cash", "savings", "mobile_money", "other")
BOOK_TYPE = {"business": FinancialEntity.EntityType.BUSINESS, "property": FinancialEntity.EntityType.PROPERTY,
             "deal": FinancialEntity.EntityType.BUSINESS}  # a deal's own book is a place book too, so it follows the deal in a handover
G = FinancialAccessGrant.AccessLevel


def _uuid(value) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except (ValueError, TypeError, AttributeError):
        return False


def _kind(name):
    from apps.departments.places import registry

    registry.load()
    if name not in KINDS or name not in registry.kinds():
        raise PermissionDeniedError(NOT_FOUND)
    return registry.kinds()[name]


def book_id_of(kind_name, record):
    return record.entity_id if kind_name == "deal" else record.finance_entity_id


def _chosen_account(family, account_id, what):
    """An adult family member (never the console) chosen by id."""
    from apps.departments.places import people
    from apps.platform.identity.models import UserAccount

    found = UserAccount.objects.filter(id=account_id).select_related("person").first() if _uuid(account_id) else None
    if found is None or not people.is_member(found, family):
        raise ValidationPlatformError(f"Choose {what} from the family.")
    if people.is_console(found) or getattr(found, "is_console_holder", False):
        raise ValidationPlatformError(f"The console can't be {what}. Choose a family member.")
    if is_minor(found.person):
        raise ValidationPlatformError(f"Someone under 18 can't be {what}.")
    return found


def _allowed(actor, family, kind, record, private) -> object:
    """Who may set it up. The owner (or guardian) of a private place; whoever runs a family one. Anyone who can't know about it gets
    "not found"."""
    from apps.departments.places import people

    place = marks._load(kind.name, record.id)
    if place is None or not marks.can_see(actor, place):
        raise PermissionDeniedError(NOT_FOUND)
    if private:
        if fin.is_child(actor) or not people.is_owner(actor, kind, record, family):
            raise PermissionDeniedError("Only its owner can set up its book.")
        return kind.owner_person(record)
    if people.is_console(actor) or fin.is_child(actor):
        raise PermissionDeniedError("Someone who runs it sets up its book.")
    if not kind.may_manage(actor, record):
        raise PermissionDeniedError("Only someone who runs it can set up its book.")
    return None


def _inputs(d, kind_name, record) -> dict:
    from . import ledger

    def text(key):
        return str(d.get(key) or "").strip()

    name = text("name") or getattr(record, "name", "") or ""
    account_name = text("account_name")
    if not account_name:
        raise ValidationPlatformError("Give its first account a name.")
    account_type = d.get("account_type") or "bank"
    if account_type not in ACCOUNT_TYPES:
        raise ValidationPlatformError("Choose bank, cash, savings, mobile money or other for the account.")
    if account_type == "other" and not text("institution_name"):
        raise ValidationPlatformError("Name where the money is kept.")
    wanted = text("currency")
    if kind_name == "deal":
        if wanted and ledger.currency(wanted) != record.currency:
            raise ValidationPlatformError(f"This deal is in {record.currency}, so its book must be kept in {record.currency}.")
        wanted = record.currency
    return {"name": name[:255], "account_name": account_name[:255], "account_type": account_type, "currency": ledger.currency(wanted or home_currency()),
            "institution_name": text("institution_name")[:255], "provider_id": d.get("provider_id") or None}


def _lock(record):
    """The place, locked, so two people setting up at once make one book. Read again, so a book made a moment ago is seen."""
    return type(record)._base_manager.select_for_update().get(pk=record.pk)


def _runners(kind, record, actor) -> list:
    """Everyone who runs a family place and may manage its book: adults, never the console, never a child."""
    out = {actor.id: actor}
    for a in kind.managers(record) or []:
        if a is not None and a.id not in out and not getattr(a, "is_console_holder", False) and a.person_id and not fin.is_child(a) \
                and has_active_membership(person=a.person, family_group=record.family_group):
            out[a.id] = a
    return list(out.values())


def check_may_set_up(actor, family, kind_name, place_id) -> bool:
    """Refuses anyone who may not set up this place's book. Is the place a private one?"""
    kind = _kind(kind_name)
    record = kind.find(family, place_id) if _uuid(place_id) else None
    if record is None:
        raise PermissionDeniedError(NOT_FOUND)
    private = bool(kind.is_private(record))
    _allowed(actor, family, kind, record, private)
    return private


def set_up(*, actor, family, kind_name, place_id, d) -> dict:
    """Make the book for a place. `d`: name, currency, account_name, account_type, institution_name?, keeper_id?, approver_id?.
    Returns {book, account, approver} for the screen."""
    from apps.departments.places import handover, people

    kind = _kind(kind_name)
    record = kind.find(family, place_id) if _uuid(place_id) else None
    if record is None:
        raise PermissionDeniedError(NOT_FOUND)
    private = bool(kind.is_private(record))
    owner = _allowed(actor, family, kind, record, private)
    stop = handover.blocks(kind_name, record, "set_book")
    if stop:
        raise ValidationPlatformError(stop)
    if book_id_of(kind_name, record):
        raise ValidationPlatformError("It already has a book. Choose another book for it in its Money section.")
    inp = _inputs(d, kind_name, record)
    keeper = approver = None
    if private:
        if d.get("keeper_id") or d.get("approver_id"):
            raise ValidationPlatformError("A private book has no keeper and no approver. It is its owner's alone.")
    else:
        keeper = _chosen_account(family, d.get("keeper_id"), "who keeps the money") if d.get("keeper_id") else actor
        approver = _chosen_account(family, d.get("approver_id"), "who approves payments") if d.get("approver_id") else None
        if approver is not None and people.same(approver, actor):
            raise ValidationPlatformError("Choose someone else to approve its payments. You run it.")
    with transaction.atomic():
        record = _lock(record)
        if book_id_of(kind_name, record):
            raise ValidationPlatformError("It already has a book. Choose another book for it in its Money section.")
        if kind_name != "deal":
            area_money._leave(record)  # a tenant's deposit in its business's book is settled first
        book = fin.create_financial_entity(
            account=actor, family_group=family, name=inp["name"], entity_type=BOOK_TYPE[kind_name], primary_currency=inp["currency"],
            description=f"Money of a {kind_name}.", place_owner=owner, for_place=not private)
        if not private:
            for a in _runners(kind, record, actor):
                FinancialAccessGrant.objects.get_or_create(entity=book, account=a, access_level=G.MANAGE,
                                                           defaults={"granted_by": actor, "reason": "Runs the place"})
            if approver is not None:
                FinancialAccessGrant.objects.get_or_create(entity=book, account=approver, access_level=G.APPROVE,
                                                           defaults={"granted_by": actor, "reason": "Approves its payments"})
        fa = fin.add_account(actor=actor, entity=book, name=inp["account_name"], account_type=inp["account_type"], currency=inp["currency"],
                             institution_name=inp["institution_name"], keeper=keeper, provider_id=inp["provider_id"])
        _link(actor, kind_name, record, book, fa)
        fin._event(book, actor, "area_linked", f"Now keeps the money of a {kind_name}.", book)
    return {"book": {"id": str(book.id), "name": book.name, "currency": book.primary_currency, "private": book.is_personal},
            "account": {"id": str(fa.id), "name": fa.name, "currency": fa.currency, "keeper": fa.keeper_id and str(fa.keeper_id)},
            "approver_id": str(approver.id) if approver is not None else None, "place": {"kind": kind_name, "id": str(record.id)}}


def _link(actor, kind_name, record, book, fa) -> None:
    """The place now uses the book. A business or property keeps the id; a deal goes through its own services, which check the book."""
    if kind_name == "deal":
        from apps.departments.deals import services as deals

        deals.update_deal(actor=actor, deal=record, d={"entity_id": str(book.id), "account_id": str(fa.id)})
        return
    record.finance_entity_id = book.id
    record.save(update_fields=["finance_entity_id", "updated_at"])
    area_money._tell_area(kind_name, record, actor, "finance_linked", "Its Finance book was set.")


def can_set_up(actor, family, kind_name, record) -> bool:
    """For a screen: show the button only when the server would accept it (the place has no book and the person may make one)."""
    try:
        kind = _kind(kind_name)
        private = bool(kind.is_private(record))
        _allowed(actor, family, kind, record, private)
    except (PermissionDeniedError, ValidationPlatformError):
        return False
    from apps.departments.places import handover

    return not book_id_of(kind_name, record) and not handover.blocks(kind_name, record, "set_book")
