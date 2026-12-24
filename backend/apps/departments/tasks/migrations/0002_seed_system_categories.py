"""Seed the task categories listed in D09 §5.2."""

from django.db import migrations

CATEGORIES = [
    ("personal", "Personal"),
    ("household", "Household"),
    ("administrative", "Administrative"),
    ("financial", "Financial"),
    ("property", "Property"),
    ("business", "Business"),
    ("educational", "Educational"),
    ("welfare", "Welfare"),
    ("maintenance", "Maintenance"),
    ("governance", "Governance"),
    ("emergency", "Emergency"),
    ("project", "Project"),
]


def seed(apps, schema_editor):
    TaskCategory = apps.get_model("tasks", "TaskCategory")
    for code, name in CATEGORIES:
        TaskCategory.objects.get_or_create(
            family_group=None, code=code, defaults={"name": name, "is_system": True}
        )


def unseed(apps, schema_editor):
    TaskCategory = apps.get_model("tasks", "TaskCategory")
    TaskCategory.objects.filter(family_group=None, is_system=True, code__in=[c for c, _ in CATEGORIES]).delete()


class Migration(migrations.Migration):
    dependencies = [("tasks", "0001_initial")]

    operations = [migrations.RunPython(seed, unseed)]
