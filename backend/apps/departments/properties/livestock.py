"""Farm units, animals and what happened to them."""

from __future__ import annotations

from apps.platform.common.exceptions import ValidationPlatformError
from django.utils import timezone

from .models import FarmUnit, LivestockGroup, LivestockMovement
from .access import R, _date, _ops, _uuid, _whole


# --- stage 2: inspections, contractors, value, cover, utilities, farms, rent -----

FARM_TYPES = {"agricultural", "farm", "plantation", "land"}


_INCREASE = {LivestockMovement.Kind.BORN, LivestockMovement.Kind.BOUGHT}


_DECREASE = {LivestockMovement.Kind.DIED, LivestockMovement.Kind.SOLD, LivestockMovement.Kind.TRANSFERRED}


def _farm(prop):
    if prop.property_type not in FARM_TYPES:
        raise ValidationPlatformError(
            "Farm and livestock records are only for agricultural land, farms, plantations or undeveloped land."
        )
    if prop.review_status != R.APPROVED:  # as parts and repairs
        raise ValidationPlatformError("The registration must be approved first.")


# --- farms and livestock (§20) -----------------------------------------------------------------


def _approved(prop):
    # Farm records wait for the registration like parts and repairs do.
    if prop.review_status != R.APPROVED:
        raise ValidationPlatformError("The registration must be approved first.")


def add_farm_unit(*, account, prop, name, use) -> FarmUnit:
    _ops(account, prop, "edit")
    _approved(prop)
    _farm(prop)
    if not (name or "").strip() or not (use or "").strip():
        raise ValidationPlatformError("Name the farm unit and how it's used.")
    return FarmUnit.objects.create(property=prop, name=name.strip(), use=use.strip(), created_by=account)


def add_livestock(*, account, prop, species, count, as_of, farm_unit_id=None) -> LivestockGroup:
    _ops(account, prop, "edit")
    _approved(prop)
    _farm(prop)
    if not (species or "").strip():
        raise ValidationPlatformError("Say which animals.")
    unit = None
    if farm_unit_id:
        unit = prop.farm_units.filter(id=farm_unit_id).first() if _uuid(farm_unit_id) else None
        if unit is None:
            raise ValidationPlatformError("That farm unit isn't on this property.")
    return LivestockGroup.objects.create(
        property=prop, farm_unit=unit, species=species.strip(), count=_whole(count, "count", allow_zero=True),
        as_of=_date(as_of, "count date"), recorded_by=account,
    )


def record_movement(*, account, group: LivestockGroup, kind, quantity, reason) -> LivestockMovement:
    """The only way a head count changes."""
    group.refresh_from_db()
    prop = group.property
    _ops(account, prop, "edit")
    _farm(prop)
    if kind not in LivestockMovement.Kind.values:
        raise ValidationPlatformError("Born, died, sold, bought or transferred.")
    if not (reason or "").strip():
        raise ValidationPlatformError("Say why the count changed.")
    qty = _whole(quantity, "quantity")
    if kind in _INCREASE:
        new_count = group.count + qty
    elif kind in _DECREASE:
        if qty > group.count:
            raise ValidationPlatformError("That would take the count below zero.")
        new_count = group.count - qty
    else:
        raise ValidationPlatformError("Born, died, sold, bought or transferred.")
    group.count = new_count
    group.as_of = timezone.localdate()
    group._count_via_movement = True
    group.save(update_fields=["count", "as_of", "updated_at"])
    return LivestockMovement.objects.create(
        group=group, kind=kind, quantity=qty, reason=reason.strip(), count_after=new_count, recorded_by=account,
    )
