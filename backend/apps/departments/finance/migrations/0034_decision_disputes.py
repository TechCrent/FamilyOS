import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('approvals', '0005_chain_existing_decisions'),
        ('finance', '0033_charge_category'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='DecisionDispute',
            fields=[
                ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('source_type', models.CharField(choices=[('payment', 'Payment or money request'), ('claim', 'Expense claim')], max_length=8)),
                ('source_id', models.UUIDField()),
                ('decision_key', models.CharField(help_text='Which decision this is about: a later one is a different matter.', max_length=64)),
                ('verdict', models.CharField(max_length=8)),
                ('reason', models.TextField()),
                ('status', models.CharField(choices=[('open', 'Waiting for the console'), ('vote', 'Family vote open'), ('kept', 'Decision kept'), ('changed', 'Decision changed'), ('withdrawn', 'Taken back'), ('lapsed', 'No longer needed')], db_index=True, default='open', max_length=9)),
                ('answer', models.TextField(blank=True)),
                ('closed_at', models.DateTimeField(blank=True, null=True)),
                ('answered_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('approval_request', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='approvals.approvalrequest')),
                ('decided_by', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('entity', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='decision_disputes', to='finance.financialentity')),
                ('raised_by', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'ordering': ['-created_at'],
                'indexes': [models.Index(fields=['entity', 'source_id'], name='finance_dec_entity__03a583_idx')],
                'constraints': [models.UniqueConstraint(condition=models.Q(('status__in', ['open', 'vote'])), fields=('source_type', 'source_id'), name='one_open_dispute_per_decision')],
            },
        ),
    ]
