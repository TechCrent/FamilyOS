"""Household: households' own `my_households` and `presenters.overview`, filtered by the person's household role
exactly as the Household screen is (a limited member sees only their own chores and requests)."""

from __future__ import annotations

from . import Row, respond

AREA = "Households"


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
    if name:
        words = [w for w in name.lower().split() if len(w) > 2] or [name.lower()]
        found = [(h, v) for h, v in found if any(w in h.name.lower() for w in words)] or found
    rows = []
    for h, view in found[:5]:
        o = overview(h, view, deps.account)
        bits = [f"{h.name} (your access: {o['level']})"]
        open_occ = [x for x in o["occurrences"] if x["status"] == "open"]
        for x in open_occ[:15]:
            bits.append(f"chore due {x['due_on']}: {x['name']}")
        for r in o["responsibilities"][:15]:
            if r["active"]:
                bits.append(f"routine {r['name']} ({r['frequency']}), next {r['next_due']}"
                            f"{', assigned to ' + r['assignee'] if r['assignee'] else ''}")
        for s in o["shopping"][:15]:
            if s["status"] in ("requested", "approved"):
                bits.append(f"shopping: {s['name']} x{s['quantity']} ({s['status']})")
        for r in o["requests"][:10]:
            if r["status"] not in ("resolved", "cancelled"):
                bits.append(f"request: {r['description'][:120]} ({r['status']}, {r['urgency']})")
        for m in o["meals"][:7]:
            bits.append(f"meal {m['date']} {m['slot']}: {m['dish']}")
        for v in o["visits"][:5]:
            bits.append(f"visit: {v['guest_name']} arriving {v['arrives_on']}")
        rows.append(Row(type="Household", id=str(h.id), title=h.name, text="\n".join(bits)))
    return respond(ctx, tool="household", area=AREA, rows=rows, empty="This person isn't in any household.")
