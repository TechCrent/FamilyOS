import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('businesses', '0007_many_places_one_book'),
        ('properties', '0013_building_work'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='rentpayment',
            name='payer_transaction_id',
            field=models.UUIDField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name='OperatingAgreement',
            fields=[
                ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('kind', models.CharField(choices=[('owned', 'Same owner'), ('lease', 'Rents it'), ('management', 'Manages it for the owner')], max_length=12)),
                ('status', models.CharField(choices=[('offered', 'Waiting for the business'), ('active', 'Running it'), ('declined', 'Turned down'), ('withdrawn', 'Withdrawn'), ('ended', 'Ended')], db_index=True, default='offered', max_length=12)),
                ('starts_on', models.DateField()),
                ('ends_on', models.DateField(blank=True, null=True)),
                ('repair_limit', models.DecimalField(decimal_places=2, default=0, max_digits=14)),
                ('rent_amount', models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True)),
                ('rent_frequency', models.CharField(blank=True, max_length=16)),
                ('notes', models.TextField(blank=True)),
                ('answered_at', models.DateTimeField(blank=True, null=True)),
                ('end_reason', models.TextField(blank=True)),
                ('history', models.JSONField(blank=True, default=list)),
                ('answered_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('business', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='operates', to='businesses.business')),
                ('component', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to='properties.propertycomponent')),
                ('ended_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('offered_by', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('property', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='operators', to='properties.property')),
                ('tenancy', models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='operated_under', to='properties.tenancy')),
            ],
            options={
                'ordering': ['-created_at'],
            },
        ),
    ]
