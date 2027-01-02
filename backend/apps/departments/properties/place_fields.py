"""The fields private-or-family adds to a property in lists and details (every old field stays), and "moved out".

`ownership_choice`, `owner_name`, `mine`, `request`, `can`, `frozen`: what a screen needs so it shows a button only when the
server would accept it."""

from __future__ import annotations

from django.utils import timezone

from apps.departments.businesses.privacy import owner_authority
from apps.departments.places import handover
from apps.departments.places import requests as pr
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import privacy as pv
from .models import Property


def live_links(prop):
    from apps.departments.households.models import HouseholdProperty

    return HouseholdProperty.objects.filter(property=prop, ended_on__isnull=True).exclude(household__status="archived").select_related("household")


def households_of(prop, acts, account) -> list[dict]:
    """The households living there that this person may end the link for (the owner's side), as [{id, name}]."""
    if "owner" not in acts:
        return []
    return [{"id": str(l.household_id), "name": l.household.name} for l in live_links(prop)]


def can_of(prop, acts, account, frozen) -> list[str]:
    private = pv.is_private(prop)
    approved = prop.review_status == "approved"
    out: list[str] = []
    if "edit" in acts:
        out.append("edit")
    if "owner" in acts and live_links(prop).exists():
        out.append("moved_out")
    if frozen or not approved:
        return out
    if prop.ownership == Property.Ownership.INDIVIDUAL and "owner" in acts:
        out.append("make_family")
    if prop.ownership == Property.Ownership.COLLECTIVE and "owner" in acts and not getattr(account, "is_console_holder", False):  # the console owns nothing
        out.append("make_private")
    if "owner" in acts:
        out.append("delete")
    if "basic" in acts and (not private or "owner" in acts):
        out.append("claim")
    if prop.ownership == Property.Ownership.INDIVIDUAL and owner_authority(account, pv.owner_of(prop), prop.family_group) == "owner":
        out.append("successor")
    return out


def place_fields(prop, acts, account) -> dict:
    owner = pv.owner_of(prop) if pv.is_private(prop) else prop.owner_person
    standing = owner_authority(account, owner, prop.family_group) if pv.is_private(prop) else None
    frozen = handover.frozen_state("property", prop)
    parts_only = "parts" in acts and "view" not in acts  # someone who works in one part isn't told whose it is
    if frozen and parts_only:
        frozen = {**frozen, "caretaker_name": None}
    req = pr.open_for("property", prop.id)
    return {"ownership_choice": pv.choice_of(prop), "owner_name": owner.display_name if owner is not None and not parts_only else "",
            "mine": standing == "owner", "request": pr.brief(req, account) if req is not None else None,
            "can": can_of(prop, acts, account, frozen), "frozen": frozen}


def moved_out(*, account, prop, acts, household_id=None, ended_on=None):
    """The owner's side of "moved out": a household's link to this property ends."""
    from apps.departments.households import services as hh

    if "owner" not in acts:
        raise PermissionDeniedError("Only the owner can mark a household as moved out here.")
    links = list(live_links(prop))
    if household_id:
        links = [l for l in links if str(l.household_id) == str(household_id)]
    if not links:
        raise ValidationPlatformError("No household lives there now.")
    if len(links) > 1:
        raise ValidationPlatformError("Say which household moved out.")
    link = links[0]
    import datetime

    try:
        when = datetime.date.fromisoformat(str(ended_on)) if ended_on else timezone.localdate()
    except ValueError as exc:
        raise ValidationPlatformError("Give the date they moved out.") from exc
    hh.end_property_link(account=account, household=link.household, link=link, ended_on=when, by_owner=True)
    return link
