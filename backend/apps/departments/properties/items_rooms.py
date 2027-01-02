"""Room templates ("Double room: 1 bed, 2 lamps") and room checks (walking a room with the list)."""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import items as it
from . import services as svc
from .models_items import PropertyItem, RoomCheck, RoomTemplate

MOST_ROOMS = 60
MOST_TEMPLATE_ROWS = 100
CHECKERS = it.CHANGE | {"inspections"}


# --- templates ----------------------------------------------------------------------------------------------------------------


def template_dict(t) -> dict:
    return {"id": str(t.id), "name": t.name, "rows": t.rows}


def _rows(value) -> list[dict]:
    if not isinstance(value, list) or not value:
        raise ValidationPlatformError("Add at least one thing to the template.")
    if len(value) > MOST_TEMPLATE_ROWS:
        raise ValidationPlatformError(f"A template can have up to {MOST_TEMPLATE_ROWS} things.")
    out, seen = [], set()
    for r in value:
        r = r if isinstance(r, dict) else {}
        name = it._name(r.get("name"))
        key = (name.casefold(), it.category(r.get("category") or "furniture"))
        if key[0] in seen:
            raise ValidationPlatformError(f"{name} is in the template twice. Give one row with the right number.")
        seen.add(key[0])
        out.append({"name": name, "category": key[1], "quantity": it.quantity_of(r.get("quantity", 1))})
    return out


def _template_name(prop, value, but=None) -> str:
    name = it._name(value)
    if prop.room_templates.filter(name__iexact=name).exclude(pk=but.pk if but else None).exists():
        raise ValidationPlatformError(f"There is already a template called {name}.")
    return name


def _may_see(scope):
    it._may_look(scope)


def templates(scope: it.Scope) -> dict:
    _may_see(scope)
    return {"templates": [template_dict(t) for t in scope.prop.room_templates.all()], "can": {"change": "edit" in scope.acts}}


def _templates_editor(scope):
    if "edit" not in scope.acts:
        raise PermissionDeniedError("Only someone who may edit the whole property can change room templates." if "view" in scope.acts else "Property not found.")


@transaction.atomic
def add_template(*, account, prop, d) -> RoomTemplate:
    scope = it._open(account, prop)
    _templates_editor(scope)
    t = RoomTemplate.objects.create(property=scope.prop, name=_template_name(scope.prop, d.get("name")), rows=_rows(d.get("rows")), created_by=account)
    svc._event(scope.prop, account, "room_template_added", t.name)
    return t


def _get_template(scope, template_id) -> RoomTemplate:
    t = scope.prop.room_templates.filter(id=template_id).first() if svc._uuid(template_id) else None
    if t is None:
        raise ValidationPlatformError("That template isn't here.")
    return t


@transaction.atomic
def change_template(*, account, prop, template_id, d) -> RoomTemplate:
    scope = it._open(account, prop)
    _templates_editor(scope)
    t = RoomTemplate.objects.select_for_update().get(pk=_get_template(scope, template_id).pk)
    if "name" in d:
        t.name = _template_name(scope.prop, d["name"], but=t)
    if "rows" in d:
        t.rows = _rows(d["rows"])
    t.save()
    svc._event(scope.prop, account, "room_template_changed", t.name)
    return t


@transaction.atomic
def delete_template(*, account, prop, template_id) -> None:
    scope = it._open(account, prop)
    _templates_editor(scope)
    t = _get_template(scope, template_id)
    svc._event(scope.prop, account, "room_template_removed", t.name)
    t.delete()


@transaction.atomic
def use_template(*, account, prop, template_id, component_ids) -> dict:
    """Add to each room whatever is missing from the template, and nothing it already has: using it twice adds nothing twice.
    Things already in the room count whatever their condition (a thing marked missing is not bought again). All rooms or none."""
    scope = it._open(account, prop)
    t = RoomTemplate.objects.select_for_update().get(pk=_get_template(scope, template_id).pk)
    if not isinstance(component_ids, list) or not component_ids:
        raise ValidationPlatformError("Choose the rooms.")
    ids = list(dict.fromkeys(str(c or "none") for c in component_ids))  # an empty one is no room, so it isn't found
    if len(ids) > MOST_ROOMS:
        raise ValidationPlatformError(f"Choose up to {MOST_ROOMS} rooms at once.")
    rooms = [svc._component(scope.prop, i) for i in ids]
    for room in rooms:
        if not scope.changes(room.id):
            if not scope.sees(room.id):
                raise ValidationPlatformError("That part isn't in this property.")
            raise PermissionDeniedError(f"You can't add furniture to {room.name}.")
    added = []
    for room in rooms:
        here = scope.prop.items.filter(component=room, gone_on__isnull=True, owner_kind=PropertyItem.Owner.PROPERTY, appliance__isnull=True)
        made = []
        for row in t.rows:
            have = sum(i.quantity for i in here if i.name.casefold() == row["name"].casefold())
            short = row["quantity"] - have
            if short <= 0:
                continue
            like = {"name": row["name"], "category": row["category"], "condition": "good", "code": "", "owner_kind": PropertyItem.Owner.PROPERTY,
                    "owner_business_id": None, "owner_household_id": None, "owner_person_id": None, "owner_name": "", "value": None,
                    "bought_on": None, "warranty_until": None, "notes": ""}
            twin = it.twin_of(scope.prop, like, room.id)
            if twin is not None:
                twin.quantity += short
                twin.save(update_fields=["quantity", "updated_at"])
            else:
                PropertyItem.objects.create(property=scope.prop, component=room, quantity=short, added_by=account, **like)
            made.append({"name": row["name"], "quantity": short})
        if made:
            added.append({"component_id": str(room.id), "component": room.name, "rows": made})
    svc._event(scope.prop, account, "room_template_used", f"{t.name}: {len(rooms)} rooms")
    return {"template": template_dict(t), "rooms": len(rooms), "added": added,
            "items_added": sum(r["quantity"] for a in added for r in a["rows"])}


# --- room checks -------------------------------------------------------------------------------------------------------------


def _checker(scope, part_id) -> None:
    if not scope.sees(part_id):
        raise ValidationPlatformError("That part isn't in this property.")
    if not (CHECKERS & scope.in_part(part_id)):
        raise PermissionDeniedError("You can't check that room.")


def start(scope: it.Scope, component_id) -> dict:
    """The list to check in one room: what is there now, no values."""
    it._may_look(scope)
    it.sync(scope.prop)
    room = svc._component(scope.prop, component_id)
    if room is None:
        raise ValidationPlatformError("Choose the room to check.")
    _checker(scope, room.id)
    rows = scope.prop.items.filter(component=room, gone_on__isnull=True).order_by("name", "created_at")
    return {"component": {"id": str(room.id), "name": room.name},
            "items": [{"item_id": str(i.id), "name": i.name, "category": i.category, "quantity": i.quantity, "condition": i.condition, "code": i.code}
                      for i in rows]}


def check_dict(c) -> dict:
    return {"id": str(c.id), "component": {"id": str(c.component_id), "name": c.component.name}, "checked_on": c.checked_on, "problems": c.problems,
            "rows": c.rows, "note": c.note, "checked_by": c.checked_by.person.legal_name if c.checked_by_id and c.checked_by.person_id else ""}


def checks(scope: it.Scope, params) -> tuple[list, int, int]:
    it._may_look(scope)
    qs = scope.prop.room_checks.select_related("component", "checked_by__person")
    seen = scope.visible_parts()
    asked = params.get("component")
    if asked:
        room = svc._component(scope.prop, asked)
        if not scope.sees(room.id):
            raise ValidationPlatformError("That part isn't in this property.")
        qs = qs.filter(component=room)
    if seen is not None:
        qs = qs.filter(component_id__in=seen)
    total = qs.count()
    try:
        page = min(max(int(params.get("page") or 1), 1), 100_000)
    except (TypeError, ValueError) as exc:
        raise ValidationPlatformError("Give the page as a number.") from exc
    return [check_dict(c) for c in qs[(page - 1) * it.PAGE: page * it.PAGE]], total, page


STALE = "Some of those things are not in this room any more. Start the check again."


@transaction.atomic
def record_check(*, account, prop, component_id, rows, note="") -> RoomCheck:
    """What was found in a room. Updates each thing's condition, tells whoever looks after repairs there once when something is
    broken or missing, and deletes nothing. A row for a thing that is not (now) in this room refuses the whole check."""
    scope = it._open(account, prop)
    room = svc._component(scope.prop, component_id)
    if room is None:
        raise ValidationPlatformError("Choose the room to check.")
    _checker(scope, room.id)
    if not isinstance(rows, list) or not rows:
        raise ValidationPlatformError("Add what you found.")
    asked = {}
    for r in rows:
        r = r if isinstance(r, dict) else {}
        key = str(r.get("item_id") or "")
        if not svc._uuid(key):
            raise ValidationPlatformError(STALE)
        if key in asked:
            raise ValidationPlatformError("A thing is on the list twice.")
        asked[key] = r
    here = {str(i.id): i for i in PropertyItem.objects.select_for_update(of=("self",)).filter(property=scope.prop, component=room, gone_on__isnull=True, id__in=list(asked))}
    if set(here) != set(asked):
        raise ValidationPlatformError(STALE)
    out, problems = [], 0
    for key, r in asked.items():
        item, found = here[key], r.get("found")
        if not isinstance(found, bool):
            raise ValidationPlatformError(f"Say whether {item.name} was found.")
        condition = "missing" if not found else it.condition_of(r.get("condition") or (item.condition if item.condition != "missing" else "good"))
        if found and condition == "missing":
            raise ValidationPlatformError(f"{item.name} was found, so it can't be missing.")
        out.append({"item_id": key, "name": item.name, "expected": item.quantity, "found": found, "condition": condition})
        problems += condition in ("broken", "missing")
        if condition != item.condition:
            item.condition = condition
            item.save(update_fields=["condition", "updated_at"])
    check = RoomCheck.objects.create(property=scope.prop, component=room, checked_on=timezone.localdate(), checked_by=account, rows=out, problems=problems,
                                     note=str(note or "").strip())
    svc._event(scope.prop, account, "room_checked", f"{room.name}: {problems} broken or missing")
    if problems:
        people = [a for a in svc._with_action(scope.prop, "maintenance", room.id) if a.id != account.id]
        svc._notify(people, scope.prop, f"{room.name}: {problems} thing{'s' if problems != 1 else ''} broken or missing after a room check", obj=scope.prop)
    return check
