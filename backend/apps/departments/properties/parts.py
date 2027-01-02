"""The parts of a property: buildings and small houses, their floors, and the rooms on them. Opened one level at a time.

Nothing is moved or closed while somebody uses it: who lives there, open repairs and inspections, and whatever other parts of the
app register in HOLDS (furniture, building work, a business that runs it). Moving a part keeps everything recorded on it."""

from __future__ import annotations

import re
from collections.abc import Callable

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.common.exceptions import ValidationPlatformError

from . import part_access as pa
from .models import Inspection, MaintenanceRequest, Property, PropertyComponent, Tenancy

# Bigger things hold smaller ones: a room never holds a floor.
LAYERS = {"portfolio": 0, "parcel": 1, "building": 2, "house": 2, "floor": 3, "unit": 4, "room": 5, "facility": 5, "store": 5}
LABELS = {"portfolio": "Group", "parcel": "Plot", "building": "Building", "house": "Small house", "floor": "Floor", "unit": "Flat or unit",
          "room": "Room", "facility": "Facility", "store": "Store room"}
MOST_AT_ONCE = 60
MOST_PARTS = 1000

# (prop, set of component ids, or None for the whole property) -> plain sentences for what is still in use there.
HOLDS: list[Callable] = []


def holds(fn):
    HOLDS.append(fn)
    return fn


def _event(prop, account, action, note):
    from .services import _event as write

    write(prop, account, action, note)


def _require(account, prop, action="edit", part=None):
    from .services import require

    return require(account, prop, action, part)


def find(prop, component_id) -> PropertyComponent | None:
    from .services import _component

    return _component(prop, component_id)


def _parent(prop, parent_id, component_type):
    parent = find(prop, parent_id) if parent_id else None
    if parent is not None and LAYERS.get(parent.component_type, 0) >= LAYERS[component_type]:
        raise ValidationPlatformError(f"A {LABELS[component_type].lower()} can't go inside a {LABELS.get(parent.component_type, 'part').lower()}.")
    return parent


def _type(value) -> str:
    if not isinstance(value, str) or value not in LAYERS:
        raise ValidationPlatformError("Choose what it is: " + ", ".join(LABELS.values()) + ".")
    return value


def _free_name(prop, parent, name, but=None) -> str:
    name = " ".join(str(name or "").split())
    if not name:
        raise ValidationPlatformError("Name it.")
    if len(name) > 255:
        raise ValidationPlatformError("That name is too long.")
    same = prop.components.filter(parent=parent, name__iexact=name, is_archived=False)
    if same.exclude(id=but.id if but else None).exists():
        raise ValidationPlatformError(f"There is already a {name} here.")
    return name


def _room_for(prop, how_many) -> None:
    if prop.components.filter(is_archived=False).count() + how_many > MOST_PARTS:
        raise ValidationPlatformError(f"A property can have up to {MOST_PARTS} parts.")


def _locked(prop):
    """Two people changing the layout at once take turns, so names stay single and nothing ends up inside itself."""
    return Property.objects.select_for_update().get(pk=prop.pk)


@transaction.atomic
def add(*, account, prop, name, component_type, parent_id=None, reference="", description="") -> PropertyComponent:
    _require(account, prop, "edit", parent_id)
    prop = _locked(prop)
    parent = _parent(prop, parent_id, _type(component_type))
    _room_for(prop, 1)
    c = PropertyComponent.objects.create(property=prop, parent=parent, name=_free_name(prop, parent, name), component_type=component_type,
                                         reference=str(reference or "").strip()[:64], description=str(description or ""))
    _event(prop, account, "component_added", f"{component_type} {c.name}")
    return c


def _number(value, what, least, most) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValidationPlatformError(f"Give {what} as a whole number.") from exc
    if not least <= n <= most:
        raise ValidationPlatformError(f"Give {what} between {least} and {most}.")
    return n


@transaction.atomic
def add_many(*, account, prop, component_type, count, first=1, name="", parent_id=None) -> list[PropertyComponent]:
    """Rooms 101 to 120 in one go. All of them or none."""
    _require(account, prop, "edit", parent_id)
    prop = _locked(prop)
    parent = _parent(prop, parent_id, _type(component_type))
    count, first = _number(count, "how many", 1, MOST_AT_ONCE), _number(first, "the first number", 0, 99_999)
    _room_for(prop, count)
    word = " ".join(str(name or LABELS[component_type]).split())
    names = [_free_name(prop, parent, f"{word} {n}") for n in range(first, first + count)]
    made = PropertyComponent.objects.bulk_create(
        [PropertyComponent(property=prop, parent=parent, name=n, component_type=component_type) for n in names])
    _event(prop, account, "component_added", names[0] if count == 1 else f"{names[0]} to {names[-1]}")
    return made


@transaction.atomic
def edit(*, account, prop, component, changes: dict) -> PropertyComponent:
    _require(account, prop, "edit", component.id)
    prop = _locked(prop)
    component = PropertyComponent.objects.select_for_update().get(pk=component.pk)
    before = component.name
    if "name" in changes:
        component.name = _free_name(prop, component.parent, changes["name"], but=component)
    if "reference" in changes:
        component.reference = str(changes["reference"] or "").strip()[:64]
    if "description" in changes:
        component.description = str(changes["description"] or "").strip()
    component.save()
    _event(prop, account, "component_changed", before if before == component.name else f"{before} -> {component.name}")
    return component


def in_use(prop, ids) -> list[str]:
    """Why these parts can't be moved or closed now, in plain sentences."""
    today, out = timezone.localdate(), []
    if prop.occupancies.filter(component_id__in=ids).filter(Q(ends_on__isnull=True) | Q(ends_on__gte=today)).exists():
        out.append("Someone lives there.")
    if prop.tenancies.filter(component_id__in=ids, status__in=[Tenancy.Status.DRAFT, Tenancy.Status.ACTIVE, Tenancy.Status.NOTICE]).exists():
        out.append("It has a tenant.")
    M = MaintenanceRequest.Status
    if prop.maintenance.filter(component_id__in=ids).exclude(status__in=[M.VERIFIED, M.CANCELLED, M.REJECTED]).exists():
        out.append("A repair there isn't finished.")
    if prop.inspections.filter(component_id__in=ids, status__in=[Inspection.Status.SCHEDULED, Inspection.Status.IN_PROGRESS]).exists():
        out.append("An inspection there isn't finished.")
    for fn in HOLDS:
        out += fn(prop, ids)
    return out


def _stop_if_used(prop, component) -> set[str]:
    ids = pa.with_inside(pa.children_of(prop), [component.id])
    why = in_use(prop, ids)
    if why:
        raise ValidationPlatformError(" ".join(why) + " Settle that first.")
    return ids


@transaction.atomic
def move(*, account, prop, component, parent_id=None) -> PropertyComponent:
    """To another floor or building. Someone with one part only can't: it would take the part out of, or into, their access."""
    _require(account, prop, "edit")
    prop = _locked(prop)
    component = PropertyComponent.objects.select_for_update().get(pk=component.pk)
    inside = _stop_if_used(prop, component)
    if parent_id and str(parent_id) in inside:
        raise ValidationPlatformError("It can't go inside itself.")
    parent = _parent(prop, parent_id, _type(component.component_type))
    _free_name(prop, parent, component.name, but=component)
    before = component.parent.name if component.parent_id else prop.name
    component.parent = parent
    component.save(update_fields=["parent", "updated_at"])
    _event(prop, account, "component_moved", f"{component.name}: {before} -> {parent.name if parent else prop.name}")
    return component


@transaction.atomic
def close(*, account, prop, component, reason="") -> None:
    """No longer used. Everything inside closes with it; what was recorded there stays in the history."""
    _require(account, prop, "edit")
    prop = _locked(prop)
    ids = _stop_if_used(prop, component)
    prop.components.filter(id__in=ids, is_archived=False).update(is_archived=True, archived_at=timezone.now(), updated_at=timezone.now(),
                                                                 archive_reason=(str(reason or "") or "closed")[:255])
    _event(prop, account, "component_closed", f"{component.name}{': ' + reason if reason else ''}")


# --- showing them -----------------------------------------------------------------------------------------------------------


def _natural(name: str) -> list:
    """Room 2 before Room 10."""
    return [(0, int(x), "") if x.isdigit() else (1, 0, x.lower()) for x in re.split(r"(\d+)", name) if x]


def part_dict(c) -> dict:
    return {"id": str(c.id), "name": c.name, "component_type": c.component_type, "type_label": LABELS.get(c.component_type, "Part"),
            "parent": str(c.parent_id) if c.parent_id else None, "reference": c.reference, "description": c.description}


def level(account, prop, acts, under=None) -> dict:
    """One level of the property: this part, the way to it, and what is directly inside. Someone with access to some parts only
    sees those, starting from the highest of them."""
    whole = "view" in acts
    rights = {} if whole else pa.part_rights(account, prop)
    children = pa.children_of(prop)
    by_id = {str(c.id): c for rows in children.values() for c in rows}
    seen = set(by_id) if whole else set(rights)
    here = by_id.get(str(under)) if under else None
    if under and (here is None or str(here.id) not in seen):
        raise ValidationPlatformError("That part isn't in this property.")
    if here is not None:
        rows = [c for c in children.get(here.id, []) if str(c.id) in seen]
    elif whole:
        rows = children.get(None, [])
    else:
        rows = [by_id[i] for i in seen if str(by_id[i].parent_id or "") not in seen]
    path, at = [], by_id.get(str(here.parent_id)) if here is not None and here.parent_id else None
    while at is not None and str(at.id) in seen:
        path.insert(0, {"id": str(at.id), "name": at.name})
        at = by_id.get(str(at.parent_id)) if at.parent_id else None
    can_edit = "edit" in acts or (here is not None and "edit" in rights.get(str(here.id), ()))
    rank = LAYERS.get(here.component_type, 0) if here is not None else -1
    return {
        "here": part_dict(here) if here is not None else None, "path": path,
        "parts": [{**part_dict(c), "inside": len(children.get(c.id, []))} for c in sorted(rows, key=lambda c: (LAYERS.get(c.component_type, 9), _natural(c.name)))],
        "types": [{"value": t, "label": LABELS[t]} for t, r in LAYERS.items() if r > rank and t != "portfolio"] if can_edit else [],
        "can": {"add": can_edit, "edit": can_edit and here is not None, "move": "edit" in acts and here is not None, "close": "edit" in acts and here is not None},
    }
