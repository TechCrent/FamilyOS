from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("assistant", "0011_easy_mode")]

    operations = [
        migrations.AddField(model_name="personalassistantsetting", name="blocked",
                            field=models.BooleanField(default=False)),
        migrations.AddField(model_name="personalassistantsetting", name="monthly_limit_usd",
                            field=models.DecimalField(blank=True, decimal_places=2, max_digits=8, null=True)),
        migrations.AddField(model_name="personalassistantsetting", name="usage_warned",
                            field=models.DateField(blank=True, null=True)),
        migrations.AddField(model_name="assistantreminder", name="question",
                            field=models.CharField(blank=True, default="", max_length=1000)),
    ]
