"""Plain edits that move no money: the name and details of an account, the name and notes of a budget, the name of a
contribution plan. Whoever manages the book may do them, no approval; each is recorded in the book's history.
An account's currency and kind never change here (they are fixed once it has records)."""

from __future__ import annotations

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import changes_checks as chk
from . import services as fin

FIELDS = {
    "account": ("name", "institution_name", "masked_reference", "notes"),
    "budget": ("name", "notes"),
    "plan": ("name",),
}


def edit(*, actor, family_group, target_type: str, target_id, values: dict):
    fin._member(actor, family_group)
    if target_type not in FIELDS:
        raise ValidationPlatformError("That can't be edited here.")
    found = chk.find(family_group, target_type, target_id)
    if found is None:
        raise PermissionDeniedError("Not found, or you don't have access to it.")
    obj, entity = found
    given = {k: v for k, v in (values or {}).items() if k in FIELDS[target_type]}
    if set(values or {}) - set(FIELDS[target_type]):
        raise ValidationPlatformError("Only " + ", ".join(FIELDS[target_type]) + " can be edited here.")
    if not given:
        raise ValidationPlatformError("Nothing to change.")
    for k, v in given.items():
        given[k] = str(v or "").strip()
        if k == "name" and not given[k]:
            raise ValidationPlatformError("Give it a name.")
    if target_type == "account":
        fin.update_account(actor=actor, fin_account=obj, changes=given)
        return obj
    fin.require(actor, entity, "manage")
    before = {k: getattr(obj, k) for k in given}
    if before == given:
        return obj
    for k, v in given.items():
        setattr(obj, k, v)
    obj.save()
    fin._event(entity, actor, f"{target_type}_edited", f"Edited the {target_type} {before.get('name') or obj.name}: now {obj.name}", None)
    return obj
