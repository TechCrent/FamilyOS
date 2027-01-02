import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('families', '0009_record_photos'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='lifestatusreport',
            name='alone_from_start',
            field=models.BooleanField(db_default=False, default=False, help_text='Nobody else could confirm it when it was reported, and the person was told so.'),
        ),
        migrations.AddField(
            model_name='lifestatusreport',
            name='proof_accepted_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='lifestatusreport',
            name='proof_accepted_file',
            field=models.UUIDField(blank=True, help_text='The very file that was accepted, or confirmed with; a newer version is another proof.', null=True),
        ),
        migrations.AddField(
            model_name='lifestatusreport',
            name='proof_checked_by',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='lifestatusreport',
            name='proof_document_id',
            field=models.UUIDField(blank=True, help_text='Proof the only other adult attached before confirming a death alone.', null=True),
        ),
        migrations.AddField(
            model_name='lifestatusreport',
            name='proof_refusal',
            field=models.CharField(blank=True, db_default='', default='', help_text="Why the console didn't accept the proof.", max_length=500),
        ),
    ]
