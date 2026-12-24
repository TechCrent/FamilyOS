"""Shared abstract model foundations."""

from __future__ import annotations

import uuid

from django.db import models


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class UUIDPrimaryKeyModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    class Meta:
        abstract = True


class SoftArchiveModel(models.Model):
    """Archival without silent deletion of consequential history."""

    is_archived = models.BooleanField(default=False, db_index=True)
    archived_at = models.DateTimeField(null=True, blank=True)
    archive_reason = models.TextField(blank=True)

    class Meta:
        abstract = True


class DepartmentScopedModel(models.Model):
    """Records owned by a specific department (canonical D01–D20)."""

    owning_department = models.CharField(max_length=8, db_index=True)

    class Meta:
        abstract = True


class FamilyScopedModel(models.Model):
    """Records that belong to a specific family group."""

    family_group = models.ForeignKey(
        "families.FamilyGroup",
        on_delete=models.PROTECT,
        related_name="%(app_label)s_%(class)s_set",
    )

    class Meta:
        abstract = True
