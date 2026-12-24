# Hand-written for D05 stage 2.

import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("properties", "0003_existing_reviewed"),
        ("families", "0003_familylifeevent_familyrelationship"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="rentcharge",
            name="payment_id",
            field=models.UUIDField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="rentcharge",
            name="status",
            field=models.CharField(
                choices=[
                    ("unpaid", "Unpaid"),
                    ("payment_requested", "Payment requested"),
                    ("paid", "Paid through Finance"),
                ],
                default="unpaid",
                max_length=24,
            ),
        ),
        migrations.CreateModel(
            name="Contractor",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("name", models.CharField(max_length=255)),
                ("trade", models.CharField(max_length=128)),
                ("contact_reference", models.CharField(blank=True, help_text="D04 contact id, when there is one. Not a credential.", max_length=64)),
                ("status", models.CharField(choices=[("active", "Active"), ("suspended", "Suspended"), ("retired", "Retired")], default="active", max_length=16)),
                ("account", models.ForeignKey(blank=True, help_text="The contractor's own login, when they have one.", null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("created_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("family_group", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="contractors", to="families.familygroup")),
            ],
            options={"ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="ContractorEngagement",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("scope", models.TextField()),
                ("starts_on", models.DateField()),
                ("ends_on", models.DateField(blank=True, null=True)),
                ("contractor", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="engagements", to="properties.contractor")),
                ("created_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("property", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="engagements", to="properties.property")),
            ],
            options={"ordering": ["-starts_on"]},
        ),
        migrations.CreateModel(
            name="Inspection",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("timing", models.CharField(choices=[("scheduled", "Scheduled"), ("one_off", "One-off")], default="one_off", max_length=16)),
                ("purpose", models.CharField(max_length=255)),
                ("findings", models.TextField(blank=True)),
                ("status", models.CharField(choices=[("scheduled", "Scheduled"), ("in_progress", "In progress"), ("completed", "Completed"), ("cancelled", "Cancelled")], db_index=True, default="scheduled", max_length=16)),
                ("scheduled_on", models.DateField(blank=True, null=True)),
                ("history", models.JSONField(blank=True, default=list)),
                ("completed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("component", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to="properties.propertycomponent")),
                ("contractor", models.ForeignKey(blank=True, help_text="The contractor this inspection is about, when it is about one.", null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="inspections", to="properties.contractor")),
                ("created_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("property", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="inspections", to="properties.property")),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="Valuation",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=16)),
                ("currency", models.CharField(default="GHS", max_length=3)),
                ("as_of", models.DateField()),
                ("basis", models.TextField()),
                ("valued_by", models.CharField(max_length=255)),
                ("component", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to="properties.propertycomponent")),
                ("property", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="valuations", to="properties.property")),
                ("recorded_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-as_of"]},
        ),
        migrations.CreateModel(
            name="InsurancePolicy",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("provider_name", models.CharField(max_length=255)),
                ("policy_reference", models.CharField(max_length=128)),
                ("cover", models.TextField()),
                ("starts_on", models.DateField()),
                ("ends_on", models.DateField(db_index=True)),
                ("premium_reference", models.CharField(blank=True, help_text="A reference only. Not a ledger entry.", max_length=128)),
                ("last_reminded_on", models.DateField(blank=True, null=True)),
                ("property", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="policies", to="properties.property")),
                ("recorded_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["ends_on"]},
        ),
        migrations.CreateModel(
            name="UtilityAccount",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("kind", models.CharField(choices=[("electricity", "Electricity"), ("water", "Water"), ("gas", "Gas"), ("internet", "Internet"), ("other", "Other")], max_length=16)),
                ("account_reference", models.CharField(max_length=128)),
                ("provider_name", models.CharField(max_length=255)),
                ("notes", models.TextField(blank=True)),
                ("property", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="utilities", to="properties.property")),
                ("recorded_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["kind", "provider_name"]},
        ),
        migrations.CreateModel(
            name="MeterReading",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("read_on", models.DateField()),
                ("value", models.DecimalField(decimal_places=3, max_digits=14)),
                ("unit", models.CharField(max_length=32)),
                ("recorded_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("utility", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="readings", to="properties.utilityaccount")),
            ],
            options={"ordering": ["read_on", "created_at"]},
        ),
        migrations.CreateModel(
            name="FarmUnit",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("name", models.CharField(max_length=255)),
                ("use", models.CharField(max_length=255)),
                ("created_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("property", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="farm_units", to="properties.property")),
            ],
            options={"ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="LivestockGroup",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("species", models.CharField(max_length=128)),
                ("count", models.PositiveIntegerField()),
                ("as_of", models.DateField()),
                ("farm_unit", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="livestock", to="properties.farmunit")),
                ("property", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="livestock", to="properties.property")),
                ("recorded_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["species"]},
        ),
        migrations.CreateModel(
            name="LivestockMovement",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("kind", models.CharField(choices=[("born", "Born"), ("died", "Died"), ("sold", "Sold"), ("bought", "Bought"), ("transferred", "Transferred")], max_length=16)),
                ("quantity", models.PositiveIntegerField()),
                ("reason", models.TextField()),
                ("count_after", models.PositiveIntegerField()),
                ("group", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="movements", to="properties.livestockgroup")),
                ("recorded_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["created_at"]},
        ),
    ]
