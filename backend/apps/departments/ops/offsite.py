"""The nightly backup the server makes by itself, to any storage with an S3 address (docs/backup-recovery.md).

Two files: the database, and the uploaded files. Each is encrypted with gpg before it leaves the server, uploaded,
downloaded again, and opened to prove it is good. Only then is it recorded in Operations as verified. Any computer with
gpg and the passphrase can open them; nothing here is needed to restore.
"""

from __future__ import annotations

import datetime
import hashlib
import hmac
import os
import subprocess
import tempfile
from contextlib import contextmanager
from itertools import pairwise
from pathlib import Path
from zoneinfo import ZoneInfo

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings
from django.db import connection
from django.utils import timezone

from apps.platform.files.models import FileAsset

from . import services
from .models import BackupRun

MIN_TABLES = 20
RESTORE_DB = "familyos_restore_test"
NOT_COPIED = "app-builds"  # the phone apps: most of the disk, and they can be built and uploaded again
_LOCK_ID = 7_202_612_26
GOOD = (BackupRun.Status.VERIFIED, BackupRun.Status.RESTORE_TESTED)
_FOLDER = {BackupRun.Kind.DATABASE: "database", BackupRun.Kind.STORAGE: "uploads"}
KINDS = tuple(_FOLDER)
_ENDING = {BackupRun.Kind.DATABASE: ".dump.gpg", BackupRun.Kind.STORAGE: ".tar.gpg"}


class OffsiteError(Exception):
    """A step failed. The message is safe to show: it never holds a key or a program's own output."""


def configured() -> bool:
    return all((settings.BACKUP_S3_ENDPOINT, settings.BACKUP_S3_BUCKET, settings.BACKUP_S3_KEY_ID,
                settings.BACKUP_S3_SECRET, settings.BACKUP_PASSPHRASE))


def last_slot(now: datetime.datetime) -> datetime.datetime:
    """The last BACKUP_TIME at or before this time, in the family's time zone."""
    zone = ZoneInfo(settings.HOME_TIME_ZONE)
    hour, minute = settings.BACKUP_TIME
    today = now.astimezone(zone).date()
    slot = datetime.datetime.combine(today, datetime.time(hour, minute), tzinfo=zone)
    if slot > now:
        slot = datetime.datetime.combine(today - datetime.timedelta(days=1), datetime.time(hour, minute), tzinfo=zone)
    return slot


def nightly():
    """The rows this file wrote. Rows people write down by hand are never counted as nightly copies."""
    return BackupRun.objects.filter(location__startswith=label(""), recorded_by__isnull=True)


def confirmed_at(row: BackupRun) -> datetime.datetime:
    """When the copy was last known to match the live data. Unchanged uploads aren't copied again; the row's updated_at
    moves on instead."""
    return row.updated_at if row.kind == BackupRun.Kind.STORAGE else row.started_at


def due(now: datetime.datetime | None = None) -> list:
    """The kinds with no good copy (or, for uploads, no "nothing has changed") since the last BACKUP_TIME."""
    slot, waiting = last_slot(now or timezone.now()), []
    for kind in _FOLDER:
        good = nightly().filter(kind=kind, status__in=GOOD).order_by("-started_at").first()
        if good is None or confirmed_at(good) < slot:
            waiting.append(kind)
    return waiting


# ---- one at a time ------------------------------------------------------------------


@contextmanager
def only_one():
    """While a new version starts, two copies of the server overlap: the second one gives way. Yields False for it."""
    if connection.vendor != "postgresql":
        yield True
        return
    with connection.cursor() as c:
        c.execute("select pg_try_advisory_lock(%s)", [_LOCK_ID])
        got = c.fetchone()[0]
    try:
        yield got
    finally:
        if got:
            with connection.cursor() as c:
                c.execute("select pg_advisory_unlock(%s)", [_LOCK_ID])


# ---- the storage ---------------------------------------------------------------------


def store(*, quick: bool = False):
    """`quick` is for a page someone is waiting for: it gives up after a few seconds."""
    return boto3.client(
        "s3", endpoint_url=settings.BACKUP_S3_ENDPOINT, region_name=settings.BACKUP_S3_REGION,
        aws_access_key_id=settings.BACKUP_S3_KEY_ID, aws_secret_access_key=settings.BACKUP_S3_SECRET,
        config=Config(connect_timeout=3 if quick else 20, read_timeout=5 if quick else 120,
                      retries={"total_max_attempts": 1 if quick else 5},
                      request_checksum_calculation="when_required", response_checksum_validation="when_required"),
    )


def label(key: str) -> str:
    return f"s3:{settings.BACKUP_S3_BUCKET}/{key}"


def listing(client, kind) -> list[dict]:
    """This kind's files, oldest first. Their names start with the time they were made."""
    pages = client.get_paginator("list_objects_v2").paginate(Bucket=settings.BACKUP_S3_BUCKET, Prefix=f"{_FOLDER[kind]}/")
    return sorted((o for page in pages for o in page.get("Contents", [])), key=lambda o: o["Key"])


def clear_old(client, kind, now: datetime.datetime) -> int:
    """Delete a file once the one that replaced it is old enough, so any day in the last BACKUP_KEEP_DAYS can be
    brought back, and the newest file is never deleted however old it is."""
    limit = now - datetime.timedelta(days=settings.BACKUP_KEEP_DAYS)
    files = listing(client, kind)
    old = [f for f, after in pairwise(files) if after["LastModified"] < limit]
    for f in old:
        client.delete_object(Bucket=settings.BACKUP_S3_BUCKET, Key=f["Key"])
    return len(old)


# ---- making and opening a file ---------------------------------------------------------


def _db_env() -> dict:
    db = settings.DATABASES["default"]
    return {**os.environ, "PGHOST": str(db["HOST"]), "PGPORT": str(db["PORT"]), "PGUSER": str(db["USER"]),
            "PGPASSWORD": str(db["PASSWORD"]), "PGDATABASE": str(db["NAME"])}


def _gpg(work: Path, *args: str, **pipes) -> subprocess.Popen:
    """Start gpg with the passphrase on its own private pipe, never on the command line where others could see it."""
    home = work / "gnupg"
    home.mkdir(mode=0o700, exist_ok=True)
    out, into = os.pipe()
    try:
        started = subprocess.Popen(
            ["gpg", "--homedir", str(home), "--batch", "--yes", "--quiet", "--pinentry-mode", "loopback",
             "--passphrase-fd", str(out), *args], pass_fds=(out,), stderr=subprocess.DEVNULL, **pipes)
        os.write(into, settings.BACKUP_PASSPHRASE.encode() + b"\n")
        return started
    finally:
        os.close(out)
        os.close(into)


def _encrypt(work: Path, command: list[str], target: Path, *, ok=(0,), env=None, compress="none") -> None:
    """Run the command and encrypt what it prints, so the plain data is never written to disk. pg_dump compresses its own
    file; the uploads need it here."""
    source = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
    gpg = _gpg(work, "--symmetric", "--cipher-algo", "AES256", "--compress-algo", compress, "-o", str(target),
               stdin=source.stdout)
    source.stdout.close()
    if gpg.wait() != 0:
        source.kill()
        source.wait()
        raise OffsiteError("encrypting it failed")
    if source.wait() not in ok:
        raise OffsiteError(f"{command[0]} stopped with an error")


def _opened(work: Path, source: Path, command: list[str], env=None) -> list[str]:
    """Decrypt the file into the command, and return the lines it prints."""
    gpg = _gpg(work, "--decrypt", str(source), stdout=subprocess.PIPE)
    reader = subprocess.Popen(command, stdin=gpg.stdout, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
    gpg.stdout.close()
    lines = reader.communicate()[0].decode(errors="replace").splitlines()
    if gpg.wait() != 0 or reader.returncode != 0:
        raise OffsiteError("the copy could not be opened again")
    return lines


def _sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def uploads_command() -> list[str]:
    media = Path(settings.MEDIA_ROOT)
    return ["tar", "-C", str(media.parent), f"--exclude={media.name}/{NOT_COPIED}", "-cf", "-", media.name]


def _sees_uploads() -> bool:
    media = Path(settings.MEDIA_ROOT)
    return media.is_dir() and any(p.is_file() and p.relative_to(media).parts[0] != NOT_COPIED for p in media.rglob("*"))


def _make(kind, work: Path, target: Path) -> None:
    if kind == BackupRun.Kind.DATABASE:
        _encrypt(work, ["pg_dump", "--format=custom", "--no-owner", "--no-acl"], target, env=_db_env())
        return
    if FileAsset.objects.exists() and not _sees_uploads():
        raise OffsiteError("this part of the server can't see the uploaded files")  # never copy an empty folder as if it were them
    # tar says 1 when a file changed while it was being read, which is fine for a live server.
    _encrypt(work, uploads_command(), target, ok=(0, 1), compress="zlib")


def _prove(kind, work: Path, copy: Path) -> None:
    if kind == BackupRun.Kind.DATABASE:
        # The whole file is read and turned back into SQL, not just its list of contents.
        rows = _opened(work, copy, ["bash", "-o", "pipefail", "-c", "pg_restore -f - | grep -c '^COPY '"])
        if int(rows[0]) < MIN_TABLES:
            raise OffsiteError("the copy has too few tables")
        return
    _opened(work, copy, ["bash", "-o", "pipefail", "-c", "tar -tf - | wc -l"])


def uploads_fingerprint() -> str:
    """Changes when any uploaded file does. Keyed with the passphrase, so a new passphrase also means a new copy."""
    root = Path(settings.MEDIA_ROOT)
    lines = sorted(f"{p.relative_to(root).as_posix()}|{s.st_size}|{s.st_mtime_ns}"
                   for p in root.rglob("*") if p.relative_to(root).parts[0] != NOT_COPIED and p.is_file() and (s := p.stat()))
    return hmac.new(settings.BACKUP_PASSPHRASE.encode(), "\n".join(lines).encode(), "sha256").hexdigest()


# ---- the run ----------------------------------------------------------------------------


def _record(kind, key: str, started, *, checksum="", failed="", notes="") -> BackupRun:
    status = BackupRun.Status.FAILED if failed else BackupRun.Status.VERIFIED
    run = BackupRun.objects.create(kind=kind, location=label(key)[:255], started_at=started, finished_at=timezone.now(),
                                   status=status, checksum=checksum, notes=failed or notes)
    services.audit(None, "backup.recorded", f"{run.kind} backup recorded as {run.status} by the nightly backup",
                   {"id": str(run.id), "kind": run.kind, "status": run.status, "effect": "record_only"})
    return run


def _reason(exc: Exception) -> str:
    if isinstance(exc, boto3.exceptions.Boto3Error) and exc.__context__:
        exc = exc.__context__  # an upload error wraps the real one
    if isinstance(exc, ClientError):
        return f"the storage answered {exc.response.get('Error', {}).get('Code', 'an error')}"
    return str(exc) if isinstance(exc, OffsiteError) else type(exc).__name__


def _copy_one(client, kind, now) -> BackupRun | None:
    """Make, upload and prove one file. None when the uploaded files haven't changed since their last copy."""
    bucket, extra = settings.BACKUP_S3_BUCKET, {}
    if kind == BackupRun.Kind.STORAGE:
        extra = {"Metadata": {"fingerprint": uploads_fingerprint()}}
        files = listing(client, kind)
        row = nightly().filter(kind=kind, status__in=GOOD, location=label(files[-1]["Key"])).first() if files else None
        if row:  # a file we have no good row for was never checked, so it doesn't count
            last = client.head_object(Bucket=bucket, Key=files[-1]["Key"]).get("Metadata", {})
            if last.get("fingerprint") == extra["Metadata"]["fingerprint"]:
                row.save(update_fields=["updated_at"])
                return None
    key = f"{_FOLDER[kind]}/{now:%Y-%m-%dT%H%M%SZ}{_ENDING[kind]}"
    with tempfile.TemporaryDirectory(prefix="fos-backup-") as tmp:
        work = Path(tmp)
        made, back = work / "made", work / "back"
        _make(kind, work, made)
        checksum = _sha256(made)
        client.upload_file(str(made), bucket, key, ExtraArgs=extra or None)
        made.unlink()
        try:
            client.download_file(bucket, key, str(back))
            if _sha256(back) != checksum:
                raise OffsiteError("the uploaded copy is not the same as the one made")
            _prove(kind, work, back)
        except Exception:
            client.delete_object(Bucket=bucket, Key=key)  # never leave a bad file looking like a good backup
            raise
    return _record(kind, key, now, checksum=checksum)


def run(report=lambda line: None, kinds=KINDS) -> bool:
    """Back up these. True when they all worked. Old files are cleared only then, so bad runs can't wear the good ones away."""
    now, client, ok = timezone.now(), store(), True
    for kind in kinds:
        try:
            made = _copy_one(client, kind, now)
            report(f"{kind.value}: {'verified ' + made.location if made else 'no change since the last copy'}")
        except (OffsiteError, ClientError, BotoCoreError, boto3.exceptions.Boto3Error, OSError, ValueError, IndexError) as exc:
            ok = False
            why = f"The nightly {kind.label.lower()} backup failed: {_reason(exc)}."
            _record(kind, f"{_FOLDER[kind]}/", now, failed=why)
            report(why)
    if ok:
        cleared = sum(clear_old(client, kind, now) for kind in _FOLDER)
        report(f"old files cleared: {cleared}")
    return ok


# ---- the full restore test --------------------------------------------------------------


def restore_test(report=lambda line: None) -> None:
    """Load the newest database backup into a throwaway database beside the live one, count what came back, drop it."""
    client, kind = store(), BackupRun.Kind.DATABASE
    files = listing(client, kind)
    if not files:
        raise OffsiteError("there is no database backup yet")
    key, env = files[-1]["Key"], _db_env()
    if env["PGDATABASE"] == RESTORE_DB:
        raise OffsiteError("the live database has the throwaway one's name")

    def tool(*command: str, db: str | None = None) -> str:
        done = subprocess.run(command, env={**env, **({"PGDATABASE": db} if db else {})}, capture_output=True, text=True, check=False)
        if done.returncode:
            raise OffsiteError(f"{command[0]} stopped with an error")
        return done.stdout.strip()

    count = "select count(*) from information_schema.tables where table_schema='public'"
    with tempfile.TemporaryDirectory(prefix="fos-restore-") as tmp:
        work, copy = Path(tmp), Path(tmp) / "copy"
        client.download_file(settings.BACKUP_S3_BUCKET, key, str(copy))
        checksum = _sha256(copy)
        try:
            tool("dropdb", "--if-exists", RESTORE_DB)
            tool("createdb", RESTORE_DB)
            _opened(work, copy, ["pg_restore", "--no-owner", "--no-acl", "--exit-on-error", "-d", RESTORE_DB], env=env)
            tables = int(tool("psql", "-Atc", count, db=RESTORE_DB))
            people = int(tool("psql", "-Atc", "select count(*) from identity_useraccount", db=RESTORE_DB))
        finally:
            tool("dropdb", "--if-exists", RESTORE_DB)
    if tables < MIN_TABLES or not people:
        raise OffsiteError("the restored database looks incomplete")
    row = BackupRun.objects.filter(kind=kind, location=label(key), checksum=checksum).first()
    if row:
        row.status = BackupRun.Status.RESTORE_TESTED
        row.save(update_fields=["status", "updated_at"])
        services.audit(None, "backup.restore_tested", "database backup loaded into a throwaway database and checked",
                       {"id": str(row.id), "tables": tables, "effect": "record_only"})
    report(f"restored {tables} tables and {people} accounts from {label(key)}, then deleted the throwaway database")
