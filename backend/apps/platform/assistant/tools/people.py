"""Find a person on the family list by the name someone says: nicknames, voice spellings, word order, partial names
and usernames (matching.py). When two fit equally, both come back and the answer must ask which one."""

from __future__ import annotations

from . import Row, respond

AREA = "Family"


def family_members(account, family_group) -> list[tuple[object, list[str], object]]:
    """(person, every name they go by, their membership) for each person on the family list this person may see."""
    from apps.departments.families import services as families
    from apps.platform.common.exceptions import PermissionDeniedError
    from apps.platform.identity.models import Person, UserAccount

    try:
        families.require_member(account, family_group)
    except PermissionDeniedError:
        return []
    people = Person.objects.filter(id__in=families.family_person_ids(family_group), is_archived=False).prefetch_related(
        "name_variations")
    usernames = dict(UserAccount.objects.filter(person__in=people).values_list("person_id", "username"))
    out = []
    for p in people:
        try:
            seen = families.visible_person(account, family_group, p.id)
        except PermissionDeniedError:
            continue
        names = [seen.display_name, seen.legal_name, seen.preferred_name, usernames.get(seen.id, "")]
        names += [v.name for v in seen.name_variations.all()]
        out.append((seen, [n for n in names if n], families.membership_of(family_group, seen)))
    return out


def branch_of(family_group, account) -> str:
    """The family branch of whoever an account belongs to; empty when none."""
    from apps.departments.families import services as families

    person = getattr(account, "person", None)
    m = families.membership_of(family_group, person) if person is not None else None
    return m.branch.name if m is not None and m.branch_id else ""


def find_person(ctx, name: str) -> str:
    """Look a family member up by name, as it's said: first name, nickname, username, either word order, or part of the
    name. If several fit equally, all are returned: ask the person which one.

    Args:
        name: What was said, e.g. "Kofi", "Boateng Kofi", "Coffee".
    """
    from ..matching import best

    deps = ctx.deps
    found = family_members(deps.account, deps.family_group)
    chosen, close = best(name, [((p, m), names) for p, names, m in found])
    rows = []
    for p, m in chosen + [c for c in close if c not in chosen]:
        bits = [p.legal_name if p.legal_name == p.display_name else f"{p.display_name} ({p.legal_name})"]
        if m is not None:
            if m.branch_id:
                bits.append(f"branch {m.branch.name}")
            if m.family_role:
                bits.append(m.family_role)
            if m.status != "active":
                bits.append(m.get_status_display().lower())
        rows.append(Row(type="Person", id=str(p.id), title=p.display_name, text=" | ".join(bits)))
    note = ""
    if len(chosen) > 1:
        note = f"{len(chosen)} people fit \"{name}\" equally well. Don't pick one: ask which one they mean."
    elif close:
        note = ("The first one fits best; the others are spelled differently but sound alike. "
                "Use the first one, unless they seem unsure of the name.")
    return respond(ctx, tool="find_person", area=AREA, rows=rows, note=note,
                   empty="Nobody on the family list this person can see goes by that name.")
