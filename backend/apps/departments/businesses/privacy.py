"""Who a private business belongs to and how someone stands to it. No imports of other business code, so any module can ask."""

from __future__ import annotations


def is_private(business) -> bool:
    return business.ownership == "private"


def owner_of(business):
    """The person a private business belongs to, else None."""
    return business.owner_person if is_private(business) else None


def owner_authority(account, owner_person, family_group) -> str | None:
    """How this account stands to a private owner: "owner" (an adult owner), "guardian" (looks after an owner under 18),
    "child" or None. The console is never any of them."""
    from apps.departments.finance.services import is_guardian_of
    from apps.platform.authz.authority import is_minor

    if owner_person is None or account is None or getattr(account, "is_console_holder", False):
        return None
    if getattr(account, "person_id", None) == owner_person.id:
        return "child" if is_minor(owner_person) else "owner"
    if is_minor(owner_person) and is_guardian_of(account, owner_person, family_group):
        return "guardian"
    return None
