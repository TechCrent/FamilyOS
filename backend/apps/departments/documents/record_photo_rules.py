"""Photos added to places (properties, businesses and households): kept small, and only so many on each, so a building
site's photos can't fill the disk. Papers are never touched: a scan must stay exactly as it was added. Records whose photos may
be proof (welfare cases, tasks, claims) don't opt in."""

from __future__ import annotations

import os

from apps.platform.common.exceptions import ValidationPlatformError

from .models import Document, DocumentLink

PHOTO = "photo"
PLACE_PHOTOS = 40


def _photos_on(spec, family_group, record_id) -> int:
    return (DocumentLink.objects.filter(family_group=family_group, record_type=spec.record_type, record_id=str(record_id), kind=PHOTO)
            .exclude(document__status=Document.Status.DISPOSED).count())


def check_room(spec, family_group, record_id, kind: str) -> None:
    if kind == PHOTO and spec.photo_limit and _photos_on(spec, family_group, record_id) >= spec.photo_limit:
        raise ValidationPlatformError(f"Up to {spec.photo_limit} photos can go here. Remove one first.")


def check_room_again(spec, record, family_group, record_id, kind: str) -> None:
    """Inside the transaction, on the locked record: two photos added at once can't both take the last place."""
    if kind == PHOTO and spec.photo_limit:
        type(record).objects.select_for_update(of=("self",)).filter(pk=record.pk).first()
        check_room(spec, family_group, record_id, kind)


def smaller(spec, upload, kind: str):
    """The photo at a sensible size, without its location. Papers come back as they were."""
    from apps.departments.families.photos import PHOTO_TYPES
    from apps.departments.families.record_photos import FULL_SIDE, reencode

    from .lifecycle import inspect_upload
    from .services import _validate_file

    name, ext = os.path.splitext(os.path.basename(getattr(upload, "name", "") or ""))
    if kind != PHOTO or not spec.photo_limit:
        return upload
    if ext.lower() not in PHOTO_TYPES:  # other pictures can't be made smaller here, and would keep the place they were taken
        raise ValidationPlatformError("A photo must be a JPEG, PNG or WebP picture.")
    _validate_file(upload)
    inspect_upload(upload)  # the file as it came, before it is opened
    full = reencode(upload, sides=(FULL_SIDE,))[0]
    full.name = f"{name or 'photo'}.jpg"
    return full
