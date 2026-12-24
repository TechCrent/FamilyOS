"""Seed the welfare categories listed in D15 §3. They describe a need, not a person."""

from django.db import migrations

CATEGORIES = [
    ("financial-hardship", "Financial hardship"),
    ("food-insecurity", "Food insecurity"),
    ("housing", "Housing difficulties"),
    ("education", "Educational assistance"),
    ("livelihood", "Unemployment and livelihood support"),
    ("medical-coordination", "Medical assistance coordination"),
    ("disability-support", "Disability-related support"),
    ("caregiving", "Caregiving needs"),
    ("older-relatives", "Support for older family members"),
    ("children-dependants", "Support for children and dependants"),
    ("bereavement", "Bereavement"),
    ("displacement", "Family displacement"),
    ("domestic-emergency", "Domestic emergencies"),
    ("natural-disaster", "Natural disasters"),
    ("accident", "Accidents"),
    ("temporary-hardship", "Temporary hardship"),
    ("long-term-support", "Long-term welfare support"),
    ("other", "Other family-approved assistance"),
]


def seed(apps, schema_editor):
    WelfareCategory = apps.get_model("welfare", "WelfareCategory")
    for code, name in CATEGORIES:
        WelfareCategory.objects.get_or_create(family_group=None, code=code, defaults={"name": name, "is_system": True})


def unseed(apps, schema_editor):
    WelfareCategory = apps.get_model("welfare", "WelfareCategory")
    WelfareCategory.objects.filter(family_group=None, is_system=True, code__in=[c for c, _ in CATEGORIES]).delete()


class Migration(migrations.Migration):
    dependencies = [("welfare", "0001_initial")]

    operations = [migrations.RunPython(seed, unseed)]