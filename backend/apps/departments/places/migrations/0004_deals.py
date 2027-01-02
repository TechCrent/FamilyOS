from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('places', '0003_successors_and_handovers'),
    ]

    operations = [
        migrations.AlterField(
            model_name='placerequest',
            name='kind',
            field=models.CharField(choices=[('register', 'Register'), ('to_family', 'Make it a family one'), ('to_private', 'Make it private'), ('delete', 'Delete'), ('claim', 'Confirm a share'), ('share_change', 'Change a share'), ('close_deal', 'Close a deal')], max_length=16),
        ),
    ]
