"""Furniture and equipment, room by room: who sees and changes what, moving and splitting, household appliances.

Never writes to Finance and never counts in totals: `value` is only a note of what a thing is worth, shown to the owner's
authority, finance, and whoever owns the thing. Templates and room checks are in items_rooms.py."""

from __future__ import annotations

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.db.models.signals import pre_delete
from django.dispatch import receiver
from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import part_access as pa
from . import parts
from . import services as svc
from .models import Property
from .models_items import ItemMove, PropertyItem

CATEGORIES = ("furniture", "bedding", "kitchen", "electronics", "appliance", "tools", "vehicle", "decoration", "other")
PAGE = 10
MOST_QUANTITY = 100_000
CHANGE = frozenset({"edit", "maintenance"})
O = PropertyItem.Owner
HOLD_TEXT = "There is furniture in it. Move it to the store room or another room first."
GONE_MOVED_OUT = "The household moved out."
GONE_REMOVED = "The appliance was taken off the household's list."
OWNER_KEYS = {"owner", "owner_kind", "owner_business_id", "owner_household_id", "owner_person_id", "owner_name"}
LIKE_KEYS = ("name", "category", "condition", "code", "owner_kind", "owner_business_id", "owner_household_id", "owner_person_id", "owner_name",
             "value", "bought_on", "warranty_until", "notes")


# --- who may do what ----------------------------------------------------------------------------------------------------------


class Scope:
    """What one person may do in one property, counting access to single parts. Built once per request."""

    def __init__(self, account, prop, acts=None):
        self.account, self.prop = account, prop
        self.acts = svc.actions_for(account, prop) if acts is None else set(acts)
        self.rights = pa.part_rights(account, prop) if "parts" in self.acts else {}
        self._households: dict = {}

    def in_part(self, part) -> set[str]:
        """What they may do in this part (None: the property itself, outside any room)."""
        return self.acts | self.rights.get(str(part), set()) if part else self.acts

    def sees(self, part) -> bool:
        return "view" in self.in_part(part)

    def changes(self, part) -> bool:
        acts = self.in_part(part)
        return "view" in acts and bool(CHANGE & acts)

    def visible_parts(self) -> set[str] | None:
        """None: everything. Else the ids of the parts they see."""
        return None if "view" in self.acts else {i for i, a in self.rights.items() if "view" in a}

    def authority(self) -> bool:
        return "owner" in self.acts

    def belongs_id(self, household_id) -> bool:
        from apps.departments.households.models import Household

        h = Household.objects.filter(id=household_id).first() if household_id else None
        return bool(h and self.belongs(h))

    def belongs(self, household) -> bool:
        """A member who is not staff or a guest, or someone with a role in the household."""
        if household.id not in self._households:
            from apps.departments.households import services as hh
            from apps.departments.households.models import HouseholdMember

            person = getattr(self.account, "person", None)
            ok = household.family_group_id == self.prop.family_group_id and person is not None and hh.Ctx(self.account, household.family_group).member and (
                household.members.filter(person=person, status__in=HouseholdMember.CURRENT).exclude(occupancy__in=HouseholdMember.LIMITED).exists()
                or hh.active_roles(household, self.account).exists())
            self._households[household.id] = bool(ok)
        return self._households[household.id]

    def owns(self, item) -> bool:
        if item.owner_kind == O.PERSON:
            return bool(item.owner_person_id) and item.owner_person_id == getattr(self.account, "person_id", None)
        if item.owner_kind == O.HOUSEHOLD:
            return bool(item.owner_household_id) and self.belongs(item.owner_household)
        if item.owner_kind == O.BUSINESS:
            return bool(item.owner_business_id) and svc._business_manager(self.account, item.owner_business_id)
        return False

    def may_change(self, item) -> bool:
        """Whoever may edit its part, or whoever owns the thing and can see where it is."""
        return self.changes(item.component_id) or (self.owns(item) and self.sees(item.component_id))

    def may_place_in(self, part, owner: bool) -> bool:
        """Put something there: whoever may edit that part, or its owner when they can see that part."""
        return self.changes(part) or (owner and self.sees(part))

    def sees_value(self, item) -> bool:
        return bool({"owner", "finance"} & self.acts) or self.owns(item)


def _hidden(what="That item isn't here."):
    raise ValidationPlatformError(what)


def _may_look(scope: Scope):
    if not (scope.rights or "view" in scope.acts):
        raise PermissionDeniedError("Property not found.")


def _lock(prop) -> Property:
    """Two people changing furniture at once take turns, so counts never go wrong."""
    return Property.objects.select_for_update().get(pk=prop.pk)


# --- keeping appliances honest ------------------------------------------------------------------------------------------------


def sync(prop) -> None:
    """Household appliances leave when their household no longer lives here; things left in a closed room go back to 'not in a room'."""
    from apps.departments.households.models import HouseholdProperty

    staying = HouseholdProperty.objects.filter(property=prop, ended_on__isnull=True).exclude(household__status="archived").values("household_id")
    prop.items.filter(gone_on__isnull=True, appliance__isnull=False).exclude(appliance__household_id__in=staying).update(
        gone_on=timezone.localdate(), gone_reason=GONE_MOVED_OUT, component=None, updated_at=timezone.now())
    prop.items.filter(gone_on__isnull=True, component__is_archived=True).update(component=None, updated_at=timezone.now())


@receiver(pre_delete, sender="households.Appliance")
def _appliance_deleted(sender, instance, **kwargs):
    PropertyItem.objects.filter(appliance=instance, gone_on__isnull=True).update(
        gone_on=timezone.localdate(), gone_reason=GONE_REMOVED, component=None, updated_at=timezone.now())


@parts.holds
def furniture_in_the_way(prop, ids) -> list[str]:
    """Furniture blocks moving or closing a part; deleting the whole property is not blocked. A household's appliance never blocks."""
    if ids is None:
        return []
    return [HOLD_TEXT] if prop.items.filter(component_id__in=ids, gone_on__isnull=True, appliance__isnull=True).exists() else []


def room_of(appliance, account):
    """Where a household's appliance stands, as a room name, only if this person can see that room. Else None."""
    item = PropertyItem.objects.filter(appliance=appliance, gone_on__isnull=True, component__isnull=False).select_related("component", "property").first()
    if item is None or not svc.actions_for(account, item.property):
        return None
    return item.component.name if Scope(account, item.property).sees(item.component_id) else None


# --- showing them -------------------------------------------------------------------------------------------------------------


def _owner_label(scope, item) -> str:
    if item.owner_kind == O.PROPERTY:
        return "Goes with the property"
    if item.owner_kind == O.HOUSEHOLD:
        h = item.owner_household
        if h is None:
            return "A household"
        from apps.departments.households import services as hh

        return h.name if hh.view_of(hh.Ctx(scope.account, h.family_group), h).level else "A household"
    if item.owner_kind == O.BUSINESS:
        b = item.owner_business
        return "A business" if b is None or (b.ownership == "private" and not scope.owns(item)) else b.name
    if item.owner_kind == O.PERSON:
        p = item.owner_person
        return (p.preferred_name or p.legal_name) if p is not None else "A person"
    return item.owner_name or "Someone else"


def _id(value):
    return str(value) if value else None


def item_dict(scope: Scope, item) -> dict:
    live = item.gone_on is None
    mine = live and scope.may_change(item)
    shown = scope.sees_value(item)
    label = _owner_label(scope, item)
    out = {
        "id": str(item.id), "name": item.name, "category": item.category, "quantity": item.quantity, "condition": item.condition, "code": item.code,
        "component": {"id": str(item.component_id), "name": item.component.name} if item.component_id else None,
        "owner": {"kind": item.owner_kind, "label": label, "business_id": None if label == "A business" else _id(item.owner_business_id),
                  "household_id": None if label == "A household" else _id(item.owner_household_id), "person_id": _id(item.owner_person_id)},
        "appliance_id": _id(item.appliance_id), "bought_on": item.bought_on, "warranty_until": item.warranty_until, "notes": item.notes,
        "gone_on": item.gone_on, "gone_reason": item.gone_reason, "value_shown": shown,
        "can": {"change": mine, "move": mine, "gone": mine, "value": mine and shown,
                "owner": mine and not item.appliance_id and (scope.authority() or scope.owns(item))},
    }
    if shown:
        out["value"] = str(item.value) if item.value is not None else None
    return out


def _rows(prop):
    return prop.items.select_related("component", "owner_household__family_group", "owner_business", "owner_person")


def _in_rooms(scope: Scope, component, inside) -> Q | None:
    """Which rooms the list covers. A person who sees only some parts never gets anything else."""
    seen = scope.visible_parts()
    if component == "none":
        return Q(component__isnull=True) if seen is None else None
    if component:
        part = svc._component(scope.prop, component)
        if not scope.sees(part.id):
            _hidden("That part isn't in this property.")
        ids = pa.with_inside(pa.children_of(scope.prop), [part.id]) if inside else {str(part.id)}
        return Q(component_id__in=ids if seen is None else ids & seen)
    return Q() if seen is None else Q(component_id__in=seen)


def listing(scope: Scope, params) -> tuple[dict, int]:
    _may_look(scope)
    sync(scope.prop)
    asked = params.get("component") or ""
    where = _in_rooms(scope, asked, params.get("inside") in ("1", "true"))
    qs = _rows(scope.prop).none() if where is None else _rows(scope.prop).filter(where)
    if params.get("gone") not in ("1", "true"):
        qs = qs.filter(gone_on__isnull=True)
    q = " ".join(str(params.get("q") or "").split())
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(code__icontains=q) | Q(owner_name__icontains=q))
    if params.get("owner"):
        qs = qs.filter(owner_kind=params["owner"])
    if params.get("condition"):
        qs = qs.filter(condition=params["condition"])
    total = qs.count()
    try:
        page = min(max(int(params.get("page") or 1), 1), 100_000)
    except (TypeError, ValueError) as exc:
        raise ValidationPlatformError("Give the page as a number.") from exc
    rows = list(qs[(page - 1) * PAGE: page * PAGE])
    anywhere = scope.changes(None) or any(CHANGE & a for a in scope.rights.values())
    checker = CHANGE | {"inspections"}
    can_check = bool(checker & scope.in_part(asked)) if asked and asked != "none" else any(checker & a for a in (scope.acts, *scope.rights.values()))
    can_add = scope.changes(None) if asked == "none" else scope.changes(asked) if asked else anywhere
    return {"items": [item_dict(scope, i) for i in rows], "total": total, "page": page, "page_size": PAGE,
            "categories": list(CATEGORIES), "conditions": [c for c, _ in PropertyItem.Condition.choices],
            "can": {"add": bool(can_add), "templates": "edit" in scope.acts, "check": can_check}}, total


def one(scope: Scope, item_id) -> dict:
    _may_look(scope)
    sync(scope.prop)
    return item_dict(scope, _find(scope, item_id))


def _find(scope: Scope, item_id, lock=False) -> PropertyItem:
    item = _rows(scope.prop).filter(id=item_id).first() if svc._uuid(item_id) else None
    if item is None or not scope.sees(item.component_id):
        _hidden()
    if lock:
        item = _rows(scope.prop).select_for_update(of=("self",)).get(pk=item.pk)
    return item


# --- fields --------------------------------------------------------------------------------------------------------------------


def _name(value) -> str:
    name = " ".join(str(value or "").split())
    if not name:
        raise ValidationPlatformError("Name it.")
    if len(name) > 255:
        raise ValidationPlatformError("That name is too long.")
    return name


def category(value) -> str:
    value = str(value or "").strip().lower()
    if value not in CATEGORIES:
        raise ValidationPlatformError("Choose what kind it is: " + ", ".join(CATEGORIES) + ".")
    return value


def quantity_of(value, what="how many") -> int:
    try:
        n = int(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValidationPlatformError(f"Give {what} as a whole number.") from exc
    if not 1 <= n <= MOST_QUANTITY:
        raise ValidationPlatformError(f"Give {what} between 1 and {MOST_QUANTITY}.")
    return n


def condition_of(value) -> str:
    if value not in [c for c, _ in PropertyItem.Condition.choices]:
        raise ValidationPlatformError("Choose the condition: good, worn, broken or missing.")
    return value


def _text(value, limit) -> str:
    return str(value or "").strip()[:limit]


def _owner_fields(scope: Scope, d: dict, current=None) -> dict:
    """Who owns it, checked. Taking something by changing its owner is refused: only the owner's authority or the owner themselves
    can change it, and nobody names an owner they could not be (unless they hold the owner's authority)."""
    from apps.departments.businesses.models import Business
    from apps.departments.households.models import Household
    from apps.platform.authz.services import has_active_membership
    from apps.platform.identity.models import Person

    nested = d.get("owner") if isinstance(d.get("owner"), dict) else {}

    def pick(key):
        short = key.replace("owner_", "")
        return nested.get(short) if short in nested else d.get(key)

    def kept(key):
        return pick(key) or (getattr(current, key, None) if current is not None else None)

    kind = pick("owner_kind") or (current.owner_kind if current is not None else O.PROPERTY)
    if kind not in [k for k, _ in O.choices]:
        raise ValidationPlatformError("Choose who owns it: the property, a business, a household, a person or someone else.")
    fields = {"owner_kind": kind, "owner_business_id": None, "owner_household_id": None, "owner_person_id": None, "owner_name": ""}
    fg, me = scope.prop.family_group, scope.account
    mine = current is None and kind == O.PROPERTY
    if kind == O.BUSINESS:
        raw = kept("owner_business_id")
        b = Business.objects.filter(id=raw, family_group=fg).first() if svc._uuid(raw) else None
        if b is None:
            raise ValidationPlatformError("Choose which business owns it.")
        fields["owner_business_id"], mine = b.id, svc._business_manager(me, b.id)
    elif kind == O.HOUSEHOLD:
        raw = kept("owner_household_id")
        h = Household.objects.filter(id=raw, family_group=fg).first() if svc._uuid(raw) else None
        if h is None:
            raise ValidationPlatformError("Choose which household owns it.")
        fields["owner_household_id"], mine = h.id, scope.belongs(h)
    elif kind == O.PERSON:
        raw = kept("owner_person_id") or me.person_id
        p = Person.objects.filter(id=raw).first() if svc._uuid(raw) else None
        if p is None or not has_active_membership(person=p, family_group=fg):
            raise ValidationPlatformError("Choose which person owns it.")
        fields["owner_person_id"], mine = p.id, p.id == me.person_id
    elif kind == O.OTHER:
        fields["owner_name"] = " ".join(str(kept("owner_name") or "").split())[:255]
        if not fields["owner_name"]:
            raise ValidationPlatformError("Say whose it is.")
    if current is not None and all(getattr(current, k) == v for k, v in fields.items()):
        return fields
    if scope.authority():
        return fields
    if current is None:  # a new thing: anyone may add what goes with the property, is a stranger's, or is their own
        if kind in (O.PROPERTY, O.OTHER) or mine:
            return fields
        raise PermissionDeniedError("You can only say a thing is yours, your household's or your business's. Someone else's thing is added by them.")
    if scope.owns(current) and (mine or kind in (O.PROPERTY, O.OTHER)):
        return fields
    raise PermissionDeniedError("Only its owner, or the owner's authority, can change who owns it.")


def _like(item) -> dict:
    return {k: getattr(item, k) for k in LIKE_KEYS}


def twin_of(prop, like: dict, component_id, but=None):
    """Something already there that is exactly the same thing, so the counts can be added up."""
    qs = prop.items.filter(component_id=component_id, gone_on__isnull=True, appliance__isnull=True, name__iexact=like["name"],
                           **{k: like[k] for k in LIKE_KEYS if k != "name"})
    if but is not None:
        qs = qs.exclude(pk=but.pk)
    return qs.select_for_update(of=("self",)).first()


def _note_move(item, frm, to, qty, account):
    ItemMove.objects.create(item=item, from_component_id=frm, to_component_id=to, quantity=qty, moved_by=account)


def _open(account, prop, *, write=True):
    """The scope on the locked property, with appliances and closed rooms put right first."""
    scope = Scope(account, prop)
    _may_look(scope)
    if write:
        svc._not_frozen(prop, "record")
    scope.prop = _lock(prop)
    sync(scope.prop)
    return scope


# --- adding and changing -------------------------------------------------------------------------------------------------------


@transaction.atomic
def add(*, account, prop, d: dict) -> PropertyItem:
    scope = _open(account, prop)
    prop = scope.prop
    part = svc._component(prop, d.get("component_id"))
    pid = part.id if part else None
    if not scope.sees(pid):
        _hidden("That part isn't in this property.")
    if not scope.changes(pid):
        raise PermissionDeniedError("You can't add furniture there.")
    like = {"name": _name(d.get("name")), "category": category(d.get("category") or "furniture"), "condition": condition_of(d.get("condition") or "good"),
            "code": _text(d.get("code"), 64), **_owner_fields(scope, d), "value": None, "notes": str(d.get("notes") or "").strip(),
            "bought_on": svc._date(d.get("bought_on"), "date it was bought", required=False),
            "warranty_until": svc._date(d.get("warranty_until"), "warranty date", required=False)}
    svc._no_credentials(like["notes"], like["code"], what="notes")
    if d.get("value") not in (None, ""):
        if not scope.sees_value(PropertyItem(property=prop, **like)):
            raise PermissionDeniedError("You can't set what it is worth.")
        like["value"] = svc._money(d["value"], "value", allow_zero=True)
    qty = quantity_of(d.get("quantity", 1))
    twin = twin_of(prop, like, pid)
    if twin is not None:
        twin.quantity += qty
        twin.save(update_fields=["quantity", "updated_at"])
        item = twin
    else:
        item = PropertyItem.objects.create(property=prop, component=part, quantity=qty, added_by=account, **like)
    svc._event(prop, account, "item_added", f"{qty} {item.name}{' in ' + part.name if part else ''}")
    return _find(scope, item.id)


@transaction.atomic
def change(*, account, prop, item_id, d: dict) -> PropertyItem:
    scope = _open(account, prop)
    prop = scope.prop
    item = _find(scope, item_id, lock=True)
    if item.gone_on:
        raise ValidationPlatformError("That item has gone. Add it again if it came back.")
    if not scope.may_change(item):
        raise PermissionDeniedError("You can't change that.")
    if "component_id" in d and str(d["component_id"] or "") != str(item.component_id or ""):
        raise ValidationPlatformError("Use 'move' to put it in another room.")
    if item.appliance_id:
        if any(str(d[k]) != str(getattr(item, k)) for k in ("name", "category", "quantity") if k in d):
            raise ValidationPlatformError("A household's appliance is changed in the household's list. Here you can say its condition and add a note.")
        if OWNER_KEYS & set(d) and _owner_fields_differ(scope, d, item):
            raise ValidationPlatformError("A household's appliance stays the household's.")
    before = item.name
    if not item.appliance_id:
        if "name" in d:
            item.name = _name(d["name"])
        if "category" in d:
            item.category = category(d["category"])
        if "quantity" in d:
            item.quantity = quantity_of(d["quantity"])
        if "bought_on" in d:
            item.bought_on = svc._date(d["bought_on"], "date it was bought", required=False)
        if "warranty_until" in d:
            item.warranty_until = svc._date(d["warranty_until"], "warranty date", required=False)
        if OWNER_KEYS & set(d):
            for k, v in _owner_fields(scope, d, current=item).items():
                setattr(item, k, v)
    if "condition" in d:
        item.condition = condition_of(d["condition"])
    if "code" in d:
        item.code = _text(d["code"], 64)
    if "notes" in d:
        item.notes = str(d["notes"] or "").strip()
    svc._no_credentials(item.notes, item.code, what="notes")
    if "value" in d:
        if not scope.sees_value(item):
            raise PermissionDeniedError("You can't set what it is worth.")
        item.value = svc._money(d["value"], "value", allow_zero=True) if d["value"] not in (None, "") else None
    item.save()
    svc._event(prop, account, "item_changed", before if before == item.name else f"{before} -> {item.name}")
    return _find(scope, item.id)


def _owner_fields_differ(scope, d, item) -> bool:
    try:
        fields = _owner_fields(scope, d, current=item)
    except PermissionDeniedError:
        return True
    return not all(getattr(item, k) == v for k, v in fields.items())


@transaction.atomic
def move(*, account, prop, item_id, component_id=None, quantity=None) -> dict:
    """Move all of it, or part of a quantity (it splits). Joining the same thing in the same room adds the counts up; the total
    never changes. Moving into the room it is already in is refused."""
    scope = _open(account, prop)
    prop = scope.prop
    item = _find(scope, item_id, lock=True)
    if item.gone_on:
        raise ValidationPlatformError("That item has gone.")
    target = svc._component(prop, component_id)
    tid = target.id if target else None
    if not scope.sees(tid):
        _hidden("That part isn't in this property.")
    if not scope.may_change(item) or not scope.may_place_in(tid, scope.owns(item)):
        raise PermissionDeniedError("You can't move that there.")
    if item.component_id == tid:
        raise ValidationPlatformError("It is already there.")
    qty = item.quantity if quantity in (None, "") else quantity_of(quantity, "how many to move")
    if qty > item.quantity:
        raise ValidationPlatformError(f"There are only {item.quantity} of it here.")
    if item.appliance_id and qty != item.quantity:
        raise ValidationPlatformError("An appliance can't be split.")
    origin, name = item.component_id, item.name
    twin = None if item.appliance_id else twin_of(prop, _like(item), tid, but=item)
    left = None
    if qty == item.quantity and twin is None:
        item.component = target
        item.save(update_fields=["component", "updated_at"])
        landed = item
    else:
        if qty == item.quantity:  # all of it joins what is already there
            landed = twin
            twin.quantity += qty
            twin.save(update_fields=["quantity", "updated_at"])
            item.delete()
        else:
            item.quantity -= qty
            item.save(update_fields=["quantity", "updated_at"])
            left = item
            if twin is not None:
                twin.quantity += qty
                twin.save(update_fields=["quantity", "updated_at"])
                landed = twin
            else:
                landed = PropertyItem.objects.create(property=prop, component=target, quantity=qty, added_by=account, **_like(item))
    _note_move(landed, origin, tid, qty, account)
    svc._event(prop, account, "item_moved", f"{qty} {name}: {_room_name(prop, origin)} -> {target.name if target else 'not in a room'}")
    return {"item": item_dict(scope, _find(scope, landed.id)), "left_behind": item_dict(scope, _find(scope, left.id)) if left is not None else None,
            "merged": twin is not None, "moved": qty}


def _room_name(prop, component_id) -> str:
    c = prop.components.filter(id=component_id).first() if component_id else None
    return c.name if c else "not in a room"


@transaction.atomic
def gone(*, account, prop, item_id, reason, quantity=None) -> dict:
    """Thrown away, sold, given away, lost: it leaves the register but stays in the history. Part of a quantity is allowed."""
    scope = _open(account, prop)
    prop = scope.prop
    reason = " ".join(str(reason or "").split())
    if not reason:
        raise ValidationPlatformError("Say why it is gone.")
    item = _find(scope, item_id, lock=True)
    if item.gone_on:
        raise ValidationPlatformError("That item has already gone.")
    if not scope.may_change(item):
        raise PermissionDeniedError("You can't remove that.")
    qty = item.quantity if quantity in (None, "") else quantity_of(quantity, "how many are gone")
    if qty > item.quantity:
        raise ValidationPlatformError(f"There are only {item.quantity} of it here.")
    today = timezone.localdate()
    if qty == item.quantity:
        item.gone_on, item.gone_reason = today, reason[:255]
        item.save(update_fields=["gone_on", "gone_reason", "updated_at"])
        done = item
    else:
        item.quantity -= qty
        item.save(update_fields=["quantity", "updated_at"])
        done = PropertyItem.objects.create(property=prop, component=item.component, quantity=qty, gone_on=today, gone_reason=reason[:255],
                                           added_by=item.added_by, **_like(item))
    svc._event(prop, account, "item_gone", f"{qty} {item.name}: {reason}")
    return {"item": item_dict(scope, _find(scope, item.id)), "gone": item_dict(scope, _find(scope, done.id)), "gone_quantity": qty}


# --- household appliances -------------------------------------------------------------------------------------------------------


def _living_here(prop):
    from apps.departments.households.models import HouseholdProperty

    return HouseholdProperty.objects.filter(property=prop, ended_on__isnull=True).exclude(household__status="archived").select_related("household__family_group")


def appliances(scope: Scope) -> dict:
    """The appliances of households living here whose member or organiser this person is, and where each one stands."""
    from apps.departments.households import operations as ops
    from apps.departments.households import services as hh

    _may_look(scope)
    sync(scope.prop)
    out = []
    for link in _living_here(scope.prop):
        h = link.household
        if not scope.belongs(h):
            continue
        for a in ops.visible_appliances(h, hh.view_of(hh.Ctx(scope.account, h.family_group), h)):
            placed = PropertyItem.objects.filter(appliance=a, gone_on__isnull=True).select_related("component").first()
            here = placed is not None and placed.property_id == scope.prop.id
            room = placed.component.name if here and placed.component_id and scope.sees(placed.component_id) else None
            out.append({"id": str(a.id), "name": a.name, "household": {"id": str(h.id), "name": h.name}, "brought": here,
                        "item_id": str(placed.id) if here else None, "room": room, "elsewhere": placed is not None and not here})
    return {"appliances": out}


@transaction.atomic
def bring(*, account, prop, appliance_id, component_id=None) -> PropertyItem:
    """Put a household's appliance in a room. It stays the household's, and leaves when the household moves out or it is deleted."""
    from apps.departments.households.models import Appliance

    scope = _open(account, prop)
    prop = scope.prop
    a = Appliance.objects.select_related("household__family_group").filter(id=appliance_id).first() if svc._uuid(appliance_id) else None
    if a is None or a.household.family_group_id != prop.family_group_id or not scope.belongs(a.household) or not _living_here(prop).filter(household=a.household).exists():
        raise ValidationPlatformError("You can only bring an appliance from a household of yours that lives here.")
    part = svc._component(prop, component_id)
    pid = part.id if part else None
    if not scope.sees(pid):
        _hidden("That part isn't in this property.")
    if not scope.may_place_in(pid, True):
        raise PermissionDeniedError("You can't put it there.")
    if PropertyItem.objects.filter(appliance=a, gone_on__isnull=True).exists():
        raise ValidationPlatformError("That appliance is already placed. Move it instead, or take it away where it is.")
    try:
        with transaction.atomic():
            item = PropertyItem.objects.create(property=prop, component=part, name=a.name[:255], category="appliance", quantity=1, owner_kind=O.HOUSEHOLD,
                                               owner_household=a.household, appliance=a, bought_on=a.purchased_on, warranty_until=a.warranty_until, added_by=account)
    except IntegrityError as exc:
        raise ValidationPlatformError("That appliance is already placed.") from exc
    svc._event(prop, account, "item_added", f"1 {a.name} (household appliance){' in ' + part.name if part else ''}")
    return _find(scope, item.id)


from . import items_rooms  # noqa: E402,F401  (templates and room checks)
