"""Delete every application row. Real records and mock records go together."""

import shutil
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from apps.platform.common.devdata.catalogues import restore_system_catalogues
from apps.platform.common.devdata.staff_accounts import restore_admin_account, snapshot_admin_account


class Command(BaseCommand):
    help = "Delete every database row and local upload. Refuses unless DJANGO_DEBUG is on and --yes is passed."

    def add_arguments(self, parser):
        parser.add_argument(
            "--yes",
            action="store_true",
            help="Required. Confirms deletion of every row, including records that were not seeded.",
        )

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("wipe_database refuses to run unless DJANGO_DEBUG is on.")
        target = _database_label()
        self.stdout.write(f"This will delete every row in {target}.")
        self.stdout.write("Real records and mock records are both removed. The schema is kept.")
        self.stdout.write("The admin account is kept, with its password and its approved devices.")
        self.stdout.write("Each family is kept by name only, with no people or records, so the console can add real ones.")
        if not options["yes"]:
            raise CommandError("Refusing to wipe without --yes.")
        admin = snapshot_admin_account()
        families = _family_names()
        call_command("flush", interactive=False, verbosity=0)
        media = Path(settings.MEDIA_ROOT)
        if media.exists():
            shutil.rmtree(media)
        media.mkdir(parents=True, exist_ok=True)
        restore_system_catalogues()
        restore_admin_account(admin)
        _restore_empty_families(families)
        self.stdout.write(self.style.SUCCESS(f"Wiped {target} and restored system catalogues."))


def _family_names() -> list[tuple[str, str]]:
    """Name and slug of each family. Nothing else about it is kept."""
    from apps.departments.families.models import FamilyGroup

    return list(FamilyGroup.objects.filter(is_archived=False).values_list("slug", "name"))


def _restore_empty_families(families: list[tuple[str, str]]) -> None:
    """Put each family back empty: the console manages a family, so without one it could never add anybody."""
    from apps.departments.families.models import FamilyGroup

    for slug, name in families:
        FamilyGroup.objects.get_or_create(slug=slug, defaults={"name": name.replace(" (Dev)", "").strip()})


def _database_label() -> str:
    db = settings.DATABASES["default"]
    engine = db.get("ENGINE", "")
    if "sqlite" in engine:
        return f"{db.get('NAME')} (sqlite)"
    return f"{db.get('NAME')} at {db.get('HOST')}:{db.get('PORT')} (postgresql)"
