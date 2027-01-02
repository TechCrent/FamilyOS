"""Requests about a deal that places/requests.py carries: making it a family deal, making it private. (Closing is in closing.py;
deleting is the same for every kind, in places/lifecycle.py.)"""

from __future__ import annotations

from apps.departments.businesses.places_flow import _owner_person_for
from apps.departments.finance import place_ownership  # noqa: F401
from apps.departments.places import people
from apps.departments.places import requests as pr
from apps.platform.common.exceptions import ValidationPlatformError

from . import services
from .models import Deal, DealMove
from .place import others_in, take_our_side


def _deal(request):
    return Deal.objects.filter(id=request.target_id, family_group=request.family_group, is_archived=False).select_related("entity", "owner_person").first()


@pr.approvers_for("to_family", "deal")
def to_family_approvers(request) -> list:
    """Another adult, or failing that the console: nobody answers their own request, and one person counts once."""
    if _deal(request) is None or request.requester is None:
        return []
    adults = [a for a in people.adults_of(request.family_group) if not people.same(a, request.requester)]
    console = people.console_account()
    if adults:
        return adults
    return [console] if console is not None and not people.same(console, request.requester) else []


@pr.approvers_for("to_private", "deal")
def to_private_approvers(request) -> list:
    return people.current_delete_approvers(request)  # asked like a deletion


@pr.handles("to_family", "deal")
def _to_family(request, outcome, decided_by, note):
    if outcome != "approve":
        return
    deal = _deal(request)
    if deal is None or deal.ownership == "family":
        raise ValidationPlatformError("It is a family one already.")
    if deal.entity_id is not None and deal.entity.owner_person_id is not None:
        if deal.moves.exclude(status__in=(DealMove.Status.DECLINED, DealMove.Status.WITHDRAWN)).exists():
            raise ValidationPlatformError("Its money is in your own book. A family deal uses a family book: undo its money first.")
        deal.entity = deal.account = None
    ours = deal.partners.filter(ours=True).first()
    if ours is not None:
        ours.person, ours.name = None, "The family"
        ours.save(update_fields=["person", "name", "updated_at"])
    deal.ownership, deal.owner_person = "family", None
    deal.save(update_fields=["ownership", "owner_person", "entity", "account", "updated_at"])
    services.audit(deal, "made_family", "Now a family deal.", decided_by)


@pr.handles("to_private", "deal")
def _to_private(request, outcome, decided_by, note):
    if outcome != "approve":
        return
    deal = _deal(request)
    if deal is None or deal.ownership == "private":
        raise ValidationPlatformError("It is already private.")
    owner = _owner_person_for(request, deal)
    stop = others_in(deal, owner)
    if stop:
        raise ValidationPlatformError(" ".join(stop))
    if deal.entity_id is not None and deal.entity.owner_person_id != owner.id:
        deal.entity = deal.account = None  # no money moved (checked above): it picks its owner's book
    take_our_side(deal, owner)
    deal.ownership, deal.owner_person, deal.run_by = "private", owner, owner.account
    deal.save(update_fields=["ownership", "owner_person", "run_by", "entity", "account", "updated_at"])
    services.audit(deal, "made_private", "Now a private deal.", decided_by)
