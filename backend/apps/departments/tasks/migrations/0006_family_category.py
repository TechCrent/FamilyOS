"""A category for family matters, and "Finance" as everywhere else in the app."""

from django.db import migrations


def forwards(apps, schema_editor):
    TaskCategory = apps.get_model("tasks", "TaskCategory")
    TaskCategory.objects.get_or_create(family_group=None, code="family", defaults={"name": "Family", "is_system": True})
    TaskCategory.objects.filter(family_group=None, code="financial", name="Financial").update(name="Finance")


def backwards(apps, schema_editor):
    # "Family" stays: tasks may be filed under it.
    apps.get_model("tasks", "TaskCategory").objects.filter(family_group=None, code="financial", name="Finance").update(name="Financial")


class Migration(migrations.Migration):
    dependencies = [("tasks", "0005_reminder_minutes")]

    operations = [migrations.RunPython(forwards, backwards)]
