"""Seed a local synthetic family for development. Never use real family records."""

from django.core.management.base import BaseCommand

from apps.platform.common.devdata.cast import DEV_PASSWORD
from apps.platform.common.devdata.seed import seed_all


class Command(BaseCommand):
    help = "Seed synthetic local development data (no real family records)."

    def handle(self, *args, **options):
        from django.conf import settings
        from django.core.management.base import CommandError

        if not settings.DEBUG:  # as wipe_database: never seed made-up people into a real server
            raise CommandError("seed_dev_data refuses to run unless DJANGO_DEBUG is on.")
        world = seed_all()
        self.stdout.write(self.style.SUCCESS(
            f"Seeded family {world.family.slug} with users ada and kwame "
            f"(password {DEV_PASSWORD}). family_group_id={world.family.id}"
        ))
        self.stdout.write("Sign in as ada for the family tabs. Sign in as admin for the console. The admin password is not reset when that account already exists.")
        self.stdout.write("The vault stays empty: secret values are encrypted on a member's device.")
