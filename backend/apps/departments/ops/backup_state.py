"""What the console says about the nightly backups. It believes the bucket, not only our own notes: a copy counts as safe
only when it was opened and checked after uploading AND is in the storage now. When the storage can't be asked, it says
so; it never turns that into "failed" or "fine"."""

from __future__ import annotations

import datetime

from botocore.exceptions import BotoCoreError, ClientError
from django.core.cache import cache
from django.utils import timezone

from . import offsite
from .models import BackupRun

GRACE = datetime.timedelta(hours=1)  # a run that started on time may still be busy
_CACHE_KEY = "ops:backup-files"
_KEEP_SECONDS, _KEEP_ERROR_SECONDS = 120, 30
_NAMES = {BackupRun.Kind.DATABASE: "Database", BackupRun.Kind.STORAGE: "Uploaded files"}
# Worst first. "unknown" and "none" need attention, but are not called failures.
_ORDER = ("missing", "failed", "late", "none", "unknown", "ok")


def bucket_files(*, fresh: bool = False) -> dict | None:
    """Each file in the bucket by its label, with its size; None when the storage can't be asked. Kept for two minutes."""
    found = None if fresh else cache.get(_CACHE_KEY)
    if found is None:
        try:
            store = offsite.store(quick=True)
            found = {"files": {offsite.label(f["Key"]): f["Size"] for kind in _NAMES for f in offsite.listing(store, kind)}}
        except (BotoCoreError, ClientError, ValueError):
            found = {"files": None}
        cache.set(_CACHE_KEY, found, _KEEP_ERROR_SECONDS if found["files"] is None else _KEEP_SECONDS)
    return found["files"]


def _part(kind, files: dict | None, now: datetime.datetime) -> dict:
    rows = offsite.nightly().filter(kind=kind).order_by("-started_at")
    good = rows.filter(status__in=offsite.GOOD).first()
    failed = rows.filter(status=BackupRun.Status.FAILED).first()
    confirmed = offsite.confirmed_at(good) if good else None
    if good and files is not None and good.location not in files:
        state, line = "missing", "The newest copy is no longer in the backup storage."
    elif failed and (confirmed is None or failed.started_at > confirmed):
        state, line = "failed", failed.notes
    elif good is None:
        state, line = "none", "No copy has been made yet."
    elif confirmed < offsite.last_slot(now - GRACE):
        state, line = "late", "Last night's copy wasn't made."
    elif files is None:
        state, line = "unknown", "The backup storage didn't answer just now, so the copy couldn't be seen."
    elif confirmed - good.created_at > datetime.timedelta(minutes=1) and kind == BackupRun.Kind.STORAGE:
        state, line = "ok", "In the backup storage, opened and checked. No file had changed at the last nightly check, so no new copy was needed."
    else:
        state, line = "ok", "In the backup storage, opened and checked."
    return {"key": kind.value, "name": _NAMES[kind], "state": state, "line": line,
            "copied_at": good.started_at if good else None, "confirmed_at": confirmed,
            "restore_tested": bool(good and good.status == BackupRun.Status.RESTORE_TESTED),
            "size": files.get(good.location) if good and files else None}


def current(now: datetime.datetime | None = None) -> dict:
    if not offsite.configured():
        return {"set_up": False, "state": "off", "parts": []}
    now, files = now or timezone.now(), bucket_files()
    parts = [_part(kind, files, now) for kind in _NAMES]
    if any(p["state"] == "missing" for p in parts):  # a copy made in the last two minutes isn't in the list we kept
        files = bucket_files(fresh=True)
        parts = [_part(kind, files, now) for kind in _NAMES]
    return {"set_up": True, "state": min((p["state"] for p in parts), key=_ORDER.index), "parts": parts}


def kept(row: BackupRun) -> bool | None:
    """Is this row's file in the storage now? None when that can't be known, or the row isn't a nightly copy."""
    if not offsite.configured() or row.recorded_by_id or row.status not in offsite.GOOD or not row.location.startswith(offsite.label("")):
        return None
    files = bucket_files()
    return None if files is None else row.location in files
