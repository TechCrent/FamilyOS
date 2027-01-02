import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('finance', '0030_mark_existing_records'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='MoneySubmission',
            fields=[
                ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('target_type', models.CharField(max_length=16)),
                ('target_id', models.UUIDField()),
                ('direction', models.CharField(choices=[('in', 'Money in'), ('out', 'Money out')], max_length=3)),
                ('amount', models.DecimalField(decimal_places=2, max_digits=18)),
                ('currency', models.CharField(max_length=3)),
                ('date', models.DateField()),
                ('description', models.CharField(max_length=255)),
                ('document_id', models.UUIDField(blank=True, null=True)),
                ('status', models.CharField(choices=[('waiting', 'Waiting'), ('recorded', 'Recorded'), ('declined', 'Not recorded'), ('withdrawn', 'Taken back')], db_index=True, default='waiting', max_length=10)),
                ('decided_at', models.DateTimeField(blank=True, null=True)),
                ('decline_reason', models.CharField(blank=True, max_length=500)),
                ('reminded_at', models.DateTimeField(blank=True, null=True)),
                ('account', models.ForeignKey(blank=True, help_text='Chosen when it is confirmed.', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='finance.financialaccount')),
                ('category', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='finance.ledgeraccount')),
                ('decided_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('entity', models.ForeignKey(help_text='The book the place chose.', on_delete=django.db.models.deletion.PROTECT, related_name='submissions', to='finance.financialentity')),
                ('sender', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='money_sent', to=settings.AUTH_USER_MODEL)),
                ('transaction', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='finance.transaction')),
            ],
            options={
                'ordering': ['-created_at'],
                'indexes': [models.Index(fields=['target_type', 'target_id'], name='finance_mon_target__7d5498_idx'), models.Index(fields=['entity', 'status'], name='finance_mon_entity__ea8c4e_idx')],
                'constraints': [models.CheckConstraint(condition=models.Q(('amount__gt', 0)), name='submission_amount_above_zero')],
            },
        ),
    ]
