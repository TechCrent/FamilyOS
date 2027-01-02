"""The upkeep limit of a property: how much a manager may approve alone, and where a new building project's own limit starts.

On a family property raising it needs a yes from one other adult (a place request of kind "upkeep_limit"), like raising a building project's
limit, or raising this one first would be a way round it. Lowering it is free and drops a raise still waiting. On a private property the
owner, or whoever looks after it for them, decides alone."""

from __future__ import annotations

from decimal import Decimal

from apps.departments.places import people
from apps.departments.places import requests as pr
from apps.departments.places.models import PlaceRequest
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.text import money_text

from .access import _event, _notify, actions_for
from .models import Property

KIND, TARGET = "upkeep_limit", "property_upkeep"


def waiting(prop) -> PlaceRequest | None:
    return PlaceRequest.objects.filter(target_type=TARGET, target_id=prop.id, kind=KIND, status__in=pr.OPEN).first()


def _approvers(prop, asker) -> list:
    from .building import limit_approvers

    return limit_approvers(prop, asker)


def change(account, prop, new: Decimal) -> PlaceRequest | None:
    """Inside a transaction. Sets `prop.maintenance_limit` (the caller saves it), or returns the request a raise has to wait for."""
    first = waiting(prop)
    if first is not None:
        pr._locked(first.id, first.family_group)  # the request before the property, as when it is answered
    now = Property.objects.select_for_update(of=("self",)).get(pk=prop.pk).maintenance_limit
    prop.maintenance_limit = now  # another person may have changed it since this one opened the form
    if new == now:
        return None
    if new < now:
        first = waiting(prop)
        if first is not None:
            pr.finish(first, PlaceRequest.Status.WITHDRAWN, "withdraw", "The limit was lowered instead.")
        prop.maintenance_limit = new
        return None
    first = waiting(prop)
    if first is not None:
        if Decimal((first.details or {}).get("limit") or 0) == new:
            return first  # already asked
        pr.finish(first, PlaceRequest.Status.WITHDRAWN, "withdraw", "A different limit was asked for instead.")
    approvers = _approvers(prop, account)
    if not approvers:  # their own, or nobody else in the family could answer
        prop.maintenance_limit = new
        return None
    summary = (f"{prop.name}: the upkeep limit would go from {money_text(prop.currency, now)} to {money_text(prop.currency, new)}. "
               "Repairs up to the limit need no second yes, and new building projects start with it.")
    return pr.open_request(actor=account, family_group=prop.family_group, kind=KIND, target_type=TARGET, record_id=prop.id, name=prop.name,
                           approvers=approvers, title=f"Raise the upkeep limit: {prop.name}"[:255], summary=summary,
                           details={"limit": str(new), "was": str(now)}, need="any")


@pr.approvers_for(KIND, TARGET)
def _who_answers(request) -> list:
    prop = Property.objects.filter(id=request.target_id).first()
    return _approvers(prop, request.requester) if prop is not None and request.requester is not None else []


@pr.handles(KIND, TARGET)
def _answered(request, outcome, decided_by, note) -> None:
    if outcome != "approve":
        return
    prop = Property.objects.select_for_update(of=("self",)).filter(id=request.target_id, is_archived=False).first()
    if prop is None:
        raise ValidationPlatformError("That property is gone.")
    if decided_by is None or people.same(decided_by, request.requester):
        raise PermissionDeniedError("The person who asked can't also say yes.")
    from .building import raise_still_ok

    raise_still_ok(prop)
    if request.requester is None or "owner" not in actions_for(request.requester, prop):
        raise ValidationPlatformError("The person who asked can't change this property's limit any more.")
    prop.maintenance_limit = Decimal((request.details or {}).get("limit"))
    prop.save(update_fields=["maintenance_limit", "updated_at"])
    _event(prop, decided_by, "limit_raised", "agreed by another adult")
    _notify([request.requester], prop, f"The upkeep limit of {prop.name} was raised")


def family_note(prop) -> str:
    """For the request to make a private property a family one: its limit was its owner's own choice until now."""
    return f"\nIts upkeep limit is {money_text(prop.currency, prop.maintenance_limit)}: repairs up to that need no second yes."


def call_off(prop, why: str) -> None:
    """The property goes private: a raise asked of the family is called off."""
    for req in PlaceRequest.objects.filter(target_type=TARGET, target_id=prop.id, kind=KIND, status__in=pr.OPEN):
        pr.finish(req, PlaceRequest.Status.WITHDRAWN, "withdraw", why)
