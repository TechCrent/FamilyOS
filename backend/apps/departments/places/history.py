"""Has a business or property ever been used? One that has is hidden for good when deleted, never erased.

Asked of every table that points at it, so a new kind of record is covered the day it is added: leaving one out would
erase it together with the place."""

from __future__ import annotations


def has_records(record, *, ignore=()) -> bool:
    """Whether any other record points at this one. `ignore`: model names that only say how it was set up."""
    for rel in record._meta.related_objects:
        model = rel.related_model
        if model.__name__ in ignore:
            continue
        if model._base_manager.filter(**{rel.field.name: record}).exists():
            return True
    return False
