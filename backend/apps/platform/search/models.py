"""Derived, rebuildable search index.

Not an authoritative source of truth.
Permission must be rechecked before returning results.
Semantic search deferred until a safe implementation exists.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.departments import DEPARTMENT_CHOICES
from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel


class SearchIndexEntry(UUIDPrimaryKeyModel, TimeStampedModel):
    family_group = models.ForeignKey(
        "families.FamilyGroup",
        on_delete=models.CASCADE,
        related_name="search_index_entries",
    )
    department = models.CharField(max_length=8, choices=DEPARTMENT_CHOICES, db_index=True)
    object_type = models.CharField(max_length=128, db_index=True)
    object_id = models.CharField(max_length=64, db_index=True)
    title = models.CharField(max_length=512)
    body = models.TextField(blank=True)
    # Indexed text used for matching; may omit sensitive fields.
    indexed_text = models.TextField()
    required_permissions = models.JSONField(default=list, blank=True)
    is_restricted = models.BooleanField(
        default=False,
        help_text="If true, existence must not leak via counts/snippets without permission.",
    )
    metadata = models.JSONField(default=dict, blank=True)
    indexed_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["family_group", "department", "object_type", "object_id"],
                name="uniq_search_index_object",
            )
        ]
        indexes = [
            models.Index(fields=["family_group", "department"]),
        ]


class SavedSearch(UUIDPrimaryKeyModel, TimeStampedModel):
    account = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="saved_searches",
    )
    name = models.CharField(max_length=255)
    query = models.CharField(max_length=512)
    filters = models.JSONField(default=dict, blank=True)
    # Sharing a saved search does not grant access to its results.
    is_shared = models.BooleanField(default=False)


class SearchHistoryEntry(UUIDPrimaryKeyModel, TimeStampedModel):
    account = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="search_history",
    )
    query = models.CharField(max_length=512)
    filters = models.JSONField(default=dict, blank=True)
    result_count_visible = models.PositiveIntegerField(default=0)
