"""Add D19 datasets to D01's dashboard widget catalogue. The widgets need no
extra permission: each computes only what the viewer may already see."""

from django.db import migrations

WIDGETS = [
    ("d19.tasks_by_status", "Tasks by status", "D09", "d09.tasks.by_status"),
    ("d19.tasks_overdue", "Overdue tasks", "D09", "d09.tasks.overdue"),
    ("d19.events_next_8_weeks", "Events in the next 8 weeks", "D08", "d08.events.next_8_weeks"),
    ("d19.documents_by_category", "Documents by category", "D11", "d11.documents.by_category"),
    ("d19.offices_occupancy", "Governance offices filled", "D14", "d14.offices.occupancy"),
    ("d19.education_current_status", "Current education status", "D16", "d16.education.current_status"),
    ("d19.household_occupants", "Household occupants by type", "D17", "d17.households.occupants"),
    ("d19.applications_by_status", "Applications by catalogue status", "D18", "d18.applications.by_status"),
]


def seed(apps, schema_editor):
    WidgetDefinition = apps.get_model("dashboards", "WidgetDefinition")
    for code, title, department, source in WIDGETS:
        WidgetDefinition.objects.get_or_create(
            code=code,
            defaults={
                "title": title, "department": department, "data_source": source,
                "description": "Computed by D19 from records you are allowed to see.",
                "required_permissions": [], "default_width": 6, "default_height": 3,
            },
        )


def unseed(apps, schema_editor):
    apps.get_model("dashboards", "WidgetDefinition").objects.filter(code__in=[w[0] for w in WIDGETS]).delete()


class Migration(migrations.Migration):
    dependencies = [("analytics", "0001_initial"), ("dashboards", "0003_initial")]

    operations = [migrations.RunPython(seed, unseed)]
