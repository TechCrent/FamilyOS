"""Names across the two sides of a place that a business runs.

The people of a private business, and those of a private property, aren't named to the other side: records say which side did it."""

from __future__ import annotations

from apps.platform.common.request_cache import remembered

from . import privacy as pv

BUSINESS, OWNER = "the business that runs it", "the owner's side"
FIELDS = ("reported_by", "manager", "approved_by", "verified_by", "completed_by", "created_by", "recorded_by", "contractor", "by")


def hidden(prop, viewer) -> dict[str, str]:
    """{username: what to say instead} for this viewer."""
    return remembered(("property_side_names", prop.pk, viewer.pk), lambda: _hidden(prop, viewer))


def _hidden(prop, viewer) -> dict[str, str]:
    from . import operating as op
    from .access import _owners, active_grants

    agreements = list(prop.operators.select_related("business"))
    if not agreements:
        return {}
    out, mine = {}, set()
    for biz in {a.business_id: a.business for a in agreements}.values():
        people = {m.username for m in op.managers_of(biz)}
        if op.label_for(viewer, biz)["id"] is None:
            out.update(dict.fromkeys(people, BUSINESS))
        else:
            mine |= people
    own_access = op.owner_side(viewer, prop) or active_grants(prop, viewer).exists()
    others = {a.username for a in _owners(prop)} | {g.grantee.username for g in active_grants(prop).select_related("grantee")}
    if own_access:
        for name in others:  # someone who also works for the owner is known here already
            out.pop(name, None)
    elif pv.is_private(prop):
        out.update(dict.fromkeys(others - mine, OWNER))
    out.pop(viewer.username, None)
    return out


def masked(record: dict, names: dict[str, str]) -> dict:
    """The record with those names replaced, in its history too."""
    if not names:
        return record
    out = {k: names.get(v, v) if k in FIELDS and isinstance(v, str) else v for k, v in record.items()}
    for key in ("history", "payments"):
        if isinstance(out.get(key), list):
            out[key] = [masked(row, names) for row in out[key]]
    return out
