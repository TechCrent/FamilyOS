"""Photos on archive items and family stories.

Up to 10 per record, kept in the order they were added. Each is re-encoded (location and other hidden data are
dropped) into a full-size copy (longest side about 2048) and a small preview for lists. A photo is seen by exactly
those who may see the record it is on: that check runs on every fetch, never on a stored address."""

from __future__ import annotations

import io
import os

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.http import FileResponse

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import services as s
from .models import ArchiveItem, HistoricalAccount, RecordPhoto
from .photos import MAX_PHOTO_PIXELS, PHOTO_TYPES, _retire

MAX_PHOTOS = 10
MAX_BYTES = 10 * 1024 * 1024
FULL_SIDE = 2048
PREVIEW_SIDE = 600
CAPTION_MAX = 200


def can_change(account, fg, record) -> bool:
    """Who adds and removes photos: a story's contributor; an item's contributor or an archive manager."""
    if record.contributor_id == account.id:
        return True
    return isinstance(record, ArchiveItem) and s.can_curate(account, fg)


def _field(record) -> str:
    return "item" if isinstance(record, ArchiveItem) else "story"


def full_allowed(account, fg, record) -> bool:
    """Whether this viewer gets the full-size copy; otherwise only the preview (an item's downloads are off)."""
    return not isinstance(record, ArchiveItem) or record.downloads_allowed or can_change(account, fg, record)


def photos_payload(account, fg, record) -> list:
    full = full_allowed(account, fg, record)
    return [{"id": str(p.id), "caption": p.caption, "position": p.position, "full_available": full}
            for p in getattr(record, "photos").all()]


def _flat(img):
    """JPEG has no transparency: lay it on white."""
    from PIL import Image

    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        base = Image.new("RGB", rgba.size, (255, 255, 255))
        base.paste(rgba, mask=rgba.split()[-1])
        return base
    return img if img.mode in ("RGB", "L") else img.convert("RGB")


def _jpeg(img, side, quality, name):
    img = img.copy()
    img.thumbnail((side, side))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/jpeg")


def reencode(upload, sides=(FULL_SIDE, PREVIEW_SIDE)):
    """Fresh JPEGs, the full-size one first and then the preview; refuses anything that isn't really a photo or is absurdly large."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    from apps.platform.common.images import open_picture

    try:
        upload.seek(0)
        img = open_picture(upload)
        if img.width * img.height > MAX_PHOTO_PIXELS:
            raise ValidationPlatformError("That photo is too large. Use a smaller one.")
        img = _flat(ImageOps.exif_transpose(img))
        return tuple(_jpeg(img, side, 85, "photo.jpg") if side == FULL_SIDE else _jpeg(img, side, 80, "preview.jpg") for side in sides)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValidationPlatformError("That file isn't a photo we can use.") from exc


def _check(upload):
    from apps.departments.documents.lifecycle import inspect_upload

    if upload is None:
        raise ValidationPlatformError("Choose a photo.")
    if os.path.splitext(upload.name or "")[1].lower() not in PHOTO_TYPES:
        raise ValidationPlatformError("A photo must be a JPEG, PNG or WebP image.")
    if upload.size > MAX_BYTES:
        raise ValidationPlatformError("That photo is too large. Use one under 10 MB.")
    inspect_upload(upload)


def _asset(account, fg, clean, name):
    from apps.departments.documents.lifecycle import checksum
    from apps.platform.files.models import FileAsset

    # Not "uploaded by" the person: the generic file route would let them fetch it after losing access to the record.
    return FileAsset.objects.create(family_group=fg, uploaded_by=None, department="D02", original_filename=name,
                                    content_type="image/jpeg", size_bytes=clean.size, checksum_sha256=checksum(clean),
                                    file=clean, storage_backend="local", metadata={"record_photo": True})


def _locked(record):
    return type(record).objects.select_for_update().get(pk=record.pk)


def add_photo(*, account, fg, record, upload, caption="") -> RecordPhoto:
    s._require(can_change(account, fg, record), "Only the one who added this can add photos to it.")
    caption = s._text(caption, "Caption", required=False, maximum=CAPTION_MAX)
    _check(upload)
    full, preview = reencode(upload)
    with transaction.atomic():
        record = _locked(record)
        count = getattr(record, "photos").count()
        if count >= MAX_PHOTOS:
            raise ValidationPlatformError(f"Up to {MAX_PHOTOS} photos can go on one {'item' if _field(record) == 'item' else 'story'}.")
        photo = RecordPhoto.objects.create(**{_field(record): record}, file=_asset(account, fg, full, "photo.jpg"),
                                           preview=_asset(account, fg, preview, "preview.jpg"), caption=caption,
                                           position=count, added_by=account)
    kind = "archive" if _field(record) == "item" else "history"
    s._audit(account, fg, f"{kind}.photo_added", f"Photo added to {record.title}", type(record).__name__, record.id)
    return photo


def remove_photo(*, account, fg, record, photo_id) -> None:
    s._require(can_change(account, fg, record), "Only the one who added this can remove its photos.")
    photo = getattr(record, "photos").filter(id=photo_id).select_related("file", "preview").first() if s._is_uuid(photo_id) else None
    if photo is None:
        raise PermissionDeniedError("Photo not found.")
    with transaction.atomic():
        files = (photo.file, photo.preview)
        photo.delete()
        for i, rest in enumerate(getattr(record, "photos").all()):
            if rest.position != i:
                RecordPhoto.objects.filter(pk=rest.pk).update(position=i)
    for asset in files:
        _retire(asset)
    kind = "archive" if _field(record) == "item" else "history"
    s._audit(account, fg, f"{kind}.photo_removed", f"Photo removed from {record.title}", type(record).__name__, record.id)


def photo_response(*, account, fg, record, photo_id, size="preview") -> FileResponse:
    photo = getattr(record, "photos").filter(id=photo_id).select_related("file", "preview").first() if s._is_uuid(photo_id) else None
    if photo is None:
        raise PermissionDeniedError("Photo not found.")
    asset = photo.file if size == "full" and full_allowed(account, fg, record) else photo.preview
    if asset.is_archived or not asset.file:
        raise PermissionDeniedError("Photo not found.")
    response = FileResponse(asset.file.open("rb"), content_type="image/jpeg")
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Disposition"] = "inline"
    return response

