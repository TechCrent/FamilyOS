"""`manage.py ops_check`: is this environment healthy and safely configured? (D20 §3, §10)

Exits non-zero if anything is down, so scripts and CI can rely on it.
Prints technical facts only.
"""

from django.core.management.base import BaseCommand

from apps.departments.ops import checks, services
from apps.departments.ops.models import Status

SYMBOL = {Status.OK: "OK  ", Status.DEGRADED: "WARN", Status.DOWN: "DOWN", Status.SKIPPED: "SKIP"}


class Command(BaseCommand):
    help = "Check the database, Redis, workers, storage, keys and configuration for this environment."

    def add_arguments(self, parser):
        parser.add_argument("--record", action="store_true", help="Also store the results in the health history.")

    def handle(self, *args, **options):
        results = services.run_and_record() if options["record"] else checks.run_all()
        self.stdout.write(f"Environment: {checks.environment_name()}")
        for r in results:
            line = f"[{SYMBOL.get(r.status, r.status)}] {r.name}"
            if r.version:
                line += f" - {r.version}"
            if r.latency_ms is not None:
                line += f" ({r.latency_ms} ms)"
            self.stdout.write(line)
            for key, value in r.detail.items():
                if value not in (None, [], {}):
                    self.stdout.write(f"         {key}: {value}")
        result = checks.overall(results)
        self.stdout.write(f"Overall: {result}")
        if result == Status.DOWN:
            raise SystemExit(1)
