import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('identity', '0008_username_change_and_details'),
        ('tasks', '0009_repeat_on_chosen_days'),
    ]

    operations = [
        migrations.AddField(
            model_name='task',
            name='for_person',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='identity.person'),
        ),
        migrations.AlterField(
            model_name='task',
            name='owner_type',
            field=models.CharField(choices=[('personal', 'An individual'), ('family', 'The family group'), ('business', 'A business'), ('property', 'A property'), ('legal_entity', 'A legal entity'), ('household', 'A household')], max_length=16),
        ),
    ]
