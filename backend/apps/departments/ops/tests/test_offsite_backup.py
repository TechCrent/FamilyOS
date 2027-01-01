"""The server's own nightly backup: when it runs, what it records, and which old files it deletes."""

import datetime
import io
import shutil

import pytest
from boto3.exceptions import S3UploadFailedError
from botocore.exceptions import ClientError
from django.core.cache import cache
from django.core.management import CommandError, call_command
from django.utils import timezone

from apps.departments.ops import backup_state, issues, offsite, records, tasks
from apps.departments.ops.models import BackupRun
from apps.platform.common.exceptions import ValidationPlatformError

DB, FILES = BackupRun.Kind.DATABASE, BackupRun.Kind.STORAGE
NOW = datetime.datetime(2026, 12, 27, 2, 30, tzinfo=datetime.UTC)


class FakeStore:
    """Holds files in memory, with the calls offsite.py makes."""

    def __init__(self):
        self.files, self.refuse, self.spoil = {}, False, False

    def put(self, key, when, data=b"x", meta=None):
        self.files[key] = {"data": data, "LastModified": when, "Metadata": meta or {}}

    def upload_file(self, path, bucket, key, ExtraArgs=None):
        if self.refuse:
            try:
                raise ClientError({"Error": {"Code": "AccessDenied", "Message": "secret-id"}}, "PutObject")
            except ClientError as exc:
                raise S3UploadFailedError(f"Failed to upload: {exc}")  # as boto3 does
        with open(path, "rb") as f:
            self.put(key, timezone.now(), f.read(), (ExtraArgs or {}).get("Metadata"))

    def download_file(self, bucket, key, path):
        with open(path, "wb") as f:
            f.write(b"damaged" if self.spoil else self.files[key]["data"])

    def head_object(self, Bucket, Key):
        return self.files[Key]

    def delete_object(self, Bucket, Key):
        del self.files[Key]

    def get_paginator(self, name):
        store = self

        class Pages:
            def paginate(self, Bucket, Prefix):
                if store.refuse:
                    raise ClientError({"Error": {"Code": "AccessDenied"}}, "ListObjectsV2")
                found = [{"Key": k, "LastModified": v["LastModified"], "Size": len(v["data"])} for k, v in store.files.items() if k.startswith(Prefix)]
                return [{"Contents": found}] if found else [{}]

        return Pages()


@pytest.fixture
def store(settings, monkeypatch, tmp_path):
    settings.BACKUP_S3_ENDPOINT, settings.BACKUP_S3_BUCKET = "https://storage.example", "family"
    settings.BACKUP_S3_KEY_ID, settings.BACKUP_S3_SECRET, settings.BACKUP_PASSPHRASE = "id", "secret", "a long passphrase"
    settings.BACKUP_KEEP_DAYS, settings.MEDIA_ROOT = 30, tmp_path / "media"
    (tmp_path / "media").mkdir()
    (tmp_path / "media" / "photo.jpg").write_bytes(b"photo")
    fake = FakeStore()
    monkeypatch.setattr(offsite, "store", lambda **quick: fake)
    cache.clear()
    monkeypatch.setattr(offsite, "_make", lambda kind, work, target: target.write_bytes(f"{kind} copy".encode()))
    monkeypatch.setattr(offsite, "_prove", lambda kind, work, copy: None)
    return fake


def test_it_does_nothing_until_it_is_set_up(settings):
    settings.BACKUP_S3_ENDPOINT = ""
    out = io.StringIO()
    call_command("offsite_backup", "--if-due", stdout=out)
    assert "not set up" in out.getvalue()
    with pytest.raises(CommandError):
        call_command("offsite_backup")


@pytest.mark.django_db
def test_a_run_uploads_both_and_records_them_as_verified(store):
    assert offsite.run()
    assert sorted(k.split("/")[0] for k in store.files) == ["database", "uploads"]
    rows = {r.kind: r for r in BackupRun.objects.all()}
    assert {r.status for r in rows.values()} == {BackupRun.Status.VERIFIED}
    assert rows[DB].location.startswith("s3:family/database/") and len(rows[DB].checksum) == 64
    assert issues._backups() == []


@pytest.mark.django_db
def test_unchanged_uploads_are_not_copied_again_but_changed_ones_are(store, settings):
    first = offsite._copy_one(store, FILES, NOW)
    before = first.updated_at
    assert offsite._copy_one(store, FILES, NOW + datetime.timedelta(days=1)) is None
    first.refresh_from_db()
    assert first.updated_at > before  # "nothing has changed" is written down
    (settings.MEDIA_ROOT / "new.jpg").write_bytes(b"new")
    assert offsite._copy_one(store, FILES, NOW + datetime.timedelta(days=2)) is not None
    settings.BACKUP_PASSPHRASE = "another passphrase"
    assert offsite._copy_one(store, FILES, NOW + datetime.timedelta(days=3)) is not None


@pytest.mark.django_db
def test_an_upload_we_never_checked_is_copied_again(store):
    offsite._copy_one(store, FILES, NOW)
    BackupRun.objects.all().delete()  # as if the server stopped before the check finished
    assert offsite._copy_one(store, FILES, NOW + datetime.timedelta(hours=3)) is not None


@pytest.mark.django_db
def test_a_refused_upload_is_recorded_as_failed_and_clears_nothing(store):
    for day in range(3):
        store.put(f"database/2026-01-0{day + 1}T023000Z.dump.gpg", NOW - datetime.timedelta(days=300 - day))
    store.refuse = True
    assert not offsite.run()
    failed = BackupRun.objects.filter(status=BackupRun.Status.FAILED)
    assert failed.count() == 2 and "AccessDenied" in failed[0].notes and "secret-id" not in failed[0].notes
    assert len(store.files) == 3
    store.refuse = False
    assert [i["title"] for i in issues._backups()] == ["The last database backup failed", "The last uploaded files backup failed"]


@pytest.mark.django_db
def test_a_damaged_copy_is_removed_and_recorded_as_failed(store):
    store.spoil = True
    assert not offsite.run()
    assert store.files == {} and not BackupRun.objects.exclude(status=BackupRun.Status.FAILED).exists()


def test_a_file_goes_only_when_the_one_after_it_is_old_enough(store):
    for age in (90, 40, 31, 10):
        store.put(f"uploads/{NOW - datetime.timedelta(days=age):%Y-%m-%dT%H%M%SZ}.tar.gpg", NOW - datetime.timedelta(days=age))
    store.put("other/keep.txt", NOW - datetime.timedelta(days=900))
    assert offsite.clear_old(store, FILES, NOW) == 2
    ages = sorted((NOW - f["LastModified"]).days for f in store.files.values())
    assert ages == [10, 31, 900]  # the 31-day-old one was still the newest until 10 days ago


def test_the_newest_file_is_never_deleted(store):
    store.put("database/2025-01-01T023000Z.dump.gpg", NOW - datetime.timedelta(days=700))
    assert offsite.clear_old(store, DB, NOW) == 0 and store.files


def _row(kind, when, **more):
    """A nightly row, and its file in the bucket unless in_bucket=False."""
    store, status = more.pop("store", None), more.pop("status", BackupRun.Status.VERIFIED)
    key = f"{offsite._FOLDER[kind]}/{when:%Y-%m-%dT%H%M%SZ}{offsite._ENDING[kind]}"
    if store:
        store.put(key, when)
    row = BackupRun.objects.create(kind=kind, location=offsite.label(key), started_at=when, finished_at=when, status=status, **more)
    BackupRun.objects.filter(id=row.id).update(created_at=when, updated_at=when)
    row.refresh_from_db()
    return row


def _states(now):
    cache.clear()
    return {p["key"]: p["state"] for p in backup_state.current(now)["parts"]}


@pytest.mark.django_db
def test_it_is_due_once_after_each_backup_time(store):
    assert offsite.due(NOW) == [DB, FILES]
    _row(DB, NOW), _row(FILES, NOW)
    assert offsite.due(NOW + datetime.timedelta(hours=23, minutes=59)) == []
    assert offsite.due(NOW + datetime.timedelta(days=1)) == [DB, FILES]


@pytest.mark.django_db
def test_when_only_the_uploads_failed_only_they_are_tried_again(store):
    _row(DB, NOW), _row(FILES, NOW, status=BackupRun.Status.FAILED)
    assert offsite.due(NOW + datetime.timedelta(hours=3)) == [FILES]


# ---- what the console says ----------------------------------------------------------------


@pytest.mark.django_db
def test_safe_only_while_both_copies_are_really_in_the_storage(store):
    database, _files = _row(DB, NOW, store=store), _row(FILES, NOW, store=store)
    assert _states(NOW + datetime.timedelta(hours=5)) == {"database": "ok", "storage": "ok"}
    del store.files[database.location.removeprefix("s3:family/")]
    assert _states(NOW + datetime.timedelta(hours=5)) == {"database": "missing", "storage": "ok"}
    assert records.backup_payload(database)["kept"] is False
    assert "gone from the storage" in issues._backups()[0]["title"]


@pytest.mark.django_db
def test_a_missed_night_shows_the_next_morning_not_a_week_later(store):
    _row(DB, NOW, store=store), _row(FILES, NOW, store=store)
    day = datetime.timedelta(days=1)
    assert _states(NOW + day + datetime.timedelta(minutes=30)) == {"database": "ok", "storage": "ok"}  # it may still be busy
    assert _states(NOW + day + datetime.timedelta(minutes=61)) == {"database": "late", "storage": "late"}


@pytest.mark.django_db
def test_unchanged_uploads_stay_safe_on_an_old_copy(store):
    old = _row(FILES, NOW - datetime.timedelta(days=40), store=store)
    _row(DB, NOW, store=store)
    BackupRun.objects.filter(id=old.id).update(updated_at=NOW)
    assert _states(NOW + datetime.timedelta(hours=5)) == {"database": "ok", "storage": "ok"}


@pytest.mark.django_db
def test_the_storage_not_answering_is_called_that_and_nothing_else(store, monkeypatch):
    _row(DB, NOW, store=store), _row(FILES, NOW, store=store)
    store.refuse = True
    assert _states(NOW + datetime.timedelta(hours=5)) == {"database": "unknown", "storage": "unknown"}
    monkeypatch.setattr(backup_state.timezone, "now", lambda: NOW + datetime.timedelta(hours=5))
    assert [i["title"] for i in issues._backups()] == ["The backup storage isn't answering, so the backups can't be checked"]


@pytest.mark.django_db
def test_a_failure_clears_once_a_later_copy_works(store):
    _row(DB, NOW, store=store), _row(FILES, NOW, store=store)
    _row(DB, NOW + datetime.timedelta(hours=1), status=BackupRun.Status.FAILED, notes="It failed.")
    assert _states(NOW + datetime.timedelta(hours=2))["database"] == "failed"
    _row(DB, NOW + datetime.timedelta(hours=4), store=store)
    assert _states(NOW + datetime.timedelta(hours=5))["database"] == "ok"


@pytest.mark.django_db
def test_a_copy_made_a_moment_ago_is_not_called_missing(store):
    backup_state.bucket_files()  # the list we keep for two minutes has nothing in it
    assert offsite.run()
    assert backup_state.current()["state"] == "ok"


@pytest.mark.django_db
def test_a_row_written_by_hand_never_makes_the_nightly_backup_look_fine(store, django_user_model):
    from apps.platform.identity.models import Person

    ama = django_user_model.objects.create_user("ama", "Throwaway-Pass-9271", person=Person.objects.create(date_of_birth=datetime.date(1990, 1, 1)))
    _row(DB, NOW, store=store, recorded_by=ama)
    BackupRun.objects.create(kind=DB, location="My laptop", started_at=NOW, status=BackupRun.Status.VERIFIED)
    assert _states(NOW + datetime.timedelta(hours=1)) == {"database": "none", "storage": "none"}
    assert records.recovery_not_demonstrated()


@pytest.mark.django_db
def test_a_nightly_copy_cannot_be_marked_by_hand(store, monkeypatch):
    monkeypatch.setattr(records.services, "require_operator", lambda account: None)
    row = _row(DB, NOW, store=store)
    with pytest.raises(ValidationPlatformError):
        records.verify_backup(account=None, backup=row, data={"checksum": "a" * 64})
    with pytest.raises(ValidationPlatformError):
        records.restore_test_backup(account=None, backup=row, data={"note": "looked fine"})


@pytest.mark.django_db
def test_the_time_is_the_familys_own_and_a_setting(store, settings):
    settings.HOME_TIME_ZONE, settings.BACKUP_TIME = "Asia/Kolkata", (23, 15)
    evening = datetime.datetime(2026, 12, 27, 17, 45, tzinfo=datetime.UTC)  # 23:15 there
    assert offsite.last_slot(evening) == evening
    assert offsite.last_slot(evening - datetime.timedelta(minutes=1)) == evening - datetime.timedelta(days=1)


@pytest.mark.django_db
def test_the_worker_makes_it_once_a_night_and_only_when_it_should(store, settings):
    assert tasks.nightly_backup_task() == "done"
    assert tasks.nightly_backup_task() == "nothing due"
    BackupRun.objects.all().delete()
    settings.BACKUP_BY_WORKER = False
    assert tasks.nightly_backup_task() == "off"
    settings.BACKUP_BY_WORKER, settings.BACKUP_PASSPHRASE = True, ""
    assert tasks.nightly_backup_task() == "off"


def test_an_empty_folder_is_never_copied_as_if_it_were_the_uploads(settings, monkeypatch, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "not-here"
    builds = settings.MEDIA_ROOT / offsite.NOT_COPIED
    builds.mkdir(parents=True)
    (builds / "family-1.apk").write_bytes(b"app")  # app files alone aren't the family's uploads
    monkeypatch.setattr(offsite.FileAsset, "objects", type("Some", (), {"exists": staticmethod(lambda: True)}))
    with pytest.raises(offsite.OffsiteError, match="can't see the uploaded files"):
        offsite._make(FILES, tmp_path, tmp_path / "made")


@pytest.mark.parametrize("told, passphrase", [("yes", "a long passphrase"), ("no", "")])
def test_the_script_can_ask_whether_the_server_does_it(store, settings, told, passphrase):
    settings.BACKUP_PASSPHRASE = passphrase
    out = io.StringIO()
    call_command("offsite_backup", "--is-set-up", stdout=out)
    assert out.getvalue().strip() == told


@pytest.mark.skipif(not (shutil.which("gpg") and offsite.os.name == "posix"),
                    reason="needs gpg on Linux or a Mac, as on the server")
@pytest.mark.django_db
def test_the_uploads_file_is_really_encrypted_and_opens_again(settings, tmp_path):
    settings.BACKUP_PASSPHRASE, settings.MEDIA_ROOT = "a long passphrase", tmp_path / "media"
    (tmp_path / "media").mkdir()
    (tmp_path / "media" / "note.txt").write_bytes(b"family secret" * 100)
    made, work = tmp_path / "made", tmp_path / "work"
    work.mkdir()
    offsite._make(FILES, work, made)
    assert b"family secret" not in made.read_bytes()
    offsite._prove(FILES, work, made)
    settings.BACKUP_PASSPHRASE = "the wrong one"
    with pytest.raises(offsite.OffsiteError):
        offsite._prove(FILES, work, made)


@pytest.mark.django_db
def test_app_files_are_left_out_of_the_copy(store, settings):
    """They are most of the disk, and can be built and uploaded again."""
    offsite._copy_one(store, FILES, NOW)
    (settings.MEDIA_ROOT / "app-builds").mkdir()
    (settings.MEDIA_ROOT / "app-builds" / "family-1.apk").write_bytes(b"app")
    assert offsite._copy_one(store, FILES, NOW + datetime.timedelta(days=1)) is None


def test_the_command_that_copies_uploads_skips_the_app_files_only(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    command = offsite.uploads_command()
    assert "--exclude=media/app-builds" in command
    assert command[-1] == "media"
