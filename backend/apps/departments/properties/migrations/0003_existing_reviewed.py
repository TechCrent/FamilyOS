from django.db import migrations


def mark_existing(apps, schema_editor):
    """Properties that were already past proposal before Stage 1 count as reviewed."""
    Property = apps.get_model("properties", "Property")
    Property.objects.exclude(status__in=["proposed", "under_review"]).update(review_status="approved")


class Migration(migrations.Migration):
    dependencies = [("properties", "0002_stage1")]

    operations = [migrations.RunPython(mark_existing, migrations.RunPython.noop)]
