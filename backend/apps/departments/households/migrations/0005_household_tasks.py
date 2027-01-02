import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('households', '0004_home_currency'),
    ]

    operations = [
        migrations.AddField(
            model_name='cleaningoccurrence',
            name='for_member',
            field=models.ForeignKey(blank=True, help_text="Someone who can't open the app; the assignee passes it on.", null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='households.householdmember'),
        ),
        migrations.AddField(
            model_name='responsibility',
            name='for_member',
            field=models.ForeignKey(blank=True, help_text="Someone who can't open the app; the assignee passes it on.", null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='households.householdmember'),
        ),
    ]
