"""How to find each kind of place, and what each kind answers for itself. A new kind adds one `Kind`
in its own module and its name to MODULES; test_registry.py fails if a kind is missing an answer.

Unknown kinds are never guessed at: `kind_of` raises, so nothing unknown is ever changed or erased."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from importlib import import_module

from apps.platform.common.exceptions import ValidationPlatformError


@dataclass(frozen=True)
class Kind:
    name: str  # "business"
    label: str  # "business", as shown in a sentence
    source_type: str  # "Business": the record type used in notices, links and visibility
    find: Callable  # (family_group, id, deleted=False) -> the record or None
    is_private: Callable  # (record) -> bool
    owner_person: Callable  # (record) -> Person or None, for a private one
    managers: Callable  # (record) -> accounts who run it
    may_manage: Callable  # (account, record) -> bool
    blockers: Callable  # (record, action) -> list of plain sentences, for "delete" (making it private asks others_in)
    fingerprint: Callable  # (record) -> str
    hide: Callable  # (record, actor, reason) -> dict of what was hidden with it
    unhide: Callable  # (record, actor, cascaded) -> None
    has_history: Callable  # (record) -> bool: real records mean hidden for good, never erased
    set_owner: Callable  # (record, person, actor) -> None, for a private one
    # Optional: () -> [(record, requester_account)] of registrations waiting that have no request yet (daily task opens one each).
    waiting_registrations: Callable | None = None
    # Optional: (record, person) -> plain sentences for what others still have in it, before it can be that person's alone.
    others_in: Callable | None = None


# Modules that call register() when imported. Each belongs to its own department.
MODULES = ("apps.departments.businesses.place", "apps.departments.properties.place", "apps.departments.deals.place")
_KINDS: dict[str, Kind] = {}


def register(kind: Kind) -> None:
    _KINDS[kind.name] = kind


def load() -> None:
    for path in MODULES:
        import_module(path)


def kinds() -> dict[str, Kind]:
    return dict(_KINDS)


def kind_of(name: str) -> Kind:
    found = _KINDS.get(name or "")
    if found is None:
        raise ValidationPlatformError("That can't be asked for here.")
    return found


def get(family_group, name: str, target_id, deleted=False):
    return kind_of(name).find(family_group, target_id, deleted=deleted)
