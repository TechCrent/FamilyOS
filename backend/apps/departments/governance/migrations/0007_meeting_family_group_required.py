import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """Step 3 of 3: the family is now always known."""

    dependencies = [("governance", "0006_meeting_family_group_fill")]
    operations = [
        migrations.AlterField(
            model_name="meeting",
            name="family_group",
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="governance_meetings", to="families.familygroup"),
        ),
    ]
