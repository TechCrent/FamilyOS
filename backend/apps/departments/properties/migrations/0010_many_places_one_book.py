from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('properties', '0009_private_waiting_become_approved'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='property',
            name='uniq_property_finance_book',
        ),
    ]
