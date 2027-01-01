
import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('approvals', '0005_chain_existing_decisions'),
        ('families', '0009_record_photos'),
        ('identity', '0008_username_change_and_details'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='PlaceRequest',
            fields=[
                ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('kind', models.CharField(choices=[('register', 'Register'), ('to_family', 'Make it a family one'), ('to_private', 'Make it private'), ('delete', 'Delete'), ('claim', 'Confirm a share'), ('share_change', 'Change a share')], max_length=16)),
                ('target_type', models.CharField(max_length=32)),
                ('target_id', models.UUIDField(db_index=True)),
                ('target_name', models.CharField(max_length=255)),
                ('private', models.BooleanField(default=False)),
                ('reason', models.TextField(blank=True)),
                ('status', models.CharField(choices=[('waiting', 'Waiting for an answer'), ('sent_back', 'Sent back for more information'), ('done', 'Done'), ('rejected', 'Turned down'), ('withdrawn', 'Withdrawn'), ('lapsed', 'No longer possible'), ('failed', 'Could not be carried out'), ('restored', 'Restored'), ('erased', 'Erased'), ('kept', 'Kept hidden')], db_index=True, default='waiting', max_length=12)),
                ('fingerprint', models.CharField(blank=True, max_length=64)),
                ('details', models.JSONField(blank=True, default=dict)),
                ('cascaded', models.JSONField(blank=True, default=dict, help_text='What was hidden with it, so a restore brings back exactly that.')),
                ('note', models.TextField(blank=True)),
                ('goes_ahead_at', models.DateTimeField(blank=True, db_index=True, null=True)),
                ('restorable_until', models.DateTimeField(blank=True, db_index=True, null=True)),
                ('restored_at', models.DateTimeField(blank=True, null=True)),
                ('closed_at', models.DateTimeField(blank=True, null=True)),
                ('approval', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='approvals.approvalrequest')),
                ('family_group', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='+', to='families.familygroup')),
                ('requester', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('restored_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'ordering': ['-created_at'],
                'indexes': [models.Index(fields=['family_group', 'status'], name='places_plac_family__b5ca44_idx'), models.Index(fields=['target_type', 'target_id'], name='places_plac_target__77e381_idx')],
                'constraints': [models.UniqueConstraint(condition=models.Q(('status__in', ['waiting', 'sent_back'])), fields=('target_type', 'target_id', 'kind'), name='uniq_open_place_request')],
            },
        ),
    ]
