# Hand-written in the households 0002 style.

import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("businesses", "0003_existing_workspaces"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="CommercialParty",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("name", models.CharField(max_length=255)),
                ("kind", models.CharField(choices=[("customer", "Customer"), ("supplier", "Supplier"), ("both", "Customer and supplier")], max_length=16)),
                ("contact_id", models.CharField(blank=True, help_text="D04 contact id. Details stay in the directory.", max_length=64)),
                ("status", models.CharField(choices=[("active", "Active"), ("inactive", "Inactive")], default="active", max_length=16)),
                ("private_notes", models.TextField(blank=True)),
                ("business", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="parties", to="businesses.business")),
                ("recorded_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "verbose_name_plural": "commercial parties",
                "ordering": ["name"],
            },
        ),
        migrations.CreateModel(
            name="CommercialContract",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("title", models.CharField(max_length=255)),
                ("kind", models.CharField(choices=[("customer", "Customer"), ("supplier", "Supplier"), ("other", "Other")], max_length=16)),
                ("status", models.CharField(choices=[("draft", "Draft"), ("active", "Active"), ("ended", "Ended"), ("disputed", "Disputed")], default="draft", max_length=16)),
                ("starts_on", models.DateField(blank=True, null=True)),
                ("ends_on", models.DateField(blank=True, db_index=True, null=True)),
                ("value_reference", models.CharField(blank=True, help_text="Text amount for reference. Not a journal entry.", max_length=128)),
                ("document_id", models.CharField(blank=True, help_text="D11 document id.", max_length=64)),
                ("posted_to_finance", models.BooleanField(default=False, help_text="Always false. Money stays in D07.")),
                ("reminded_on", models.DateField(blank=True, null=True)),
                ("history", models.JSONField(blank=True, default=list)),
                ("business", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="contracts", to="businesses.business")),
                ("owner", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("party", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="contracts", to="businesses.commercialparty")),
                ("recorded_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "ordering": ["-created_at"],
            },
        ),
        migrations.CreateModel(
            name="BusinessProject",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("name", models.CharField(max_length=255)),
                ("status", models.CharField(choices=[("planned", "Planned"), ("active", "Active"), ("paused", "Paused"), ("completed", "Completed"), ("cancelled", "Cancelled")], default="planned", max_length=16)),
                ("starts_on", models.DateField(blank=True, null=True)),
                ("ends_on", models.DateField(blank=True, null=True)),
                ("task_id", models.CharField(blank=True, help_text="D09 task id the actor can already see. Tasks are not created here.", max_length=64)),
                ("completion_note", models.TextField(blank=True)),
                ("cancel_reason", models.TextField(blank=True)),
                ("history", models.JSONField(blank=True, default=list)),
                ("business", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="projects", to="businesses.business")),
                ("lead", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("recorded_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "ordering": ["name"],
            },
        ),
        migrations.AddField(
            model_name="businessproject",
            name="members",
            field=models.ManyToManyField(blank=True, related_name="+", to=settings.AUTH_USER_MODEL),
        ),
        migrations.CreateModel(
            name="ProjectMilestone",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("name", models.CharField(max_length=255)),
                ("due_on", models.DateField(blank=True, null=True)),
                ("status", models.CharField(choices=[("open", "Open"), ("done", "Done")], default="open", max_length=8)),
                ("project", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="milestones", to="businesses.businessproject")),
            ],
            options={
                "ordering": ["due_on", "name"],
            },
        ),
    ]
