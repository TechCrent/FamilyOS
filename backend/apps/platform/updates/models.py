"""New versions of the phone apps: the server keeps the newest build of each app, never an older one.
There is one file for each kind of phone (64-bit and 32-bit)."""

from django.conf import settings
from django.db import models

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel


class AppBuild(UUIDPrimaryKeyModel, TimeStampedModel):
    class App(models.TextChoices):
        FAMILY = "family", "FamilyOS"
        CIRCLE = "circle", "Family Circle"
        FAMILYAI = "familyai", "FamilyAI"

    class Abi(models.TextChoices):
        ARM64 = "arm64-v8a", "64-bit"
        ARM32 = "armeabi-v7a", "32-bit"

    app = models.CharField(max_length=16, choices=App.choices)
    abi = models.CharField(max_length=16, choices=Abi.choices, default=Abi.ARM64)  # the kind of phone this file is for
    # False while it waits for the other kind's file of the same version: nobody is offered it until both are here.
    live = models.BooleanField(default=True)
    version_code = models.PositiveIntegerField()
    version_name = models.CharField(max_length=40, blank=True)
    notes = models.CharField(max_length=3000, blank=True)
    file_name = models.CharField(max_length=120)
    size = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    signer = models.CharField(max_length=64)  # phones only take an update signed with the same key
    published_at = models.DateTimeField()
    published_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["app", "abi"]
        constraints = [models.UniqueConstraint(fields=["app", "abi", "live"], name="one_build_per_app_kind_and_state")]
