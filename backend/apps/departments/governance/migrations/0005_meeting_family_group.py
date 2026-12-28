import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """Step 1 of 3: a meeting may belong to the whole family (no body). Added empty, filled in by 0006.
    Going back needs every whole-family meeting removed first: they have no body to return to."""

    dependencies = [
        ("families", "0001_initial"),
        ("governance", "0004_meeting_answers"),
    ]

    operations = [
        migrations.AlterField(
            model_name="meeting",
            name="body",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="meetings", to="governance.governancebody"),
        ),
        migrations.AddField(
            model_name="meeting",
            name="family_group",
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE, related_name="governance_meetings", to="families.familygroup"),
        ),
    ]
