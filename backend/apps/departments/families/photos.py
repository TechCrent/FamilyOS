"""Profile photos for family members.

A person sets or removes their own photo. Anyone who can open the family directory of a family the person
belongs to sees it, as they see the person's name; the console sees it too. Stored like other files and
checked the same way as uploads (type, size, contents)."""

from __future__ import annotations

import os

from django.db import transaction

from apps.platform.audit.services import record_audit
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

PHOTO_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
PHOTO_MAX_BYTES = 5 * 1024 * 1024


def _person(account):
    person = getattr(account, "person", None)
    if person is None:
        raise ValidationPlatformError("Your account isn't linked to a person yet.")
    return person


def set_own_photo(*, account, family_group, upload):
    from apps.departments.documents.lifecycle import checksum, inspect_upload
    from apps.platform.files.models import FileAsset

    person = _person(account)
    if upload is None:
        raise ValidationPlatformError("Choose a photo.")
    ext = os.path.splitext(upload.name or "")[1].lower()
    if ext not in PHOTO_TYPES:
        raise ValidationPlatformError("A photo must be a JPEG, PNG or WebP image.")
    if upload.size > PHOTO_MAX_BYTES:
        raise ValidationPlatformError("That photo is too large. Use one under 5 MB.")
    inspect_upload(upload)
    clean = _reencoded(upload)
    digest = checksum(clean)
    with transaction.atomic():
        old = person.photo
        asset = FileAsset.objects.create(family_group=family_group, uploaded_by=account, department="D02",
                                         original_filename="profile-photo.jpg", content_type="image/jpeg",
                                         size_bytes=clean.size, checksum_sha256=digest, file=clean, storage_backend="local")
        person.photo = asset
        person.save(update_fields=["photo", "updated_at"])
        _retire(old)
    record_audit(actor=account, family_group=family_group, department="D02", action="families.photo_changed",
                 object_type="Person", object_id=str(person.id), summary="Changed their profile photo")
    return person


MAX_PHOTO_PIXELS = 40_000_000


def _reencoded(upload):
    """A fresh square-ish JPEG of at most 512 pixels: drops location and other embedded data, and refuses files
    that aren't really images (R3 review)."""
    import io

    from django.core.files.uploadedfile import SimpleUploadedFile
    from PIL import Image, ImageOps, UnidentifiedImageError

    from apps.platform.common.images import open_picture

    try:
        upload.seek(0)
        img = open_picture(upload)
        if img.width * img.height > MAX_PHOTO_PIXELS:
            raise ValidationPlatformError("That photo is too large. Use a smaller one.")
        img = ImageOps.exif_transpose(img)
        img.thumbnail((512, 512))
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=85)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValidationPlatformError("That file isn't a photo we can use.") from exc
    return SimpleUploadedFile("profile-photo.jpg", buf.getvalue(), content_type="image/jpeg")


def _retire(asset) -> None:
    """A replaced or removed photo is archived and its file deleted, so it isn't kept or served."""
    if asset is None:
        return
    asset.is_archived = True
    asset.save(update_fields=["is_archived", "updated_at"])
    try:
        asset.file.delete(save=False)
    except Exception:  # noqa: BLE001 - the record is archived either way
        pass


def remove_own_photo(*, account, family_group):
    person = _person(account)
    if person.photo_id:
        old = person.photo
        person.photo = None
        person.save(update_fields=["photo", "updated_at"])
        _retire(old)
        record_audit(actor=account, family_group=family_group, department="D02", action="families.photo_removed",
                     object_type="Person", object_id=str(person.id), summary="Removed their profile photo")
    return person


def photo_for(*, viewer, family_group, person_id):
    """The person's photo asset, if the viewer may see it: they share this family (or the viewer runs its console)."""
    from apps.departments.families.models import FamilyMembership
    from apps.platform.authz.services import has_active_membership
    from apps.platform.identity.models import Person

    person = Person.objects.filter(id=person_id).select_related("photo").first()
    if person is None or person.photo_id is None:
        raise PermissionDeniedError("No photo.")
    in_family = FamilyMembership.objects.filter(family_group=family_group, person=person, is_archived=False,
                                                status=FamilyMembership.MembershipStatus.ACTIVE).exists()
    viewer_person = getattr(viewer, "person", None)
    may = getattr(viewer, "is_console_holder", False) or (
        viewer_person is not None and has_active_membership(person=viewer_person, family_group=family_group))
    if not (in_family and may):
        raise PermissionDeniedError("No photo.")
    return person.photo
