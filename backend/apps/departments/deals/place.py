"""What a deal answers for itself when it is asked about (places/registry.py): deleting, bringing back, handing over, and the
move between private and family all work for deals as they do for a business. Blockers: money still in it."""

from __future__ import annotations

import hashlib
import uuid

from django.utils import timezone

from apps.departments.finance.place_ownership import own_book
from apps.departments.places.registry import Kind, register
from apps.departments.places.successors import register_lister

from . import access, services
from .access import is_private, owner_of  # noqa: F401
from .models import Deal, DealMove

DELETED = "place_deleted"  # archive_reason of a deal hidden by a delete (so a restore finds exactly those)


def find(family_group, target_id, deleted=False):
    try:
        uuid.UUID(str(target_id))
    except (ValueError, TypeError):
        return None
    qs = Deal.objects.filter(family_group=family_group, id=target_id).select_related("owner_person", "entity", "account", "investment")
    return qs.filter(is_archived=True, archive_reason=DELETED).first() if deleted else qs.filter(is_archived=False).first()


def managers(deal) -> list:
    return services.runners(deal)


def may_manage(account, deal) -> bool:
    return bool({"run", "owner"} & access.acts_of(account, deal))


def others_in(deal, person) -> list[str]:
    """What other people still have in it, that must be settled before it can be `person`'s alone: its partners, and a book
    that is not theirs alone."""
    pid = person.id if person is not None else None
    held = [p for p in deal.partners.filter(ours=False) if p.person_id is None or p.person_id != pid]
    out = [f"{len(held)} other {'person is a partner' if len(held) == 1 else 'people are partners'} in it. Settle that first."] if held else []
    if deal.entity_id is not None and deal.moves.exclude(status__in=(DealMove.Status.DECLINED, DealMove.Status.WITHDRAWN)).exists() \
            and deal.entity.owner_person_id != pid:
        out.append("Its money is in a family book. Undo it, then put it in your own book, first.")
    return out


def blockers(deal, action) -> list[str]:
    return services.blockers(deal, action)


def fingerprint(deal) -> str:
    raw = "|".join(str(x) for x in (deal.name, deal.ownership, deal.owner_person_id, deal.status, (deal.closing or {}).get("moves")))
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def hide(deal, actor, reason) -> dict:
    cascaded = {"status": deal.status}
    deal.is_archived, deal.archived_at, deal.archive_reason = True, timezone.now(), DELETED
    deal.save(update_fields=["is_archived", "archived_at", "archive_reason", "updated_at"])
    services.audit(deal, "deleted", f"Deal deleted: {deal.name}", actor)
    services.index(deal)
    return cascaded


def unhide(deal, actor, cascaded) -> None:
    deal.is_archived, deal.archived_at, deal.archive_reason = False, None, ""
    wants = deal.owner_person_id if is_private(deal) else None
    if deal.entity_id is not None and deal.entity.owner_person_id != wants and not deal.moves.filter(status=DealMove.Status.RECORDED).exists():
        deal.entity = deal.account = None  # the book changed hands while it was deleted: choose one again
    deal.save(update_fields=["is_archived", "archived_at", "archive_reason", "entity", "account", "updated_at"])
    services.audit(deal, "restored", f"Deal restored: {deal.name}", actor)
    services.index(deal)


def has_history(deal) -> bool:
    """Real records mean it is hidden for good and never erased."""
    from apps.departments.places.history import has_records

    return bool(deal.investment_id or deal.business_id or has_records(deal, ignore=("DealPartner",)))


def take_our_side(deal, person) -> None:
    """Our side is `person`'s now. If they were a partner too, what they put in and are owed stays on their own line, beside the side they
    took over; a line no money ever touched goes."""
    row = deal.partners.filter(ours=False, person=person).first()
    if row is not None and not row.moves.exists():
        row.delete()
    ours = deal.partners.filter(ours=True).first()
    if ours is not None:
        ours.person, ours.name = person, ""
        ours.save(update_fields=["person", "name", "updated_at"])


def set_owner(deal, person, actor) -> None:
    """A private deal changes hands: the new owner runs it."""
    acc = getattr(person, "account", None)
    if acc is None:
        return
    before = deal.owner_person
    if deal.status == Deal.Status.CLOSING and not closing.settled(deal):
        closing.call_off(deal, actor)  # the new owner looks at the figures for themselves
    deal.owner_person, deal.run_by = person, acc
    if deal.entity_id is not None and deal.entity.owner_person_id != person.id and own_book(deal) is None:  # that book stays its owner's: see moves.bring_over
        deal.moves.filter(status=DealMove.Status.WAITING).update(status=DealMove.Status.WITHDRAWN)
        deal.entity = deal.account = None
    deal.save(update_fields=["owner_person", "run_by", "entity", "account", "updated_at"])
    take_our_side(deal, person)
    services.audit(deal, "owner_changed", f"{getattr(before, 'display_name', '')} -> {person.display_name}", actor)


register(Kind(name="deal", label="deal", source_type="Deal", find=find, is_private=is_private, owner_person=owner_of, managers=managers,
              may_manage=may_manage, blockers=blockers, fingerprint=fingerprint, hide=hide, unhide=unhide, has_history=has_history,
              set_owner=set_owner, others_in=others_in))


def _private_deals_of(family_group, person) -> list:
    return list(Deal.objects.filter(family_group=family_group, owner_person=person, ownership="private", is_archived=False).select_related("entity"))


register_lister("deal", _private_deals_of)


# Answering the requests about a deal: closing it (closing.py), and making it family or private (places_flow.py).
from . import closing, places_flow  # noqa: E402,F401
