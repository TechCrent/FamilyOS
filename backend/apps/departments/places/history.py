"""Has a business or property ever been used? One that has is hidden for good when deleted, never erased.

Asked of every table that points at it, so a new kind of record is covered the day it is added: leaving one out would
erase it together with the place."""

from __future__ import annotations


def _has_marks(record) -> bool:
    """Money marked as this place's (or a part's of it) is a real record: a place with any mark is never erased. Marks point at a place by
    its id (no foreign key), so the related tables above don't see them."""
    from apps.departments.finance.models_marks import MoneyMark

    kind = {"Business": "business", "Property": "property", "Deal": "deal"}.get(type(record).__name__)
    if kind is None:
        return False
    if MoneyMark.objects.filter(target_type=kind, target_id=record.id).exists():
        return True
    if kind == "property":
        parts = record.components.values_list("id", flat=True)
        return MoneyMark.objects.filter(target_type="part", target_id__in=list(parts)).exists()
    return False


def has_records(record, *, ignore=()) -> bool:
    """Whether any other record points at this one. `ignore`: model names that only say how it was set up."""
    if _has_marks(record):
        return True
    for rel in record._meta.related_objects:
        model = rel.related_model
        if model.__name__ in ignore:
            continue
        if model._base_manager.filter(**{rel.field.name: record}).exists():
            return True
    return False
