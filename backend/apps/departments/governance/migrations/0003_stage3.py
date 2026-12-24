# Stage 3: weighted and proxy voting, ranked elections, disputes, succession.

import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("governance", "0002_phase2"),
        ("identity", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="proposal",
            name="outcome_disputed",
            field=models.BooleanField(
                default=False,
                help_text="An upheld dispute. The recorded result stays; it is no longer treated as settled.",
            ),
        ),
        migrations.AddField(
            model_name="voterecord",
            name="weight",
            field=models.PositiveIntegerField(default=1),
        ),
        migrations.AddField(
            model_name="voterecord",
            name="via_proxy",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="ballot",
            name="weight",
            field=models.PositiveIntegerField(default=1),
        ),
        migrations.AddField(
            model_name="ballot",
            name="via_proxy",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="election",
            name="method",
            field=models.CharField(
                choices=[("plurality", "Plurality"), ("ranked", "Ranked (instant runoff)")],
                default="plurality",
                max_length=16,
            ),
        ),
        migrations.AddField(
            model_name="election",
            name="outcome_disputed",
            field=models.BooleanField(
                default=False,
                help_text="An upheld dispute. The winners field is left as certified; the result is no longer treated as settled.",
            ),
        ),
        migrations.AddField(
            model_name="electionvoterecord",
            name="ranking",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name="electionballot",
            name="ranking",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AlterField(
            model_name="electionballot",
            name="candidate",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="+",
                to="governance.candidate",
            ),
        ),
        migrations.CreateModel(
            name="WeightedElectorate",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("weight", models.PositiveIntegerField()),
                ("person", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="identity.person")),
                ("proposal", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="weights", to="governance.proposal")),
            ],
        ),
        migrations.CreateModel(
            name="VoteProxy",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("starts_at", models.DateTimeField()),
                ("ends_at", models.DateTimeField()),
                ("appointed_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("principal", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="identity.person")),
                ("proposal", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="proxies", to="governance.proposal")),
                ("proxy", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="identity.person")),
            ],
        ),
        migrations.CreateModel(
            name="Dispute",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("reason", models.TextField()),
                ("status", models.CharField(choices=[("open", "Open"), ("under_review", "Under review"), ("upheld", "Upheld"), ("dismissed", "Dismissed")], db_index=True, default="open", max_length=16)),
                ("review_reason", models.TextField(blank=True)),
                ("election", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="disputes", to="governance.election")),
                ("proposal", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="disputes", to="governance.proposal")),
                ("raised_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("reviewer", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="SuccessionPlan",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("basis", models.TextField()),
                ("text", models.TextField()),
                ("status", models.CharField(choices=[("draft", "Draft"), ("active", "Active"), ("superseded", "Superseded")], db_index=True, default="draft", max_length=16)),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("office", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="succession_plans", to="governance.office")),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="SuccessionSuccessor",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("position", models.PositiveSmallIntegerField()),
                ("person", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="identity.person")),
                ("plan", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="successors", to="governance.successionplan")),
            ],
            options={"ordering": ["position"]},
        ),
        migrations.CreateModel(
            name="IncapacityNote",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("kind", models.CharField(choices=[("temporary_absence", "Temporary absence"), ("specific_duty", "Unable to perform a specific responsibility"), ("prolonged", "Prolonged incapacity, as recorded by the family"), ("legally_established", "Legally established incapacity, as recorded")], max_length=32)),
                ("noted_on", models.DateField()),
                ("note", models.TextField()),
                ("office", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="incapacity_notes", to="governance.office")),
                ("person", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="identity.person")),
                ("recorded_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-noted_on", "-created_at"]},
        ),
        migrations.AddConstraint(
            model_name="weightedelectorate",
            constraint=models.UniqueConstraint(fields=("proposal", "person"), name="one_weight_per_voter"),
        ),
        migrations.AddConstraint(
            model_name="weightedelectorate",
            constraint=models.CheckConstraint(condition=models.Q(weight__gte=1), name="gov_weight_at_least_one"),
        ),
        migrations.AddConstraint(
            model_name="voteproxy",
            constraint=models.UniqueConstraint(fields=("proposal", "principal"), name="one_proxy_per_voter"),
        ),
        migrations.AddConstraint(
            model_name="voteproxy",
            constraint=models.CheckConstraint(condition=~models.Q(principal_id=models.F("proxy_id")), name="gov_proxy_not_self"),
        ),
        migrations.AddConstraint(
            model_name="dispute",
            constraint=models.CheckConstraint(
                condition=models.Q(proposal__isnull=False, election__isnull=True) | models.Q(proposal__isnull=True, election__isnull=False),
                name="dispute_one_subject",
            ),
        ),
        migrations.AddConstraint(
            model_name="successionsuccessor",
            constraint=models.UniqueConstraint(fields=("plan", "position"), name="succession_order"),
        ),
        migrations.AddConstraint(
            model_name="successionsuccessor",
            constraint=models.UniqueConstraint(fields=("plan", "person"), name="succession_person_once"),
        ),
    ]
