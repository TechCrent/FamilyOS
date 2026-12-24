"""Seed the initial system categories listed in D11 §5.1."""

from django.db import migrations

CATEGORIES = [
    ("personal-identification", "Personal identification"),
    ("family-genealogy", "Family and genealogy"),
    ("legal", "Legal documents"),
    ("property-land", "Property and land"),
    ("business-commercial", "Business and commercial"),
    ("finance-accounting", "Finance and accounting"),
    ("education-qualifications", "Education and qualifications"),
    ("employment", "Employment"),
    ("health-welfare", "Health and welfare"),
    ("governance-administration", "Governance and administration"),
    ("insurance", "Insurance"),
    ("contracts-agreements", "Contracts and agreements"),
    ("correspondence", "Correspondence"),
    ("meetings-minutes", "Meetings and minutes"),
    ("historical-archives", "Historical archives"),
    ("photographs-media", "Photographs and media"),
    ("projects-operations", "Projects and operations"),
    ("technical-system", "Technical and system records"),
    ("other", "Other"),
]


def seed(apps, schema_editor):
    DocumentCategory = apps.get_model("documents", "DocumentCategory")
    for code, name in CATEGORIES:
        DocumentCategory.objects.get_or_create(
            family_group=None, code=code, defaults={"name": name, "is_system": True}
        )


def unseed(apps, schema_editor):
    DocumentCategory = apps.get_model("documents", "DocumentCategory")
    DocumentCategory.objects.filter(
        family_group=None, is_system=True, code__in=[c for c, _ in CATEGORIES]
    ).delete()


class Migration(migrations.Migration):
    dependencies = [("documents", "0001_initial")]

    operations = [migrations.RunPython(seed, unseed)]
