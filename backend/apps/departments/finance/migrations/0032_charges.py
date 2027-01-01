import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('families', '0009_record_photos'),
        ('finance', '0031_money_submissions'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='ChargeProvider',
            fields=[
                ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('slug', models.CharField(blank=True, max_length=32)),
                ('name', models.CharField(max_length=80)),
                ('kind', models.CharField(choices=[('bank', 'Bank'), ('mobile', 'Mobile money')], max_length=8)),
                ('rates', models.JSONField(blank=True, default=dict)),
                ('source', models.CharField(blank=True, max_length=160)),
                ('checked', models.BooleanField(default=True)),
                ('is_archived', models.BooleanField(default=False)),
            ],
            options={
                'ordering': ['name'],
            },
        ),
        migrations.AddField(
            model_name='financialaccount',
            name='charge_rates',
            field=models.JSONField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='transaction',
            name='charge_of',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='charges', to='finance.transaction'),
        ),
        migrations.AddConstraint(
            model_name='transaction',
            constraint=models.UniqueConstraint(condition=models.Q(('charge_of__isnull', False), models.Q(('status__in', ['reversed', 'cancelled']), _negated=True)), fields=('charge_of',), name='one_live_charge_per_payment'),
        ),
        migrations.AddField(
            model_name='chargeprovider',
            name='changed_by',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='chargeprovider',
            name='entity',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='charge_providers', to='finance.financialentity'),
        ),
        migrations.AddField(
            model_name='chargeprovider',
            name='family_group',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='+', to='families.familygroup'),
        ),
        migrations.AddField(
            model_name='financialaccount',
            name='provider',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='accounts', to='finance.chargeprovider'),
        ),
        migrations.AddConstraint(
            model_name='chargeprovider',
            constraint=models.UniqueConstraint(condition=models.Q(('slug', ''), _negated=True), fields=('family_group', 'slug'), name='one_starting_provider_each'),
        ),
    ]
