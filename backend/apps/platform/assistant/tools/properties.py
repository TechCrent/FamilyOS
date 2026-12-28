"""Property details: properties' own `visible_properties` and `presenters.detail`, the same view of a property the
Properties screen gives this person (someone with basic access sees only the basics)."""

from __future__ import annotations

from . import Row, respond

AREA = "Properties"


SHOWN_IN_FULL = 8


def _match(found, name: str):
    """The properties that fit the name best (all of them when no name is given); more than one means ask which."""
    from ..matching import best

    if not (name or "").strip():
        return found
    chosen, _close = best(name, [((p, a), [p.name, p.city, p.public_id]) for p, a in found])
    return chosen


def property_details(ctx, name: str = "") -> str:
    """Properties this person can see, with what they may see of each: type, status, location, who manages or
    looks after it, maintenance and schedules (amounts only for those allowed).

    Args:
        name: Words from the property's name or town, e.g. "Beach house". Leave empty to list all.
    """
    from apps.departments.properties.presenters import detail
    from apps.departments.properties.services import visible_properties

    deps = ctx.deps
    found = _match(visible_properties(account=deps.account, family_group=deps.family_group), name)
    rows = []
    for prop, acts in found[:SHOWN_IN_FULL] if name else found:
        if not name:
            rows.append(Row(type="Property", id=str(prop.id), title=prop.name,
                            text=f"{prop.name} | {prop.get_property_type_display()} | {prop.get_status_display()} | {prop.city}"))
            continue
        d = detail(prop, acts, deps.account)
        bits = [f"{d['name']} | {prop.get_property_type_display()} | {d['status_label']} | {d.get('city') or ''}"]
        if d.get("owner"):
            bits.append(f"owner: {d['owner']}")
        if d.get("address_line"):
            bits.append(f"address: {d['address_line']}, {d.get('locality') or ''}")
        if d.get("condition"):
            bits.append(f"condition: {d['condition']}")
        for g in d.get("grants") or []:
            if not g["revoked"]:
                bits.append(f"access for {g['grantee']}: {', '.join(g['actions'])} ({g['purpose']})")
        for s in d.get("schedules") or []:
            bits.append(f"schedule {s['name']}: next {s['next_due']}{' (overdue)' if s['overdue'] else ''}"
                        f"{', responsible ' + s['responsible'] if s['responsible'] else ''}")
        for m in (d.get("maintenance") or [])[:10]:
            line = f"maintenance {m['reference']}: {m['category_label']}, {m['status_label']}, {m['description'][:120]}"
            if m.get("manager"):
                line += f", managed by {m['manager']}"
            if m.get("actual_cost") or m.get("estimated_cost"):
                line += f", cost {m.get('actual_cost') or m.get('estimated_cost')} {m.get('currency') or ''}"
            bits.append(line)
        for o in d.get("occupancies") or []:
            bits.append(f"occupant: {o['occupant']} ({o['category_label']})")
        rows.append(Row(type="Property", id=str(prop.id), title=prop.name, text="\n".join(bits)))
    note = ""
    if name and len(found) > 1:
        note = (f"{len(found)} properties fit \"{name}\": " + ", ".join(p.name for p, _a in found[:SHOWN_IN_FULL + 4])
                + ". If they asked about one property, ask which one they mean; don't pick.")
    return respond(ctx, tool="property_details", area=AREA, rows=rows, note=note,
                   empty="No property this person can see matches that." if name else "This person can't see any properties.")
