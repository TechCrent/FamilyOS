from django.core.management.base import BaseCommand

from apps.platform.family_web.push import new_key


class Command(BaseCommand):
    help = "Makes the key for notices in a browser. Set it as WEB_PUSH_KEY on the server and keep it secret."

    def handle(self, *args, **options):
        self.stdout.write(new_key())
