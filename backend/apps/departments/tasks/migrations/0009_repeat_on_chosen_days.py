from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("tasks", "0008_medium_priority"),
    ]

    operations = [
        migrations.AddField(
            model_name="taskseries",
            name="weekdays",
            field=models.JSONField(blank=True, db_default=[], default=list, help_text="0 = Monday to 6 = Sunday; empty = the first day's weekday."),
        ),
    ]
