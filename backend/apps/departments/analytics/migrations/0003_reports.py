# Phase 2: private report definitions, immutable runs, and KPI definitions.

import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("analytics", "0002_dashboard_widgets"),
        ("families", "0004_stage2"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ReportDefinition",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("title", models.CharField(max_length=255)),
                ("description", models.TextField(blank=True)),
                ("source_codes", models.JSONField(blank=True, default=list)),
                ("family_group", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="+", to="families.familygroup")),
                ("owner", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "ordering": ["-created_at"],
            },
        ),
        migrations.CreateModel(
            name="ReportRun",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("status", models.CharField(choices=[("ok", "Complete"), ("partial", "Incomplete"), ("failed", "Failed")], max_length=8)),
                ("snapshot", models.JSONField(blank=True, default=dict)),
                ("results", models.JSONField(blank=True, default=list)),
                ("definition", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="runs", to="analytics.reportdefinition")),
                ("family_group", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="+", to="families.familygroup")),
                ("owner", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "ordering": ["-created_at"],
            },
        ),
        migrations.CreateModel(
            name="KpiDefinition",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("title", models.CharField(max_length=255)),
                ("source_code", models.CharField(max_length=128)),
                ("target", models.DecimalField(decimal_places=4, max_digits=14)),
                ("direction", models.CharField(choices=[("at_least", "At least"), ("at_most", "At most")], max_length=16)),
                ("unit", models.CharField(blank=True, max_length=32)),
                ("family_group", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="+", to="families.familygroup")),
                ("owner", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "ordering": ["-created_at"],
            },
        ),
    ]
