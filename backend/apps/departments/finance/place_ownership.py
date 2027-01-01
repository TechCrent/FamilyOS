"""A private business or property has a private book: the book records the same owner (`owner_person`), which is what makes it
private money everywhere in Finance (FinancialEntity.is_personal). A family one's book has no owner.

The place decides; the book follows it: when it is made private or family, and when it is handed over."""

from __future__ import annotations

from .models import FinancialEntity

PLACE_TYPES = (FinancialEntity.EntityType.BUSINESS, FinancialEntity.EntityType.PROPERTY)


def own_book(record):
    """The book made for this place, or None. A family fund it uses, or its owner's general book, is never its own."""
    if not getattr(record, "finance_entity_id", None):
        return None
    return FinancialEntity.objects.filter(id=record.finance_entity_id, family_group_id=record.family_group_id, entity_type__in=PLACE_TYPES).first()


def books_of(record) -> list:
    """Its own book and, for a business, the books of the properties it owns: they always change hands together."""
    from apps.departments.businesses.models import Business

    places = [record]
    if isinstance(record, Business):
        from apps.departments.properties.privacy import owned_by

        places += list(owned_by(record))
    return list({b.id: b for b in map(own_book, places) if b is not None}.values())


def stops_private(record, person) -> list[str]:
    """What must be settled before this place's money can become one person's own: plain sentences."""
    from . import services as fin

    if not getattr(record, "finance_entity_id", None):
        return []
    book = own_book(record)
    if book is None:
        return ["It keeps its money in a family fund. Give it its own book, or remove the link, first."]
    out = []
    others = [g for g in fin.active_grants(book).select_related("account") if person is None or g.account.person_id != person.id]
    if others:
        n = len({g.account_id for g in others})
        out.append(f"{n} other {'person has' if n == 1 else 'people have'} access to its money. Remove that first.")
    if any(a.is_kept and (a.held_by_id or person is None or a.keeper.person_id != person.id) for a in book.accounts.filter(is_archived=False)):
        out.append("Someone else keeps one of its accounts. Take it back first.")
    return out


def make_private(record, person, actor) -> None:
    from . import services as fin

    for book in books_of(record):
        if book.owner_person_id == person.id:
            continue
        book.owner_person = person
        book.save(update_fields=["owner_person", "updated_at"])
        fin._event(book, actor, "made_private", "Now private money", None)


def make_family(record, actor) -> None:
    """The family's money from now on. Its former owner keeps running it, as anyone who sets up a family book does."""
    from . import services as fin
    from .models import FinancialAccessGrant

    for book in books_of(record):
        if book.owner_person_id is None:
            continue
        account = getattr(book.owner_person, "account", None)
        book.owner_person = None
        book.save(update_fields=["owner_person", "updated_at"])
        if account is not None and not fin.active_grants(book).filter(account=account, access_level="manage").exists():
            FinancialAccessGrant.objects.create(entity=book, account=account, access_level="manage", granted_by=account, reason="Owned it before")
        fin._event(book, actor, "made_family", "Now family money", None)


# --- books from before a private place's book recorded its owner -----------------------------------------------------------

WAITING_PAYMENTS = ("pending_approval", "approved", "initiated")
WAITING_CLAIMS = ("submitted", "approved", "partially_approved", "awaiting_payment", "disputed")


def give_owners(Property, Entity, Account, Grant, Payment, Claim) -> tuple[int, int]:
    """(given their owner, left for later). A book somebody else keeps, can see or is waiting on stays as it is until that is
    settled, so nobody loses access or a payment halfway. Called by the migration and then daily, with the models to use."""
    done = later = 0
    rows = Property.objects.filter(ownership="individual", owner_person__isnull=False, finance_entity_id__isnull=False)
    for p in rows.select_related("owner_person"):
        book = Entity.objects.filter(id=p.finance_entity_id, family_group_id=p.family_group_id, owner_person__isnull=True,
                                     entity_type__in=["business", "property"]).first()
        if book is None:
            continue
        pid = p.owner_person_id
        kept = Account.objects.filter(entity=book, is_archived=False)
        busy = (kept.filter(held_by__isnull=False).exists()
                or kept.filter(keeper__isnull=False).exclude(keeper__person_id=pid).exists()
                or Grant.objects.filter(entity=book, is_archived=False).exclude(account__person_id=pid).exists()
                or Payment.objects.filter(entity=book, status__in=WAITING_PAYMENTS).exists()
                or Claim.objects.filter(entity=book, status__in=WAITING_CLAIMS).exists())
        if busy:
            later += 1
            continue
        Entity.objects.filter(id=book.id).update(owner_person_id=pid)
        done += 1
    return done, later


def settle_older_books() -> int:
    from apps.departments.properties.models import Property

    from .models import ExpenseClaim, FinancialAccessGrant, FinancialAccount, PaymentRequest

    return give_owners(Property, FinancialEntity, FinancialAccount, FinancialAccessGrant, PaymentRequest, ExpenseClaim)[0]
