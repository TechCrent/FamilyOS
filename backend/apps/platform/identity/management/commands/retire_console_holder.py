"""Mark the console holder inactive. The office flag and passwords stay put."""

from django.core.management.base import BaseCommand, CommandError

from apps.platform.authn.services import retire_console_holder
from apps.platform.common.exceptions import ValidationPlatformError


class Command(BaseCommand):
    help = "Mark the console holder inactive without handing over the office or either password."

    def handle(self, *args, **options):
        try:
            holder = retire_console_holder()
        except ValidationPlatformError as exc:
            raise CommandError(exc.message) from exc
        self.stdout.write(
            self.style.SUCCESS(
                f"{holder.username} is inactive. The next successor can take the office with their own password."
            )
        )
