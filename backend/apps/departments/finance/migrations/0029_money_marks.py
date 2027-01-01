import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('finance', '0028_accounts_held_by_a_relative'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='MoneyMark',
            fields=[
                ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('carrier_type', models.CharField(max_length=24)),
                ('carrier_id', models.UUIDField()),
                ('target_type', models.CharField(choices=[('business', 'Business'), ('property', 'Property'), ('deal', 'Deal'), ('part', 'Part of a property')], max_length=16)),
                ('target_id', models.UUIDField()),
                ('amount', models.DecimalField(decimal_places=2, help_text="In the carrier's own currency.", max_digits=18)),
                ('note', models.CharField(blank=True, max_length=255)),
                ('created_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('entity', models.ForeignKey(help_text='The book the carrier is in.', on_delete=django.db.models.deletion.PROTECT, related_name='marks', to='finance.financialentity')),
            ],
            options={
                'ordering': ['created_at'],
                'indexes': [models.Index(fields=['target_type', 'target_id'], name='finance_mon_target__d92a42_idx'), models.Index(fields=['carrier_type', 'carrier_id'], name='finance_mon_carrier_7b3f73_idx')],
                'constraints': [models.UniqueConstraint(fields=('carrier_type', 'carrier_id', 'target_type', 'target_id'), name='one_mark_per_carrier_and_place'), models.CheckConstraint(condition=models.Q(('amount__gt', 0)), name='mark_amount_above_zero')],
            },
        ),
    ]
