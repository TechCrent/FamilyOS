from django.db import migrations


def forwards(apps, schema_editor):
    """Businesses registered before Stage 1: past proposal counts as reviewed, and
    whoever registered one becomes its workspace owner so it isn't orphaned."""
    Business = apps.get_model("businesses", "Business")
    Member = apps.get_model("businesses", "BusinessMember")
    modules = ["registry", "ownership", "governance", "compliance", "documents", "finance", "people"]
    for b in Business.objects.all():
        changed = []
        if b.status != "proposed" and b.review_status != "approved":
            b.review_status = "approved"
            changed.append("review_status")
        if not b.modules:
            b.modules = modules
            changed.append("modules")
        if changed:
            b.save(update_fields=changed)
        if b.proposed_by_id and not Member.objects.filter(business=b, role="owner").exists():
            Member.objects.create(business=b, account_id=b.proposed_by_id, role="owner")


class Migration(migrations.Migration):
    dependencies = [("businesses", "0002_stage1")]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
