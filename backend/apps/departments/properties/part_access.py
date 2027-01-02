"""What someone may do in part of a property (a building, a floor, a room) when they were not given all of it.

A right to a part covers everything inside it, and nothing else: whole-property money, papers and claims stay hidden. It comes
from access given for chosen parts, or from a business that operates the part (registered in SOURCES)."""

from __future__ import annotations

from collections.abc import Callable

# What can be given for a part. Money and papers belong to the whole property.
PART_ACTIONS = frozenset({"view", "edit", "tenants", "maintenance", "inspections"})

# (account, prop) -> [(component id or None for the whole property, set of actions)]
SOURCES: list[Callable] = []


def source(fn):
    SOURCES.append(fn)
    return fn


def children_of(prop) -> dict:
    """{parent id or None: [component]} of the parts still in use."""
    out: dict = {}
    for c in prop.components.filter(is_archived=False):
        out.setdefault(c.parent_id, []).append(c)
    return out


def with_inside(children: dict, ids) -> set[str]:
    """These parts and everything inside them, as text ids."""
    seen, todo = set(), [str(i) for i in ids]
    by_text = {str(k): v for k, v in children.items() if k is not None}
    while todo:
        i = todo.pop()
        if i not in seen:
            seen.add(i)
            todo += [str(c.id) for c in by_text.get(i, [])]
    return seen


def part_rights(account, prop, *, given_only=False) -> dict[str, set[str]]:
    """{component id: what this person may do there}. Empty for someone with no access to a part. `given_only` leaves out what comes from a
    business that runs the part: what the owner's side plans and spends is not the business's to see or change."""
    from . import privacy as pv
    from .services import _who, active_grants

    given = [(g.component_ids, set(g.actions) & PART_ACTIONS) for g in active_grants(prop, account) if g.component_ids]
    given += [([part], set(acts)) for fn in (() if given_only else SOURCES) for part, acts in fn(account, prop) if part]
    if not given or not _who(account, prop.family_group)["member"]:
        return {}
    children = children_of(prop)
    live = {str(c.id) for rows in children.values() for c in rows}
    looking_only = pv.is_private(prop) and _on_hold(account, prop)
    out: dict[str, set[str]] = {}
    for ids, acts in given:
        for i in with_inside(children, [x for x in ids if str(x) in live]):
            out.setdefault(i, set()).update({"view"}, () if looking_only else acts)
    return out


def _on_hold(account, prop) -> bool:
    from apps.departments.places import handover

    return handover.hold_of("property", prop, account) == "hold"


def rights_on(account, prop, part) -> set[str]:
    """What this person may do in one part because of access to that part (not what they may do in the whole property)."""
    return part_rights(account, prop).get(str(part), set()) if part else set()


def people_with(prop, action, part) -> list:
    """Accounts given this action for this part, or for something it is inside."""
    from .services import active_grants

    if not part:
        return []
    from apps.platform.authz.services import has_active_membership

    children = children_of(prop)
    return [g.grantee for g in active_grants(prop).select_related("grantee__person")
            if has_active_membership(person=g.grantee.person, family_group=prop.family_group) and g.component_ids and action in g.actions and str(part) in with_inside(children, g.component_ids)]
