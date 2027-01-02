import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('deals', '0001_deals'),
        ('finance', '0031_money_submissions'),
    ]

    operations = [
        migrations.AddField(
            model_name='dealmove',
            name='transaction',
            field=models.OneToOneField(blank=True, help_text='The money record of what went through one of our accounts.', null=True, on_delete=django.db.models.deletion.PROTECT, related_name='deal_move', to='finance.transaction'),
        ),
    ]
