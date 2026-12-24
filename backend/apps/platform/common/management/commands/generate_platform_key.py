"""Print a new random platform key for the PLATFORM_KEYS ring (ADR 0002 D6).

The key is printed once, to this terminal only. Put it in the keys file,
make it "active", keep the old key in the ring, then run rotate_platform_keys.
"""

import datetime

from django.core.management.base import BaseCommand

from apps.platform.common.crypto import generate_key


class Command(BaseCommand):
    help = "Print a new platform key-encryption key as a JSON keys-file entry."

    def add_arguments(self, parser):
        parser.add_argument("--id", default=None, help="Key id (default: k<YYYYMMDD>).")

    def handle(self, *args, **options):
        key_id = options["id"] or f"k{datetime.date.today():%Y%m%d}"
        self.stdout.write(f'"{key_id}": "{generate_key()}"')
        self.stderr.write(
            "Add this to the keys file's \"keys\", set \"active\" to it, keep older keys, "
            "then run `manage.py rotate_platform_keys`. Do not commit it or paste it anywhere else."
        )
