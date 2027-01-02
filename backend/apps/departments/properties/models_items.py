"""Furniture and equipment, room by room, with templates and room checks (items.py)."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel

USER = settings.AUTH_USER_MODEL


class PropertyItem(UUIDPrimaryKeyModel, TimeStampedModel):
    class Condition(models.TextChoices):
        GOOD = "good", "Good"
        WORN = "worn", "Worn"
        BROKEN = "broken", "Broken"
        MISSING = "missing", "Missing"

    class Owner(models.TextChoices):
        PROPERTY = "property", "Goes with the property"
        BUSINESS = "business", "A business"
        HOUSEHOLD = "household", "A household"
        PERSON = "person", "A person"
        OTHER = "other", "Someone else"

    property = models.ForeignKey("properties.Property", on_delete=models.CASCADE, related_name="items")
    component = models.ForeignKey("properties.PropertyComponent", null=True, blank=True, on_delete=models.PROTECT, related_name="items")  # none: not in a room yet
    name = models.CharField(max_length=255)
    category = models.CharField(max_length=24, default="furniture")
    quantity = models.PositiveIntegerField(default=1)
    condition = models.CharField(max_length=12, choices=Condition.choices, default=Condition.GOOD)
    code = models.CharField(max_length=64, blank=True)
    owner_kind = models.CharField(max_length=12, choices=Owner.choices, default=Owner.PROPERTY)
    owner_business = models.ForeignKey("businesses.Business", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    owner_household = models.ForeignKey("households.Household", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    owner_person = models.ForeignKey("identity.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    owner_name = models.CharField(max_length=255, blank=True)
    appliance = models.ForeignKey("households.Appliance", null=True, blank=True, on_delete=models.SET_NULL, related_name="placed")
    bought_on = models.DateField(null=True, blank=True)
    value = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)  # what it is worth; never a finance record
    warranty_until = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    gone_on = models.DateField(null=True, blank=True)
    gone_reason = models.CharField(max_length=255, blank=True)
    added_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["name", "created_at"]
        constraints = [models.UniqueConstraint(fields=["appliance"], condition=Q(gone_on__isnull=True, appliance__isnull=False), name="uniq_live_placed_appliance")]


class ItemMove(UUIDPrimaryKeyModel, TimeStampedModel):
    item = models.ForeignKey(PropertyItem, on_delete=models.CASCADE, related_name="moves")
    from_component = models.ForeignKey("properties.PropertyComponent", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    to_component = models.ForeignKey("properties.PropertyComponent", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    quantity = models.PositiveIntegerField()
    moved_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]


class RoomTemplate(UUIDPrimaryKeyModel, TimeStampedModel):
    """What a kind of room should have: "Double room: 1 bed, 2 lamps"."""

    property = models.ForeignKey("properties.Property", on_delete=models.CASCADE, related_name="room_templates")
    name = models.CharField(max_length=255)
    rows = models.JSONField(default=list)  # [{name, category, quantity}]
    created_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["name"]


class RoomCheck(UUIDPrimaryKeyModel, TimeStampedModel):
    property = models.ForeignKey("properties.Property", on_delete=models.CASCADE, related_name="room_checks")
    component = models.ForeignKey("properties.PropertyComponent", on_delete=models.CASCADE, related_name="checks")
    checked_on = models.DateField()
    checked_by = models.ForeignKey(USER, null=True, on_delete=models.SET_NULL, related_name="+")
    rows = models.JSONField(default=list)  # [{item_id, name, expected, found, condition}]
    problems = models.PositiveIntegerField(default=0)
    note = models.TextField(blank=True)

    class Meta:
        ordering = ["-checked_on", "-created_at"]
