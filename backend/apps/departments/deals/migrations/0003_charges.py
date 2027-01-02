from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('deals', '0002_move_transaction'),
    ]

    operations = [
        migrations.AddField(
            model_name='dealmove',
            name='charge',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=18, null=True),
        ),
        migrations.AddField(
            model_name='dealmove',
            name='charge_movement',
            field=models.CharField(blank=True, db_default='', max_length=16),
        ),
    ]
