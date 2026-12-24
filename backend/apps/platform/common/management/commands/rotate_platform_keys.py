"""Bring every platform-encrypted value onto the active key (D12 design §6).

Old-format values are re-encrypted; current-format values under an older key
only have their data key re-wrapped. Safe to run repeatedly. Afterwards,
retired keys can be removed from the ring once this reports nothing left.
"""

from django.apps import apps
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.platform.audit.services import record_audit
from apps.platform.common import crypto


class Command(BaseCommand):
    help = "Re-wrap or re-encrypt platform-encrypted values under the active key."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Only count what would change.")

    def handle(self, *args, **options):
        ring = crypto.keyring()
        if ring.is_dev_fallback:
            self.stderr.write("Warning: using the development-only key (no PLATFORM_KEYS configured).")
        total = 0
        for model_label, field, purpose in crypto.encrypted_fields():
            model = apps.get_model(model_label)
            changed = 0
            for obj in model.objects.only("pk", field).iterator():
                token = getattr(obj, field)
                if not token or not crypto.needs_rotation(token):
                    continue
                changed += 1
                if options["dry_run"]:
                    continue
                with transaction.atomic():
                    setattr(obj, field, crypto.rotate(token, purpose))
                    obj.save(update_fields=[field])
            total += changed
            verb = "would update" if options["dry_run"] else "updated"
            self.stdout.write(f"{model_label}.{field}: {verb} {changed}")
        if not options["dry_run"] and total:
            # Records that it happened and how many; never any values or keys.
            record_audit(
                department="D12",
                action="platform_keys.rotated",
                summary=f"Platform-encrypted values moved to key {ring.active}: {total}",
                actor=None,
            )
        self.stdout.write(f"Active key: {ring.active}. Total {'to update' if options['dry_run'] else 'updated'}: {total}")
