"""Batch 14: a saved report and a KPI as D01 widgets. Each widget names its report or KPI in its
config; the figures come from D19 for the viewer, so no extra permission is needed."""

from django.db import migrations

WIDGETS = [
    ("d19.saved_report", "A saved report", "d19.report", "Your saved report's latest figures, with Open report."),
    ("d19.kpi_widget", "A KPI", "d19.kpi", "Your KPI against its target, worked out by D19."),
]


def seed(apps, schema_editor):
    WidgetDefinition = apps.get_model("dashboards", "WidgetDefinition")
    for code, title, source, description in WIDGETS:
        WidgetDefinition.objects.get_or_create(
            code=code,
            defaults={
                "title": title, "department": "D19", "data_source": source, "description": description,
                "required_permissions": [], "default_width": 4, "default_height": 2,
                "config_schema": {"report_id" if source == "d19.report" else "kpi_id": "uuid"},
            },
        )


def unseed(apps, schema_editor):
    apps.get_model("dashboards", "WidgetDefinition").objects.filter(code__in=[w[0] for w in WIDGETS]).delete()


class Migration(migrations.Migration):
    dependencies = [("analytics", "0004_scenario_reportsubscription"), ("dashboards", "0004_alter_widgetdefinition_department")]

    operations = [migrations.RunPython(seed, unseed)]
