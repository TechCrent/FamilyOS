from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("vault", "0002_succession")]

    operations = [
        migrations.AddField(model_name="vault", name="rotation_due", field=models.BooleanField(default=False)),
    ]
