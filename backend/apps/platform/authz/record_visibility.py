"""Per-record visibility (ADR 0001).

Combined surfaces, activity, search, notifications, dashboards, must not
decide for themselves whether a user may see a particular record. They ask
here. Each owning department registers one rule per record type it owns, in
that app's `visibility.py`, loaded from its AppConfig.ready().

Rules are bulk: given an account, a family group and a list of record ids,
return the subset of ids the account may see. A record type with no rule is
treated as not visible (fail closed), and nobody sees anything in a family
group they are not an active member of.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

Rule = Callable[..., Iterable[str]]

_RULES: dict[str, Rule] = {}


def _key(object_type: str) -> str:
    return (object_type or "").strip().lower()


def register(*object_types: str):
    """Decorator: register a department's visibility rule for one or more
    record type names (matched case-insensitively). The rule is called as
    rule(account=..., family_group=..., object_ids=[...]) and returns the
    visible ids."""

    def decorator(fn: Rule) -> Rule:
        for object_type in object_types:
            key = _key(object_type)
            existing = _RULES.get(key)
            if existing is not None and existing is not fn:
                raise ValueError(f"A visibility rule for '{object_type}' is already registered.")
            _RULES[key] = fn
        return fn

    return decorator


def valid_uuids(object_ids) -> list[str]:
    """Drop ids that aren't UUIDs, so rules can filter UUID fields safely."""
    import uuid

    out = []
    for i in object_ids:
        try:
            out.append(str(uuid.UUID(str(i))))
        except (ValueError, TypeError, AttributeError):
            continue
    return out


def is_registered(object_type: str) -> bool:
    return _key(object_type) in _RULES


# Family Circle accounts aren't family members. Only these record types may ever be theirs, each by
# its own record-level rule (a business workspace they're in, a chat they're in, a fund that granted
# them access); never the family-wide rules.
# A notice that the Circle app itself has a new version says nothing about the family.
CIRCLE_RECORD_TYPES = {"business", "conversation", "financialentity", "appupdate"}


def _circle_visible(account, family_group, object_type, ids) -> set[str]:
    if getattr(account, "realm", "family") != "outside":
        return set()
    from apps.departments.circle.models import CircleProfile

    profile = CircleProfile.objects.filter(account=account, family_group=family_group).first()
    if profile is None:
        return set()
    if _key(object_type) == "circleprofile":
        return {i for i in ids if i == str(profile.id)}
    if _key(object_type) not in CIRCLE_RECORD_TYPES:
        return set()
    rule = _RULES.get(_key(object_type))
    return ({str(i) for i in rule(account=account, family_group=family_group, object_ids=ids)} & set(ids)) if rule else set()


def visible_record_ids(*, account, family_group, object_type: str, object_ids, use_private_grants: bool = True) -> set[str]:
    """The subset of `object_ids` (as strings) the account may see. `use_private_grants=False` leaves out
    records the console sees only under a private-access grant, and so records no use of one: for lists
    such as pins and recently opened, which must never become a way to keep reaching a private record."""
    from apps.platform.authz.services import has_active_membership

    ids = [str(i) for i in object_ids if i not in (None, "")]
    if not ids or account is None or not getattr(account, "is_active", False):
        return set()
    if not has_active_membership(person=account.person, family_group=family_group):
        return _circle_visible(account, family_group, object_type, ids)
    rule = _RULES.get(_key(object_type))
    if rule is None:
        return set()  # fail closed: unknown record types are not visible
    from apps.surfaces.console import manages_family

    granted = set()
    if use_private_grants and manages_family(account, family_group):
        from .private_access import granted_object_ids, record_private_access_use

        granted = granted_object_ids(
            account=account,
            family_group=family_group,
            object_type=object_type,
            object_ids=ids,
            action="view",
        )
        if granted:
            record_private_access_use(
                account=account,
                family_group=family_group,
                object_type=object_type,
                object_ids=granted,
                action="view",
            )
    allowed = {
        str(i) for i in rule(account=account, family_group=family_group, object_ids=ids)
    } & set(ids)
    return allowed | granted


def can_view_record(*, account, family_group, object_type: str, object_id) -> bool:
    return str(object_id) in visible_record_ids(
        account=account,
        family_group=family_group,
        object_type=object_type,
        object_ids=[object_id],
    )


def filter_visible(items, *, account, family_group, type_of, id_of):
    """Keep only items whose (type, id) the account may see. Items with no
    record reference (type or id empty) are returned unchanged, callers keep
    their own rules for those. One rule call per record type."""
    items = list(items)
    by_type: dict[str, list[str]] = {}
    for item in items:
        t, i = type_of(item), id_of(item)
        if t and i:
            by_type.setdefault(_key(t), []).append(str(i))
    allowed = {
        t: visible_record_ids(account=account, family_group=family_group, object_type=t, object_ids=ids)
        for t, ids in by_type.items()
    }
    kept = []
    for item in items:
        t, i = type_of(item), id_of(item)
        if not (t and i) or str(i) in allowed.get(_key(t), set()):
            kept.append(item)
    return kept
