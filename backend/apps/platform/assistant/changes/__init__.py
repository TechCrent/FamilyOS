"""What FamilyAI may prepare on the app's own pages: every tab apart from the very sensitive
ones (ADR 0004 A17).

Each entry is one change someone can already make by hand, sent to the same address their click uses, in their own
session, after they confirm the card (actions/change.py). So the page's own checks decide who may do it, and nothing
here has rules of its own beyond asking for the details.

Never listed, for anyone (ADR 0004 A6, A17): the vault; welfare and emergencies; deciding or voting on anything;
roles, permissions, who may see or approve money, appointments and ownership shares; accounts, devices, sign-in and
Family Circle's people; FamilyAI's own settings; reported deaths and children's money; the system's own pages.
Money and putting a record away are `sensitive`: the card also asks for the password. A test keeps this list honest."""

from __future__ import annotations

from . import assets, family, home
from .followups import FOLLOWUPS
from .types import LISTS, PARTS, WHOSE, Change, F

__all__ = ["AREAS", "CHANGES", "LISTS", "PARTS", "SEVERAL", "WHOSE", "Change", "F", "choices", "explain"]

CHANGES: dict[str, Change] = {**family.CHANGES, **home.CHANGES, **assets.CHANGES, **FOLLOWUPS}
AREAS = tuple(dict.fromkeys(c.area for c in CHANGES.values()))
# Changes that make sense for several people or things at once (make_changes): one card, one Confirm, all or none.
SEVERAL = frozenset({"add_occupant", "add_household_member", "add_family_member", "add_contact", "add_shopping_item"})


def choices(f: F) -> dict[str, str]:
    """{value: how the card says it}."""
    if isinstance(f.choices, str):
        from django.apps import apps

        label, model, name = f.choices.split(".")
        pairs = {str(v): str(text) for v, text in apps.get_model(label, model)._meta.get_field(name).choices}
    else:
        pairs = {v: v.replace("_", " ").capitalize() for v in f.choices}
    return {v: text for v, text in pairs.items() if v not in f.without}


_HOW = {"number": "a whole number", "numbers": "whole numbers, separated by commas", "budget": "category: amount; category: amount",
        "date": "YYYY-MM-DD", "moment": "YYYY-MM-DDTHH:MM", "money": "a number", "decimal": "a number", "yes": "yes or no", "person": "a name",
        "account": "a member's name", "accounts": "names, separated by commas", "people": "names, separated by commas",
        "words": "items, separated by semicolons", "fund_account": "one of the fund's accounts, by name",
        "fund_category": "one of the fund's categories, by name"}


def explain(area: str, console: bool = False) -> str:
    """One area's changes and what each needs, for the AI."""
    lines = []
    for code, c in CHANGES.items():
        if c.area != area or (console and c.mine):
            continue
        parts = []
        for f in c.fields:
            how = "|".join(choices(f)) if f.kind == "choice" else "a name" if f.kind in LISTS else _HOW.get(f.kind, "")
            parts.append(f"{f.name}{'*' if f.required else ''}" + (f" ({how})" if how else ""))
        about = f" [part: which {PARTS[c.part].what} in it]" if c.part else ""
        about = f" [record: {'a person' if c.on == 'person' else 'which ' + LISTS[c.on].what}]{about}" if c.on else ""
        lines.append(f"{code}{about}: {', '.join(parts)}")
    return "\n".join(lines)
