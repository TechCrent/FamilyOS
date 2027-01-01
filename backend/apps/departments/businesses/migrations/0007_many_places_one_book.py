from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('businesses', '0006_private_or_family'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='business',
            name='uniq_business_finance_book',
        ),
    ]
