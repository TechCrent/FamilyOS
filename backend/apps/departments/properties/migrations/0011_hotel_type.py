from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('properties', '0010_many_places_one_book'),
    ]

    operations = [
        migrations.AlterField(
            model_name='property',
            name='property_type',
            field=models.CharField(choices=[('residential', 'Residential'), ('commercial', 'Commercial'), ('hotel', 'Hotel or guest house'), ('office', 'Office'), ('shop', 'Shop'), ('warehouse', 'Warehouse'), ('agricultural', 'Agricultural'), ('farm', 'Farm'), ('plantation', 'Plantation'), ('land', 'Undeveloped land'), ('other', 'Other')], default='residential', max_length=32),
        ),
    ]
