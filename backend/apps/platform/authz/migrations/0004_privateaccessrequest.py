import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('audit', '0002_initial'),
        ('authz', '0003_delegatedauthority_delegatedauthorityscope_and_more'),
        ('families', '0004_stage2'),
        ('identity', '0004_console_steward'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='PrivateAccessRequest',
            fields=[
                ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('department', models.CharField(max_length=8)),
                ('resource_type', models.CharField(max_length=128)),
                ('resource_id', models.CharField(blank=True, max_length=64)),
                ('reason', models.TextField()),
                ('kind', models.CharField(choices=[('consent', 'Member consent'), ('vote', 'Family vote')], default='consent', max_length=16)),
                ('status', models.CharField(choices=[('pending', 'Awaiting the member'), ('vote', 'Family vote open'), ('approved', 'Approved'), ('rejected', 'Rejected'), ('expired', 'Expired'), ('revoked', 'Revoked')], db_index=True, default='pending', max_length=16)),
                ('access_level', models.CharField(choices=[('view', 'View'), ('edit', 'View and edit')], default='view', max_length=16)),
                ('is_emergency', models.BooleanField(default=False)),
                ('objection', models.TextField(blank=True)),
                ('deadline_at', models.DateTimeField(blank=True, null=True)),
                ('decided_at', models.DateTimeField(blank=True, null=True)),
                ('approval_request_id', models.UUIDField(blank=True, db_index=True, null=True)),
                ('audit_record', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='audit.auditrecord')),
                ('decided_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='private_access_decisions', to=settings.AUTH_USER_MODEL)),
                ('family_group', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='private_access_requests', to='families.familygroup')),
                ('grant', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='private_access_requests', to='authz.emergencyaccessgrant')),
                ('requester', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='private_access_requests', to=settings.AUTH_USER_MODEL)),
                ('subject', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='private_access_requests', to='identity.person')),
            ],
            options={
                'ordering': ['-created_at'],
                'indexes': [models.Index(fields=['family_group', 'status'], name='authz_priva_family__87b7ef_idx'), models.Index(fields=['subject', 'status'], name='authz_priva_subject_796f56_idx')],
            },
        ),
    ]
