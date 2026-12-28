"""New versions of the phone apps. The console uploads a file in pieces and publishes it; the phones ask whether there
is a newer one and download it. Only one build of each app is ever kept: publishing deletes the one before."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.text import Truncator

from apps.platform.audit.services import record_audit
from apps.platform.common.exceptions import ValidationPlatformError

from . import apk
from .models import AppBuild

logger = logging.getLogger(__name__)

MAX_SIZE = 300 * 1024 * 1024
MAX_PIECE = 4 * 1024 * 1024  # some console hosts refuse bigger requests
MAX_NOTES = 3000  # the pop-up and the update page scroll
NOTICE_NOTES = 300  # a notification shows only the start


@dataclass(frozen=True)
class PhoneApp:
    package: str
    surface: str  # the kind of sign-in this app uses
    download_name: str


APPS = {
    AppBuild.App.FAMILY.value: PhoneApp("com.familyos.app", "family", "family-app.apk"),
    AppBuild.App.CIRCLE.value: PhoneApp("com.familyos.outsider", "outsider", "circle.apk"),
    AppBuild.App.FAMILYAI.value: PhoneApp("com.familyos.ai", "familyai", "familyai.apk"),
}
BY_SURFACE = {a.surface: name for name, a in APPS.items()}
_UPLOAD = re.compile(rf"({'|'.join(APPS)})-(\d{{1,10}})-[0-9a-f]{{32}}", re.ASCII)


def _folder() -> Path:
    return Path(settings.MEDIA_ROOT) / "app-builds"


def _incoming() -> Path:
    return _folder() / "incoming"


def _label(app: str) -> str:
    return AppBuild.App(app).label


# ---------------------------------------------------------------- what the phones ask


def current(app: str) -> AppBuild | None:
    build = AppBuild.objects.filter(app=app).first()
    return build if build is not None and path_of(build).is_file() else None


def path_of(build: AppBuild) -> Path:
    return _folder() / build.file_name


def describe(build: AppBuild) -> dict:
    return {"app": build.app, "version_code": build.version_code, "version": build.version_name, "notes": build.notes,
            "size": build.size, "sha256": build.sha256, "published_at": build.published_at}


def newer_than(app: str, version_code: int) -> dict | None:
    build = current(app)
    return describe(build) if build is not None and build.version_code > version_code else None


# ---------------------------------------------------------------- uploading, a piece at a time


def _app(name) -> str:
    if name not in APPS:
        raise ValidationPlatformError("Choose which app this is.")
    return name


def start_upload(*, app, size) -> str:
    app = _app(app)
    if isinstance(size, bool) or not isinstance(size, int) or not 0 < size <= MAX_SIZE:
        raise ValidationPlatformError(f"The file must be under {MAX_SIZE // (1024 * 1024)} MB.")
    _incoming().mkdir(parents=True, exist_ok=True)
    for left in _incoming().glob(f"{app}-*.part"):  # an upload given up on
        left.unlink(missing_ok=True)
    upload_id = f"{app}-{size}-{uuid.uuid4().hex}"
    (_incoming() / f"{upload_id}.part").touch()
    return upload_id


def _upload(upload_id) -> tuple[str, int, Path]:
    match = _UPLOAD.fullmatch(upload_id if isinstance(upload_id, str) else "")
    path = _incoming() / f"{upload_id}.part" if match else None
    if match is None or not path.is_file():
        raise ValidationPlatformError("That upload has ended. Start it again.")
    return match[1], int(match[2]), path


def add_piece(*, upload_id, offset: int, piece) -> int:
    """Adds one piece at the end. Returns how much is here, so a piece whose answer was lost isn't added twice."""
    _app_name, size, path = _upload(upload_id)
    if piece is None or piece.size > MAX_PIECE:
        raise ValidationPlatformError("That piece of the file is too big.")
    here = path.stat().st_size
    if offset != here:
        return here
    if here + piece.size > size:
        raise ValidationPlatformError("The file is bigger than it said. Start the upload again.")
    with open(path, "r+b") as out:  # at its own place, so the same piece arriving twice at once changes nothing
        out.seek(offset)
        for chunk in piece.chunks():
            out.write(chunk)
    return here + piece.size


def _digest(path: Path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def publish(*, actor, upload_id, notes: str = "") -> AppBuild:
    app, size, path = _upload(upload_id)
    if path.stat().st_size != size:
        raise ValidationPlatformError("The upload isn't finished yet.")
    notes = notes.strip() if isinstance(notes, str) else ""
    if len(notes) > MAX_NOTES:
        raise ValidationPlatformError(f"Keep what's new under {MAX_NOTES} characters.")
    try:
        found = apk.read(path)
    except apk.NotAnApp as exc:
        path.unlink(missing_ok=True)
        raise ValidationPlatformError(str(exc)) from exc
    if found.package != APPS[app].package:
        path.unlink(missing_ok=True)
        raise ValidationPlatformError(f"That file isn't {_label(app)}. Choose the right one.")
    if not found.signer:
        path.unlink(missing_ok=True)
        raise ValidationPlatformError("That file isn't signed, so phones would refuse it.")
    digest = _digest(path)
    file_name = f"{app}-{found.version_code}-{digest[:12]}.apk"
    try:
        with transaction.atomic():
            before = AppBuild.objects.select_for_update().filter(app=app).first()
            missing = before is not None and not path_of(before).is_file()  # the same build may be put back
            if before is not None and found.version_code < before.version_code + (0 if missing else 1):
                raise ValidationPlatformError(f"Version {before.version_name} (build {before.version_code}) is already out. "
                                              "Upload a newer build.")
            if before is not None and found.signer != before.signer:
                raise ValidationPlatformError("That file is signed with a different key, so phones would refuse it. Nothing changed.")
            build, _ = AppBuild.objects.update_or_create(app=app, defaults={
                "version_code": found.version_code, "version_name": found.version_name[:40], "notes": notes,
                "file_name": file_name, "size": size, "sha256": digest, "signer": found.signer,
                "published_at": timezone.now(), "published_by": actor})
            record_audit(department="D20", action="app_build.published", actor=actor, object_type="AppBuild",
                         object_id=str(build.id), summary=f"Published {_label(app)} {found.version_name} (build {found.version_code})",
                         metadata={"app": app, "version_code": found.version_code, "sha256": digest})
            os.replace(path, _folder() / file_name)
    except ValidationPlatformError:
        path.unlink(missing_ok=True)
        raise
    _delete_older(app)
    _tell_people(build)
    return build


def _delete_older(app: str) -> None:
    """Only the newest build stays on the server."""
    with transaction.atomic():
        # Held while it deletes: if someone else has published since, theirs is the one to keep.
        keep = AppBuild.objects.select_for_update().get(app=app).file_name
        old = [f for f in _folder().glob(f"{app}-*.apk") if f.name != keep]
        if app == AppBuild.App.CIRCLE and (first := legacy_circle_file()):
            old.append(first)
        for f in old:
            try:
                f.unlink(missing_ok=True)
            except OSError:
                logger.exception("An older app build couldn't be deleted: %s", f.name)


def legacy_circle_file() -> Path | None:
    """The Circle file put on the server by hand before builds were published here (CIRCLE_APP_FILE). It is ours to
    delete only inside the uploads folder."""
    path = getattr(settings, "CIRCLE_APP_FILE", "") or ""
    if not path or not os.path.isfile(path):
        return None
    return Path(path) if Path(path).resolve().is_relative_to(Path(settings.MEDIA_ROOT).resolve()) else None


# ---------------------------------------------------------------- telling people


def _tell_people(build: AppBuild) -> int:
    """Everyone signed in to that app now. Someone who isn't sees it when they check."""
    from apps.platform.authn.models import AuthSession
    from apps.platform.notifications.models import Notification
    from apps.platform.notifications.services import create_notification

    sessions = (AuthSession.objects.filter(Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now()), is_active=True,
                                           surface=APPS[build.app].surface, account__is_active=True)
                .select_related("account", "family_group", "parent__family_group").order_by("-last_activity_at"))
    # A notice about a version that is no longer there helps nobody.
    (Notification.objects.filter(source_object_type="AppUpdate", source_object_id=build.app,
                                 status__in=[*Notification.UNREAD, Notification.Status.READ])
     .update(status=Notification.Status.DISMISSED))
    told = set()
    for session in sessions:
        if session.account_id in told:
            continue
        told.add(session.account_id)
        family = session.family_group or (session.parent.family_group if session.parent_id else None)
        try:
            with transaction.atomic():
                create_notification(recipient=session.account, department="D20", family_group=family,
                                    title=f"{_label(build.app)} update: version {build.version_name}".strip(), body=Truncator(build.notes).chars(NOTICE_NOTES),
                                    locked_preview=f"{_label(build.app)} {build.version_name}".strip() + " is ready", source_object_type="AppUpdate", source_object_id=build.app,
                                    tag=Notification.Tag.PRIVATE, dedupe=True)
        except Exception:  # noqa: BLE001 - one person's notice must not undo a published update
            logger.exception("An update notice couldn't be made")
    return len(told)
