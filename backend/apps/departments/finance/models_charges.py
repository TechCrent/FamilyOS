"""Banks and mobile money providers, and what they charge to move money."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel


class ChargeProvider(UUIDPrimaryKeyModel, TimeStampedModel):
    """`rates`: {movement: [{up_to, flat, percent, min, max}]}, see charges.py. A family's own list, or only one book's (`entity`)."""

    class Kind(models.TextChoices):
        BANK = "bank", "Bank"
        MOBILE = "mobile", "Mobile money"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    entity = models.ForeignKey("finance.FinancialEntity", null=True, blank=True, on_delete=models.CASCADE, related_name="charge_providers")
    slug = models.CharField(max_length=32, blank=True)  # one the app started with; never made again once removed
    name = models.CharField(max_length=80)
    kind = models.CharField(max_length=8, choices=Kind.choices)
    rates = models.JSONField(default=dict, blank=True)
    source = models.CharField(max_length=160, blank=True)  # where the starting charges came from
    checked = models.BooleanField(default=True)  # False: not from the provider itself, so someone should check them
    is_archived = models.BooleanField(default=False)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["family_group", "slug"], condition=~Q(slug=""), name="one_starting_provider_each"),
        ]

    def __str__(self):
        return self.name
