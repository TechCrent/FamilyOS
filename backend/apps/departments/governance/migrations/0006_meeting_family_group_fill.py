from django.db import migrations


def fill(apps, schema_editor):
    Meeting = apps.get_model("governance", "Meeting")
    for m in Meeting.objects.filter(family_group__isnull=True, body__isnull=False).select_related("body"):
        m.family_group_id = m.body.family_group_id
        m.save(update_fields=["family_group"])


class Migration(migrations.Migration):
    """Step 2 of 3: every existing meeting takes its body's family. Nothing to undo going back."""

    dependencies = [("governance", "0005_meeting_family_group")]
    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
