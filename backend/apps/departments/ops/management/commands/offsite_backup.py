"""`manage.py offsite_backup`: back up the database and uploaded files now, to the backup storage (docs/backup-recovery.md).

    offsite_backup                  make a backup now
    offsite_backup --if-due         only if there hasn't been a good one since BACKUP_TIME (the worker does this by itself)
    offsite_backup --is-set-up      only say whether the server makes its own backups (deploy/backup.sh asks)
    offsite_backup --restore-test   load the newest database backup into a throwaway database, check it, delete it
"""

from django.core.management.base import BaseCommand, CommandError

from apps.departments.ops import offsite


class Command(BaseCommand):
    help = "Back up the database and uploaded files to the backup storage, encrypted."

    def add_arguments(self, parser):
        parser.add_argument("--if-due", action="store_true")
        parser.add_argument("--restore-test", action="store_true")
        parser.add_argument("--is-set-up", action="store_true")

    def handle(self, *args, **o):
        if o["is_set_up"]:
            self.stdout.write("yes" if offsite.configured() else "no")
            return
        if not offsite.configured():
            if o["if_due"]:
                self.stdout.write("backup: not set up yet, so nothing was copied")
                return
            raise CommandError("Backups aren't set up: set the five BACKUP_ settings first (docs/backup-recovery.md).")
        with offsite.only_one() as mine:
            if not mine:
                self.stdout.write("backup: another copy of the server is already doing it")
                return
            if o["restore_test"]:
                try:
                    offsite.restore_test(self._say)
                except offsite.OffsiteError as exc:
                    raise CommandError(f"The restore test failed: {exc}.") from exc
                return
            kinds = offsite.due() if o["if_due"] else offsite.KINDS
            if not kinds:
                return
            if not offsite.run(self._say, kinds):
                raise CommandError("The backup did not finish. Old backups were kept.")

    def _say(self, line: str) -> None:
        self.stdout.write(f"backup: {line}")
