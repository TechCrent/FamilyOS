"""Who can see this.

Sensitive records (documents, finance books, vaults) show their owners and managers exactly who can see them,
and why. The owning department answers, using the same rules that decide access everywhere else, so the list
can't drift from what really happens. A department registers one rule per record type:

    @register_audience("Document")
    def document_audience(*, account, family_group, object_id) -> list[tuple[UserAccount, str]]:
        ...  # raise PermissionDeniedError if `account` may not ask; return (person, reason) pairs

Asking about a record you may not manage gets the same "not found" as a record that doesn't exist.
"""

from __future__ import annotations

from collections.abc import Callable

from apps.platform.common.exceptions import PermissionDeniedError

Rule = Callable[..., list]

_RULES: dict[str, Rule] = {}


def register_audience(*object_types: str):
    def decorator(fn: Rule) -> Rule:
        for object_type in object_types:
            _RULES[object_type.strip().lower()] = fn
        return fn

    return decorator


def family_accounts(family_group) -> list:
    """Every account that may hold access in this family: active members' accounts and the console
    (a virtual member, ADR 0003). Circle people are left out: they never reach these records."""
    from apps.platform.identity.models import UserAccount

    from apps.departments.families.models import FamilyMembership

    people = FamilyMembership.objects.filter(
        family_group=family_group, status=FamilyMembership.MembershipStatus.ACTIVE, is_archived=False
    ).values_list("person_id", flat=True)
    members = UserAccount.objects.filter(person_id__in=people, is_active=True).select_related("person")
    console = UserAccount.objects.filter(is_console_holder=True, is_active=True).select_related("person")
    return list({a.id: a for a in [*members, *console]}.values())


def accounts_with_permission(family_group, *codes, exclude=()) -> list:
    """Everyone who may act with any of these permissions now: members through live roles and grants, and the console.
    Leaves out children, anyone in `exclude`, and the same person under their other account (the console and its holder).
    Use it to decide whom to ask or tell; never look roles up directly, which misses the console and keeps ended roles."""
    from apps.surfaces.console import same_human

    from .authority import is_minor
    from .services import has_permission

    skip = [x for x in exclude if x is not None]
    return [a for a in family_accounts(family_group)
            if not any(same_human(a, x) for x in skip)
            and (getattr(a, "is_console_holder", False) or not is_minor(a.person))
            and any(has_permission(account=a, family_group=family_group, permission_code=c) for c in codes)]


def display_name(account) -> str:
    from apps.surfaces.console import actor_label

    if getattr(account, "is_console_holder", False):
        return actor_label(account) or "Family console"
    person = getattr(account, "person", None)
    return getattr(person, "preferred_name", "") or getattr(person, "legal_name", "") or account.username


def who_can_see(*, account, family_group, object_type: str, object_id) -> list[dict]:
    rule = _RULES.get((object_type or "").strip().lower())
    if rule is None:
        raise PermissionDeniedError("Not found.")
    try:
        rows = rule(account=account, family_group=family_group, object_id=str(object_id))
    except PermissionDeniedError as exc:
        # Missing, unseen or not yours to manage: one answer for all, so nothing is learned.
        raise PermissionDeniedError("Not found.") from exc
    return sorted(_one_row_per_person(account, rows), key=lambda r: (not r["you"], r["name"].lower()))


def _one_row_per_person(viewer, rows) -> list[dict]:
    """One entry per real person, so the count is right. The console account and the family member who holds the
    office are the same person: they share one row, named after the person, listing both of their roles."""
    from apps.surfaces.console import human_of, same_human

    groups: dict = {}
    for a, reason in rows:
        human = human_of(a)
        key = ("person", human.id) if human is not None else ("account", a.id)
        groups.setdefault(key, []).append((a, reason))
    out = []
    for members in groups.values():
        # Name the row after the person's own family account; the console office is a role they hold.
        members.sort(key=lambda m: bool(getattr(m[0], "is_console_holder", False)))
        lead, lead_reason = members[0]
        reasons = [lead_reason]
        for a, reason in members[1:]:
            role = f"also as {display_name(a).split(' (')[0].lower()}: {reason}" \
                if getattr(a, "is_console_holder", False) else reason
            if role not in reasons:
                reasons.append(role)
        out.append({
            "username": lead.username, "name": display_name(lead), "reason": "; ".join(reasons),
            "you": any(same_human(a, viewer) for a, _ in members),
            "accounts": len(members),
        })
    return out
