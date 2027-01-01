"""Who may review a registration or a claim, and who must be told (businesses and properties share this).

One person, one voice: the console and its steward's own account count as one person (same_human), so nobody decides
their own submission by switching accounts. People to ask are found with accounts_with_permission, which includes the
console and leaves out ended roles and children.

When everyone who could review is the submitter themselves (for example the steward registered through the console and
only the console holds the review role), any other adult member may review that one record. When there is no other adult
at all, the console may review it, and the record says that no one else was available.
"""

from __future__ import annotations

ROLES, ADULT, CONSOLE_ALONE = "roles", "adult", "console_alone"
NO_ONE_ELSE = "No one else was available to review this, so the family console did."


def _human_id(account):
    from apps.surfaces.console import human_of

    h = human_of(account)
    return h.id if h is not None else None


def is_party(account, *, accounts=(), persons=()) -> bool:
    """True when `account` is the same human as any of these accounts, or as any of these people."""
    from apps.surfaces.console import same_human

    mine = _human_id(account)
    if any(x is not None and same_human(account, x) for x in accounts):
        return True
    return mine is not None and any(p is not None and p.id == mine for p in persons)


def for_private(accounts) -> list:
    """Who may be told of something private its owner wants to share. The console only when nobody else can answer."""
    members = [a for a in accounts if not getattr(a, "is_console_holder", False)]
    return one_per_person(members or accounts)


def one_per_person(accounts) -> list:
    """One account per real person (their own phone account over the console), for one notice each."""
    out: dict = {}
    for a in accounts:
        if a is None:
            continue
        key = _human_id(a) or a.id
        if key not in out or getattr(out[key], "is_console_holder", False):
            out[key] = a
    return list(out.values())


def other_adults(family_group, *, accounts=(), persons=()) -> list:
    from apps.platform.authz.audience import family_accounts
    from apps.platform.authz.authority import is_minor

    return [a for a in family_accounts(family_group)
            if not getattr(a, "is_console_holder", False) and not is_minor(a.person)
            and not is_party(a, accounts=accounts, persons=persons)]


def reviewers(family_group, codes, *, accounts=(), persons=(), allow_adult=True) -> tuple[list, str]:
    """(accounts that may review now, how they qualify). Never includes the same human as the submitter or holders."""
    from apps.platform.authz.audience import accounts_with_permission

    held = [a for a in accounts_with_permission(family_group, *codes) if not is_party(a, accounts=accounts, persons=persons)]
    if held:
        return held, ROLES
    if not allow_adult:
        return [], ROLES
    adults = other_adults(family_group, accounts=accounts, persons=persons)
    if adults:
        return adults, ADULT
    consoles = [a for a in accounts_with_permission(family_group, *codes) if getattr(a, "is_console_holder", False)]
    return consoles, CONSOLE_ALONE


def may_review(account, family_group, codes, *, accounts=(), persons=(), allow_adult=True) -> tuple[bool, str]:
    people, mode = reviewers(family_group, codes, accounts=accounts, persons=persons, allow_adult=allow_adult)
    return any(a.id == account.id for a in people), mode


def holders_to_tell(family_group, codes, *, accounts=(), persons=()) -> list:
    """Everyone with the review permission now, except the same human as the submitter or holders; one per person."""
    from apps.platform.authz.audience import accounts_with_permission

    return one_per_person(a for a in accounts_with_permission(family_group, *codes)
                          if not is_party(a, accounts=accounts, persons=persons))
