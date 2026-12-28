"""New versions of the phone apps. The console uploads a file in pieces and publishes it; the phones ask whether there
is a newer one and download it. Each app has one file for each kind of phone (64-bit and 32-bit). A new version
waits, unannounced, until both files of the same version are here; then both go out together and the older ones are
deleted: only the newest build of each app is kept."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings
from django.db import connection, transaction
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
ROOM_LEFT = 20 * 1024 * 1024  # kept free for the database and the other uploads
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
ABIS = tuple(a.value for a in AppBuild.Abi)
DEFAULT_ABI = AppBuild.Abi.ARM64.value  # what a phone that doesn't say gets: builds before 0.57.0 never say
_UPLOAD = re.compile(rf"({'|'.join(APPS)})-(?:({'|'.join(ABIS)})-)?(\d{{1,10}})-[0-9a-f]{{32}}", re.ASCII)


def _folder() -> Path:
    return Path(settings.MEDIA_ROOT) / "app-builds"


def _incoming() -> Path:
    return _folder() / "incoming"


def _label(app: str) -> str:
    return AppBuild.App(app).label


# ---------------------------------------------------------------- what the phones ask


def phone_abi(asked) -> str | None:
    """The kind a phone asked for: the 64-bit one when it said nothing, and None for a kind we don't make."""
    if asked in (None, ""):
        return DEFAULT_ABI
    return asked if asked in ABIS else None


def current(app: str, abi: str = DEFAULT_ABI) -> AppBuild | None:
    """The file phones are offered now, for that kind of phone."""
    build = AppBuild.objects.filter(app=app, abi=abi, live=True).first()
    return build if build is not None and path_of(build).is_file() else None


def path_of(build: AppBuild) -> Path:
    return _folder() / build.file_name


def describe(build: AppBuild) -> dict:
    return {"app": build.app, "abi": build.abi, "kind": AppBuild.Abi(build.abi).label, "version_code": build.version_code,
            "version": build.version_name, "notes": build.notes, "size": build.size, "sha256": build.sha256,
            "published_at": build.published_at}


def newer_than(app: str, version_code: int, abi=None) -> dict | None:
    kind = phone_abi(abi)
    build = current(app, kind) if kind else None
    return describe(build) if build is not None and build.version_code > version_code else None


def _next_update_needs() -> int | None:
    """Room the biggest app's next pair of files will need beside the ones out now, judged by today's files. A file already
    waiting is here, so it isn't counted again. None before anything was uploaded."""
    needs: dict[str, int] = {}
    rows = list(AppBuild.objects.all())
    waiting = {(r.app, r.abi) for r in rows if not r.live}
    for r in rows:
        if r.live and (r.app, r.abi) not in waiting:
            needs[r.app] = needs.get(r.app, 0) + r.size
    return max(needs.values()) + ROOM_LEFT if needs else None


def room() -> dict:
    """For the console: the uploads disk as it is now, how much of it the app files use, and what an update will need."""
    folder = _folder()
    folder.mkdir(parents=True, exist_ok=True)
    usage = shutil.disk_usage(folder)
    used = sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())
    return {"total": usage.total, "free": usage.free, "apps": used, "wanted": _next_update_needs(), "spare": ROOM_LEFT}


def status(app: str) -> dict:
    """For the console: what is out for each kind of phone, what waits, and in words what is still missing."""
    rows = list(AppBuild.objects.filter(app=app))
    out = {r.abi: describe(r) for r in rows if r.live}
    waiting = {r.abi: describe(r) for r in rows if not r.live}
    kinds = {a.value: a.label for a in AppBuild.Abi}
    if waiting:
        one = next(iter(waiting.values()))
        lacking = [kinds[a] for a in ABIS if a not in waiting]
        words = (f"Version {one['version']} (build {one['version_code']}) is not out yet. Still needed: the {' and '.join(lacking)} file. "
                 "Phones are told when both are here." if lacking else "Both files are here.")
    elif not out:
        words = "Nothing uploaded yet. Upload a 64-bit file and a 32-bit file."
    elif len(out) == len(ABIS):
        words = f"Version {next(iter(out.values()))['version']} is out for 64-bit and 32-bit phones."
    else:
        have = next(iter(out.values()))
        lacking = [kinds[a] for a in ABIS if a not in out]
        words = (f"Version {have['version']} is out for {kinds[have['abi']]} phones only. {' and '.join(lacking)} phones get "
                 "nothing until a newer version has both files.")
    return {"app": app, "name": _label(app), "live": {a: out.get(a) for a in ABIS}, "waiting": {a: waiting.get(a) for a in ABIS},
            "summary": words, "build": out.get(DEFAULT_ABI)}


# ---------------------------------------------------------------- uploading, a piece at a time


def _app(name) -> str:
    if name not in APPS:
        raise ValidationPlatformError("Choose which app this is.")
    return name


def _abi(name) -> str:
    if name not in ABIS:
        raise ValidationPlatformError("Choose which kind of phone this file is for: 64-bit or 32-bit.")
    return name


def _megabytes(n: int) -> int:
    return max(1, round(n / 1024 / 1024))


def _check_room(size: int, here: Path | None = None) -> None:
    """The uploads disk is small: say so plainly instead of failing half way through. What the other uploads
    in progress will still need is counted too."""
    still = 0
    for part in _incoming().glob("*.part"):
        match = _UPLOAD.fullmatch(part.stem)
        if match and part != here:
            still += max(int(match[3]) - part.stat().st_size, 0)
    free = shutil.disk_usage(_folder()).free - still
    if free < size + ROOM_LEFT:
        raise ValidationPlatformError(
            f"There isn't room on the server for this {_megabytes(size)} MB file. It needs {_megabytes(size + ROOM_LEFT)} MB free "
            f"and {_megabytes(max(free, 0))} MB is free. The older files are only removed once both new files are in, so a new "
            "pair needs room beside the old one. Nothing was changed.")


def start_upload(*, app, abi, size) -> str:
    app, abi = _app(app), _abi(abi)
    if isinstance(size, bool) or not isinstance(size, int) or not 0 < size <= MAX_SIZE:
        raise ValidationPlatformError(f"The file must be under {MAX_SIZE // (1024 * 1024)} MB.")
    _incoming().mkdir(parents=True, exist_ok=True)
    for left in (*_incoming().glob(f"{app}-{abi}-*.part"), *(_incoming().glob(f"{app}-[0-9]*.part") if abi == DEFAULT_ABI else ())):
        left.unlink(missing_ok=True)  # an upload given up on
    _check_room(size)
    upload_id = f"{app}-{abi}-{size}-{uuid.uuid4().hex}"
    (_incoming() / f"{upload_id}.part").touch()
    return upload_id


def _upload(upload_id) -> tuple[str, str, int, Path]:
    match = _UPLOAD.fullmatch(upload_id if isinstance(upload_id, str) else "")
    path = _incoming() / f"{upload_id}.part" if match else None
    if match is None or not path.is_file():
        raise ValidationPlatformError("That upload has ended. Start it again.")
    return match[1], match[2] or DEFAULT_ABI, int(match[3]), path


def add_piece(*, upload_id, offset: int, piece) -> int:
    """Adds one piece at the end. Returns how much is here, so a piece whose answer was lost isn't added twice."""
    _app_name, _abi_name, size, path = _upload(upload_id)
    if piece is None or piece.size > MAX_PIECE:
        raise ValidationPlatformError("That piece of the file is too big.")
    here = path.stat().st_size
    if offset != here:
        return here
    if here + piece.size > size:
        raise ValidationPlatformError("The file is bigger than it said. Start the upload again.")
    try:
        with open(path, "r+b") as out:  # at its own place, so the same piece arriving twice at once changes nothing
            out.seek(offset)
            for chunk in piece.chunks():
                out.write(chunk)
    except OSError as exc:
        path.unlink(missing_ok=True)
        logger.exception("An app file couldn't be written")
        raise ValidationPlatformError("The server has no room left for this file. Nothing was changed.") from exc
    return here + piece.size


def _digest(path: Path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _lock(app: str) -> None:
    """One publish of an app at a time. On Postgres a lock on rows can't see rows another transaction is still adding, so
    this takes a lock for the app itself, held until the transaction ends. SQLite has one writer at a time anyway."""
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", [f"app-build:{app}"])


def _refuse(path: Path, words: str):
    path.unlink(missing_ok=True)
    raise ValidationPlatformError(words)


def publish(*, actor, upload_id, notes: str = "") -> AppBuild:
    """Keeps the file for its kind of phone. It is only announced once the other kind's file of the same version is
    here too (see `status`); until then the files phones get now are untouched."""
    app, abi, size, path = _upload(upload_id)
    if path.stat().st_size != size:
        raise ValidationPlatformError("The upload isn't finished yet.")
    notes = notes.strip() if isinstance(notes, str) else ""
    if len(notes) > MAX_NOTES:
        raise ValidationPlatformError(f"Keep what's new under {MAX_NOTES} characters.")
    try:
        found = apk.read(path)
    except apk.NotAnApp as exc:
        _refuse(path, str(exc))
    if found.package != APPS[app].package:
        _refuse(path, f"That file isn't {_label(app)}. Choose the right one.")
    if not found.signer:
        _refuse(path, "That file isn't signed, so phones would refuse it.")
    if found.abi != abi:
        _refuse(path, f"That is a {apk.KINDS[found.abi]} file, but you put it in the {apk.KINDS[abi]} place. Nothing changed. "
                      f"Upload it in the {apk.KINDS[found.abi]} place.")
    digest = _digest(path)
    file_name = f"{app}-{abi}-{found.version_code}-{digest[:12]}.apk"
    try:
        with transaction.atomic():
            build, released, gone = _keep(app, abi, found, notes, actor, file_name, digest, size)
            os.replace(path, _folder() / file_name)
    except ValidationPlatformError:
        path.unlink(missing_ok=True)
        raise
    _delete_older(app, also=gone)
    if released:
        _tell_people(build)
    return build


def _keep(app, abi, found, notes, actor, file_name, digest, size):
    """Inside the transaction. Returns the row, whether this made a new version go out, and files to delete after."""
    _lock(app)
    rows = list(AppBuild.objects.select_for_update().filter(app=app))
    live = [r for r in rows if r.live]
    waiting = {r.abi: r for r in rows if not r.live}
    here = next((r for r in live if r.abi == abi), None)
    put_back = here is not None and not path_of(here).is_file() and found.version_code == here.version_code  # the same build again
    newest = max((r.version_code for r in live), default=0)
    if found.version_code <= newest and not put_back:
        raise ValidationPlatformError(f"Version {live[0].version_name} (build {newest}) is already out. Upload a newer build.")
    other = waiting.get(next(a for a in ABIS if a != abi))
    known = live[0].signer if live else other.signer if other else found.signer
    if found.signer != known:
        raise ValidationPlatformError("That file is signed with a different key, so phones would refuse it. Nothing changed.")
    fields = {"version_code": found.version_code, "version_name": found.version_name[:40], "notes": notes, "file_name": file_name,
              "size": size, "sha256": digest, "signer": found.signer, "published_at": timezone.now(), "published_by": actor}
    gone: list[str] = []
    if put_back:
        for key, value in fields.items():
            setattr(here, key, value)
        here.save()
        return here, False, gone
    if other is not None and other.version_code != found.version_code:
        if other.version_code > found.version_code:
            raise ValidationPlatformError(f"The {apk.KINDS[other.abi]} file waiting is for a newer build ({other.version_code}). "
                                          "Upload this one again for the same build, or both again.")
        gone.append(other.file_name)  # it was for an older build that never went out
        other.delete()
        other = None
    if waiting.get(abi) is not None:
        gone.append(waiting[abi].file_name)  # replaced
    build, _ = AppBuild.objects.update_or_create(app=app, abi=abi, live=False, defaults=fields)
    record_audit(department="D20", action="app_build.uploaded", actor=actor, object_type="AppBuild", object_id=str(build.id),
                 summary=f"Uploaded the {apk.KINDS[abi]} file of {_label(app)} {found.version_name} (build {found.version_code})",
                 metadata={"app": app, "abi": abi, "version_code": found.version_code, "sha256": digest})
    if other is None:
        return build, False, gone
    gone += [r.file_name for r in live]
    AppBuild.objects.filter(pk__in=[r.pk for r in live]).delete()  # the older version goes out of use as the new one starts
    both = AppBuild.objects.filter(app=app, live=False)
    both.update(live=True, published_at=timezone.now(), published_by=actor, notes=notes or other.notes)
    record_audit(department="D20", action="app_build.published", actor=actor, object_type="AppBuild", object_id=str(build.id),
                 summary=f"Published {_label(app)} {found.version_name} (build {found.version_code}) for both kinds of phone",
                 metadata={"app": app, "version_code": found.version_code, "sha256": digest})
    build.refresh_from_db()
    return build, True, gone


def _delete_older(app: str, also=()) -> None:
    """Only the newest build stays on the server: what is live, and what waits for its partner."""
    with transaction.atomic():
        _lock(app)
        # Held while it deletes: if someone else has published since, theirs is the ones to keep.
        keep = {r.file_name for r in AppBuild.objects.select_for_update().filter(app=app)}
        old = [f for f in _folder().glob(f"{app}-*.apk") if f.name not in keep]
        old += [_folder() / name for name in also if name not in keep]
        if app == AppBuild.App.CIRCLE and AppBuild.objects.filter(app=app, live=True).exists() and (first := legacy_circle_file()):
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
