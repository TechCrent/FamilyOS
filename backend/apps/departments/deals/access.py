"""Who may see and do what with a deal.

Acts, from least to most:
  basic     knows the deal exists, with no amounts (any family member, for a family deal)
  see       sees its partners and its history
  amounts   sees the money
  partner   is named in it (or looks after a child who is): confirms and disputes the closing for that side
  record    may write money moves down (the console does, for a family deal, and never approves anything)
  run       runs it: edits, records, proposes the closing, undoes, cancels (a caretaker only records)
  owner     private deals only: the owner, or a guardian of a child owner

A private deal is known only to its owner and to partners who are family members, that deal only and never its book. The
console, whoever holds it, and members with any role at all are told nothing about it (an approved private-access request lets
the console look at that one deal: services.get). Nobody under 18 runs anything: a
guardian does it for them."""

from __future__ import annotations

from apps.departments.businesses.privacy import owner_authority
from apps.departments.places import handover, people
from apps.platform.authz.authority import is_minor

from .models import Deal, DealPartner


def is_private(deal) -> bool:
    return deal.ownership == "private"


def owner_of(deal):
    return deal.owner_person if is_private(deal) else None


def _console(account) -> bool:
    return people.is_console(account)


def _person_id(account):
    return getattr(account, "person_id", None)


def partner_rows(account, deal) -> list[DealPartner]:
    """The partner rows this account stands for: its own, or a child's it looks after. Never our own side, never the console."""
    if account is None or _console(account):
        return []
    from apps.departments.finance.services import is_guardian_of

    out = []
    for p in deal.partners.filter(ours=False, person__isnull=False).select_related("person"):
        if p.person_id == _person_id(account) or (is_minor(p.person) and is_guardian_of(account, p.person, deal.family_group)):
            out.append(p)
    return out


def _same_human(a, b) -> bool:
    return a is not None and b is not None and people.same(a, b)


def runs(account, deal) -> bool:
    """Runs a family deal: whoever it names, or whoever manages the book it uses. Never the console, never someone under 18."""
    if account is None or _console(account) or not people.adult_ok(account, deal.family_group):
        return False
    if _same_human(deal.run_by, account):
        return True
    if deal.entity_id is not None and not deal.entity.is_personal:
        from apps.departments.finance.services import access_of

        a = access_of(account, deal.entity)
        return bool(a.manage and not a.minor and not a.via_emergency)
    return False


def acts_of(account, deal) -> set[str]:
    """Everything this account may do with this deal, as short words. Empty: it doesn't know the deal exists."""
    if account is None or not getattr(account, "is_active", False):
        return set()
    console = _console(account)
    if not console and not people.is_member(account, deal.family_group):
        return set()
    if is_private(deal) and console:
        return set()
    acts: set[str] = set()
    rows = partner_rows(account, deal)
    if rows:
        acts |= {"basic", "see", "partner"}
        if any(not is_minor(p.person) for p in rows) or any(p.person_id != _person_id(account) for p in rows):
            acts.add("amounts")  # an adult sees the deal's figures; a child doesn't, but whoever looks after the child does
    if is_private(deal):
        acts |= _private_acts(account, deal)
    elif console:
        acts |= {"basic", "see", "amounts", "record"}
    else:
        acts.add("basic")
        if runs(account, deal):
            acts |= {"see", "amounts", "record", "run"}
    hold = handover.hold_of("deal", deal, account) if is_private(deal) else None
    if hold == "hold":
        return acts & {"basic", "see", "amounts", "partner"}
    if hold == "looked_after":
        acts -= {"run", "record"}
    return acts


def _private_acts(account, deal) -> set[str]:
    standing = owner_authority(account, deal.owner_person, deal.family_group)
    hold = handover.hold_of("deal", deal, account)
    if hold == "caretaker":  # the money keeps going; closing it, changing it or its partners waits for the owner
        return {"basic", "see", "amounts"} | ({"record"} if _looks_after_book(account, deal) else set())
    if standing in ("owner", "guardian"):
        return {"basic", "see", "amounts", "record", "run", "owner"}
    if standing == "child":
        return {"basic", "see"}
    return set()


def _looks_after_book(account, deal) -> bool:
    """The caretaker records only in a book that is in their care too. The owner's personal book never is, nor is it shown to them."""
    keeper = handover.book_caretaker(deal.entity) if deal.entity_id is not None else None
    return keeper is not None and keeper.id == account.id


def can_see(account, deal) -> bool:
    return bool(acts_of(account, deal))


def may_see_amounts(account, deal) -> bool:
    return "amounts" in acts_of(account, deal)


def owner_standing(account, deal) -> str | None:
    """"owner", "guardian" or "child" for a private deal's owner side, else None."""
    return owner_authority(account, deal.owner_person, deal.family_group) if is_private(deal) else None
