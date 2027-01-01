"""The fields private-or-family adds to a business in lists and details (every old field stays).

`ownership_choice`, `owner_name`, `mine`, `request`, `can`, `frozen`: what a screen needs so it shows a button only when the
server would accept it."""

from __future__ import annotations

from apps.departments.places import handover
from apps.departments.places import requests as pr

from .privacy import is_private, owner_authority


def request_of(business, account) -> dict | None:
    """The request still open about this business that this person may see, or None."""
    req = pr.open_for("business", business.id)
    return pr.brief(req, account) if req is not None else None


def can_of(business, acts, account, frozen) -> list[str]:
    private = is_private(business)
    approved = business.review_status == "approved"
    manage = "manage" in acts
    console = getattr(account, "is_console_holder", False)
    out: list[str] = []
    if "edit:registry" in acts:
        out.append("edit")
    if not frozen and approved:
        if business.ownership == "" and manage:
            out += ["choose_family"] if console else ["choose_private", "choose_family"]
        if private and "owner" in acts:
            out.append("make_family")
        if not private and business.ownership == "family" and manage and not console:  # the console owns nothing
            out.append("make_private")
        if "owner" in acts if private else manage:
            out.append("delete")
        if "basic" in acts and (not private or manage):
            out.append("claim")
        if private and owner_authority(account, business.owner_person, business.family_group) == "owner":
            out.append("successor")
    return out


def place_fields(business, acts, account) -> dict:
    owner = business.owner_person
    standing = owner_authority(account, owner, business.family_group) if is_private(business) else None
    frozen = handover.frozen_state("business", business)
    return {"ownership_choice": business.ownership or "", # A family one has nobody as its owner; whoever set it up only runs it.
            "owner_name": owner.display_name if owner is not None and is_private(business) else "",
            "mine": standing == "owner", "request": request_of(business, account), "can": can_of(business, acts, account, frozen),
            "frozen": frozen}
