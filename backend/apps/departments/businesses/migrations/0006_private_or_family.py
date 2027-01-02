
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('businesses', '0005_one_book_each'),
        ('identity', '0008_username_change_and_details'),
    ]

    operations = [
        migrations.AddField(
            model_name='business',
            name='owner_person',
            field=models.ForeignKey(blank=True, help_text='For a private business: whose it is.', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='owned_businesses', to='identity.person'),
        ),
        migrations.AddField(
            model_name='business',
            name='ownership',
            field=models.CharField(blank=True, choices=[('private', 'Private'), ('family', 'Family')], default='', max_length=8),
        ),
    ]
