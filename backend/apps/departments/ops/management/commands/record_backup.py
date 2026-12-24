"""`manage.py record_backup`: the backup script records each run in Operations (R6, D20 §13).

    record_backup --kind database --location "offsite:fos/2026-12-12/db.dump.gpg" --checksum <sha256>
    record_backup --kind database --location "..." --failed "pg_dump exited 1"

Recorded by the system. A checksum makes it "verified". The location is a label, never a credential.
"""

import re

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.departments.ops import services
from apps.departments.ops.models import BackupRun
from apps.departments.ops.records import guard_text


class Command(BaseCommand):
    help = "Record a finished backup (or a failed one) in the Operations area."

    def add_arguments(self, parser):
        parser.add_argument("--kind", required=True, choices=[k for k, _ in BackupRun.Kind.choices])
        parser.add_argument("--location", required=True)
        parser.add_argument("--checksum", default="", help="SHA-256 of the backup file, in hex.")
        parser.add_argument("--failed", metavar="REASON", default="")

    def handle(self, *args, **o):
        location = (o["location"] or "").strip()[:255]
        if "://" in location and "@" in location:
            raise CommandError("The location must not contain a username or password.")
        checksum = (o["checksum"] or "").strip().lower()
        if checksum and not re.fullmatch(r"[0-9a-f]{64}", checksum):
            raise CommandError("--checksum must be a SHA-256 in hex.")
        now = timezone.now()
        if o["failed"]:
            status, notes = BackupRun.Status.FAILED, guard_text(o["failed"], field="Notes")
        else:
            status, notes = (BackupRun.Status.VERIFIED if checksum else BackupRun.Status.RECORDED), ""
        run = BackupRun.objects.create(kind=o["kind"], location=location, started_at=now, finished_at=now,
                                       status=status, checksum=checksum, notes=notes)
        services.audit(None, "backup.recorded", f"{run.kind} backup recorded as {run.status} by the backup script",
                       {"id": str(run.id), "kind": run.kind, "status": run.status, "effect": "record_only"})
        self.stdout.write(f"{run.kind} backup: {run.status}")
