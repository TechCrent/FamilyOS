"""Print a local backup/recovery checklist (F15). Does not invent cloud ops policy."""

from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Show local backup/recovery checklist and current database engine."

    def handle(self, *args, **options):
        engine = settings.DATABASES["default"]["ENGINE"]
        self.stdout.write("FamilyOS local backup checklist")
        self.stdout.write(f"- Database engine: {engine}")
        self.stdout.write(f"- Media root: {settings.MEDIA_ROOT}")
        self.stdout.write("- Dump Postgres via: docker compose exec -T db pg_dump ...")
        self.stdout.write("- Keep .env offline; never commit secrets")
        self.stdout.write("- See docs/backup-recovery.md")
        self.stdout.write(self.style.SUCCESS("Checklist printed (no backup executed)."))
