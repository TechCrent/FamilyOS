"""Household: households' own `my_households` and `presenters.overview`, filtered by the person's household role
exactly as the Household screen is (a limited member sees only their own chores and requests)."""

from __future__ import annotations

from . import Row, respond

AREA = "Households"


SHOWN = 5  # households given in full
SHOWN_EACH = 15  # of each list in a household: the rest is counted, never dropped silently


def _first(items: list, limit: int, label: str, bits: list) -> list:
    """The first `limit` of a list, and a line saying how many more there are."""
    if len(items) > limit:
        bits.append(f"(+{len(items) - limit} more {label} not shown, {len(items)} in all)")
    return items[:limit]


def _text(h, o) -> str:
    bits = [f"{h.name} (your access: {o['level']})"]
    open_occ = [x for x in o["occurrences"] if x["status"] == "open"]
    for x in _first(open_occ, SHOWN_EACH, "chores", bits):
        bits.append(f"chore due {x['due_on']}: {x['name']}")
    routines = [r for r in o["responsibilities"] if r["active"]]
    for r in _first(routines, SHOWN_EACH, "routines", bits):
        bits.append(f"routine {r['name']} ({r['frequency']}), next {r['next_due']}"
                    f"{', assigned to ' + r['assignee'] if r['assignee'] else ''}")
    shopping = [s for s in o["shopping"] if s["status"] in ("requested", "approved")]
    for s in _first(shopping, SHOWN_EACH, "shopping items", bits):
        bits.append(f"shopping: {s['name']} x{s['quantity']} ({s['status']})")
    requests = [r for r in o["requests"] if r["status"] not in ("resolved", "cancelled")]
    for r in _first(requests, 10, "requests", bits):
        bits.append(f"request: {r['description'][:120]} ({r['status']}, {r['urgency']})")
    for m in _first(o["meals"], 7, "meals", bits):
        bits.append(f"meal {m['date']} {m['slot']}: {m['dish']}")
    for v in _first(o["visits"], 5, "visits", bits):
        bits.append(f"visit: {v['guest_name']} arriving {v['arrives_on']}")
    return "\n".join(bits)


def household(ctx, name: str = "") -> str:
    """This person's households: open chores and routines, shopping, meals, requests and expected visits, as their
    household role allows.

    Args:
        name: Words from the household's name. Leave empty for all of this person's households.
    """
    from apps.departments.households.presenters import overview
    from apps.departments.households.services import my_households

    deps = ctx.deps
    found = my_households(account=deps.account, family_group=deps.family_group)
    note = ""
    if name:
        from ..matching import best

        chosen, _close = best(name, [((h, v), [h.name]) for h, v in found])
        found = chosen or found
        if len(chosen) > 1:
            note = f"{len(chosen)} households fit \"{name}\". Ask which one they mean; don't pick."
    rows = []
    for h, view in found[:SHOWN]:
        rows.append(Row(type="Household", id=str(h.id), title=h.name, text=_text(h, overview(h, view, deps.account))))
    if len(found) > SHOWN:
        note = (f"{len(found)} households in all; only the first {SHOWN} are shown: "
                + ", ".join(h.name for h, _v in found[SHOWN:]) + " are not. Ask for one by name.")
    return respond(ctx, tool="household", area=AREA, rows=rows, note=note, empty="This person isn't in any household.")
