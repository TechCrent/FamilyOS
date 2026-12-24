from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("assistant", "0010_member_usage_and_offers")]

    operations = [
        migrations.AddField(model_name="personalassistantsetting", name="easy_mode",
                            field=models.BooleanField(default=False)),
    ]
