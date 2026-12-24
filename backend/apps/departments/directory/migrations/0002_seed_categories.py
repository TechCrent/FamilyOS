"""Seed the application categories in D18 §4.1 and common service categories."""

from django.db import migrations

APPLICATION = [
    ("productivity", "Productivity"), ("communication", "Communication"), ("finance", "Finance"),
    ("education", "Education"), ("entertainment", "Entertainment"), ("business-operations", "Business operations"),
    ("development", "Development"), ("security", "Security"), ("administration", "Administration"),
    ("property-management", "Property management"), ("household-management", "Household management"),
    ("health", "Health services"), ("ai", "Artificial intelligence"), ("infrastructure", "Infrastructure"),
    ("internal", "Internal family applications"),
]
SERVICE = [
    ("utilities", "Utilities"), ("telecommunications", "Telecommunications"), ("healthcare", "Healthcare"),
    ("legal", "Legal"), ("financial", "Financial services"), ("education", "Education"),
    ("trades", "Trades and contractors"), ("government", "Government services"), ("transport", "Transport"),
    ("domestic", "Domestic services"), ("professional", "Professional services"), ("other", "Other"),
]


def seed(apps, schema_editor):
    Category = apps.get_model("directory", "DirectoryCategory")
    for kind, rows in (("application", APPLICATION), ("service", SERVICE)):
        for code, name in rows:
            Category.objects.get_or_create(family_group=None, kind=kind, code=code, defaults={"name": name, "is_system": True})


def unseed(apps, schema_editor):
    apps.get_model("directory", "DirectoryCategory").objects.filter(family_group=None, is_system=True).delete()


class Migration(migrations.Migration):
    dependencies = [("directory", "0001_initial")]

    operations = [migrations.RunPython(seed, unseed)]