from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("assistant", "0023_message_private"),
    ]

    operations = [
        migrations.AddField(
            model_name="assistantreminder",
            name="repeat",
            field=models.CharField(blank=True, db_default="", default="", max_length=8),
        ),
        migrations.AddField(
            model_name="assistantreminder",
            name="repeat_every",
            field=models.PositiveSmallIntegerField(db_default=1, default=1),
        ),
        migrations.AddField(
            model_name="assistantreminder",
            name="repeat_days",
            field=models.JSONField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="assistantreminder",
            name="repeat_from",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="assistantreminder",
            name="repeat_until",
            field=models.DateField(blank=True, null=True),
        ),
    ]
