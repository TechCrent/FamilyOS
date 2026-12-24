"""R6: the deploy and backup scripts record what they did, through manage.py commands."""

import io

import pytest
from django.core.management import CommandError, call_command

from apps.departments.ops.models import BackupRun, Release
from apps.platform.audit.models import AuditRecord

SHA = "a" * 64


def _run(*args):
    out = io.StringIO()
    call_command(*args, stdout=out)
    return out.getvalue()


@pytest.mark.django_db
def test_a_deploy_is_recorded_from_start_to_finish():
    _run("record_release", "--release", "abc1234", "--summary", "R6 deploy")
    r = Release.objects.get(version="abc1234")
    assert r.status == Release.Status.IN_PROGRESS and r.started_at and r.recorded_by is None
    _run("record_release", "--release", "abc1234", "--complete")
    r.refresh_from_db()
    assert r.status == Release.Status.COMPLETED and r.finished_at
    assert AuditRecord.objects.filter(action="ops.release.completed").exists()


@pytest.mark.django_db
def test_a_rollback_keeps_its_reason():
    _run("record_release", "--release", "def5678")
    _run("record_release", "--release", "def5678", "--rollback", "health check failed after deploy")
    r = Release.objects.get(version="def5678")
    assert r.status == Release.Status.ROLLED_BACK and "health check failed" in r.rollback_reason


@pytest.mark.django_db
def test_completing_an_unknown_release_is_refused():
    with pytest.raises(CommandError):
        _run("record_release", "--release", "nope", "--complete")


@pytest.mark.django_db
def test_a_backup_with_a_checksum_is_verified_and_a_failure_is_kept():
    _run("record_backup", "--kind", "database", "--location", "offsite:fos/2026-12-12/db.dump.gpg", "--checksum", SHA)
    _run("record_backup", "--kind", "storage", "--location", "offsite:fos/2026-12-12/media.tar.gpg", "--failed", "upload timed out")
    assert BackupRun.objects.get(kind="database").status == BackupRun.Status.VERIFIED
    failed = BackupRun.objects.get(kind="storage")
    assert failed.status == BackupRun.Status.FAILED and "timed out" in failed.notes


@pytest.mark.django_db
def test_a_backup_location_with_credentials_or_a_bad_checksum_is_refused():
    with pytest.raises(CommandError):
        _run("record_backup", "--kind", "database", "--location", "s3://key:secret@bucket/db.dump")
    with pytest.raises(CommandError):
        _run("record_backup", "--kind", "database", "--location", "offsite:x", "--checksum", "not-a-hash")
    assert not BackupRun.objects.exists()
