"""`manage.py resume_services`: switch the service back on after an emergency shutdown, from the server. It
asks for no password: whoever can run commands on the server already holds more than the console does."""

from django.core.management.base import BaseCommand

from apps.departments.ops import pause


class Command(BaseCommand):
    help = "Switch the service back on after an emergency shutdown (pause_services or the console)."

    def handle(self, *args, **options):
        row = pause.end(how="command")
        self.stdout.write("Resumed." if row is not None else "It was not paused. Nothing changed.")
