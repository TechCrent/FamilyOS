"""`manage.py record_release`: the deploy script records each deployment in Operations (R6, D20 §5).

    record_release --release abc1234 --summary "..."           # starts a release (in progress)
    record_release --release abc1234 --complete                 # marks it completed
    record_release --release abc1234 --rollback "reason"        # marks it rolled back

Recorded by the system (no person). It only records; it deploys and undoes nothing.
"""

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.departments.ops import checks, services
from apps.departments.ops.models import Release
from apps.departments.ops.records import guard_text


class Command(BaseCommand):
    help = "Record a deployment (start, complete or roll back) in the Operations area."

    def add_arguments(self, parser):
        parser.add_argument("--release", required=True, help="What was deployed, e.g. the git commit.")
        parser.add_argument("--summary", default="", help="What changed.")
        group = parser.add_mutually_exclusive_group()
        group.add_argument("--complete", action="store_true")
        group.add_argument("--rollback", metavar="REASON")

    def handle(self, *args, **o):
        version = (o["release"] or "").strip()[:64]
        if not version:
            raise CommandError("--release is required.")
        env = checks.environment_name()
        now = timezone.now()
        release = Release.objects.filter(version=version, environment=env).order_by("-created_at").first()
        if o["complete"] or o["rollback"]:
            if release is None:
                raise CommandError(f"No release {version} recorded for {env}.")
            if o["complete"]:
                release.status, release.finished_at = Release.Status.COMPLETED, now
                action = "release.completed"
            else:
                release.status, release.finished_at = Release.Status.ROLLED_BACK, now
                release.rollback_reason = guard_text(o["rollback"], field="Reason")
                action = "release.rolled_back"
            release.save()
        else:
            release = Release.objects.create(version=version, environment=env, status=Release.Status.IN_PROGRESS,
                                             started_at=now, summary=guard_text(o["summary"], field="Summary"))
            action = "release.started"
        services.audit(None, action, f"Release {release.version} marked {release.status} by the deploy script",
                       {"id": str(release.id), "status": release.status, "effect": "record_only"})
        self.stdout.write(f"Release {release.version} ({env}): {release.status}")
