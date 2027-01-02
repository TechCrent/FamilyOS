from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('places', '0005_building_requests'),
    ]

    operations = [
        migrations.AlterField(
            model_name='placerequest',
            name='kind',
            field=models.CharField(choices=[('register', 'Register'), ('to_family', 'Make it a family one'), ('to_private', 'Make it private'), ('delete', 'Delete'), ('claim', 'Confirm a share'), ('share_change', 'Change a share'), ('close_deal', 'Close a deal'), ('build_cost', 'Agree a building cost'), ('build_limit', 'Raise a building limit'), ('upkeep_limit', 'Raise an upkeep limit')], max_length=16),
        ),
    ]
