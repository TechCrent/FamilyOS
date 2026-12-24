"""`manage.py pause_services --reason "..."`: the emergency shutdown, from the server (the backup for the
console). While paused every request but the health check gets 503 and nothing runs in the background.
Undo it with `manage.py resume_services`. Nothing is deleted."""

from django.core.management.base import BaseCommand, CommandError

from apps.departments.ops import pause


class Command(BaseCommand):
    help = "Pause the whole service (emergency shutdown). Undo with resume_services."

    def add_arguments(self, parser):
        parser.add_argument("--reason", required=True, help="Why, in a few words. It is written to the audit log.")
        parser.add_argument("--sign-out-everyone", action="store_true", help="Also sign everyone out of every app and the console.")

    def handle(self, *args, **options):
        reason = (options["reason"] or "").strip()
        if not reason:
            raise CommandError("Give a reason.")
        _, started = pause.start(reason=reason, sign_out_everyone=options["sign_out_everyone"])
        self.stdout.write("Paused." if started else "It was already paused. Nothing changed.")
