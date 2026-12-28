"""New versions of the phone apps: the server keeps one build of each app, never an older one."""

from django.conf import settings
from django.db import models

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel


class AppBuild(UUIDPrimaryKeyModel, TimeStampedModel):
    class App(models.TextChoices):
        FAMILY = "family", "FamilyOS"
        CIRCLE = "circle", "Family Circle"
        FAMILYAI = "familyai", "FamilyAI"

    app = models.CharField(max_length=16, choices=App.choices, unique=True)  # one row, and one file, for each app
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
        ordering = ["app"]
