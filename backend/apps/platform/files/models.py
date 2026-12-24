"""Local filesystem file storage foundation.

Future S3-compatible storage should plug into the same abstraction.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models

from apps.platform.common.departments import DEPARTMENT_CHOICES
from apps.platform.common.models import SoftArchiveModel, TimeStampedModel, UUIDPrimaryKeyModel


def file_upload_to(instance: "FileAsset", filename: str) -> str:
    return f"files/{instance.family_group_id or 'platform'}/{uuid.uuid4()}/{filename}"


class FileAsset(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    family_group = models.ForeignKey(
        "families.FamilyGroup",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="file_assets",
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="uploaded_files",
    )
    department = models.CharField(max_length=8, choices=DEPARTMENT_CHOICES, blank=True)
    original_filename = models.CharField(max_length=512)
    content_type = models.CharField(max_length=255, blank=True)
    size_bytes = models.BigIntegerField(default=0)
    checksum_sha256 = models.CharField(max_length=128, blank=True)
    file = models.FileField(upload_to=file_upload_to)
    required_permissions = models.JSONField(default=list, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    storage_backend = models.CharField(max_length=32, default="local")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.original_filename
