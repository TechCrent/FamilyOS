import django.db.models.deletion
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('approvals', '0005_chain_existing_decisions'),
        ('families', '0009_record_photos'),
        ('identity', '0008_username_change_and_details'),
        ('places', '0002_private_books_have_owners'),
    ]

    operations = [
        migrations.CreateModel(
            name='PlaceSuccessor',
            fields=[
                ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('target_type', models.CharField(blank=True, max_length=32)),
                ('target_id', models.UUIDField(blank=True, db_index=True, null=True)),
                ('position', models.PositiveSmallIntegerField(default=1)),
                ('answer', models.CharField(choices=[('asked', 'Asked'), ('yes', 'Agreed'), ('no', 'Declined')], default='asked', max_length=8)),
                ('answered_at', models.DateTimeField(blank=True, null=True)),
                ('family_group', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='+', to='families.familygroup')),
                ('owner', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='+', to='identity.person')),
                ('person', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='+', to='identity.person')),
            ],
            options={
                'ordering': ['position', 'created_at'],
            },
        ),
        migrations.CreateModel(
            name='Handover',
            fields=[
                ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('target_type', models.CharField(max_length=32)),
                ('target_id', models.UUIDField(db_index=True)),
                ('target_name', models.CharField(max_length=255)),
                ('cause', models.CharField(choices=[('death', 'Death'), ('left', 'Left the family'), ('illness', 'Serious illness'), ('suspended', 'Suspended for now')], max_length=12)),
                ('status', models.CharField(choices=[('waiting', 'Waiting'), ('offered', 'Offered'), ('choosing', 'The console and an adult are choosing'), ('caretaker', 'Looked after'), ('done', 'Handed over'), ('cancelled', 'Called off')], db_index=True, default='waiting', max_length=12)),
                ('starts_at', models.DateTimeField()),
                ('offer_ends_at', models.DateTimeField(blank=True, null=True)),
                ('passed_over', models.JSONField(blank=True, default=list, help_text='Successors who declined or could not take it, by person id.')),
                ('closed_at', models.DateTimeField(blank=True, null=True)),
                ('approval', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='approvals.approvalrequest')),
                ('family_group', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='+', to='families.familygroup')),
                ('from_person', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='+', to='identity.person')),
                ('offered_to', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='identity.person')),
                ('to_person', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='identity.person')),
            ],
            options={
                'ordering': ['-created_at'],
                'constraints': [models.UniqueConstraint(condition=models.Q(('status__in', ['waiting', 'offered', 'choosing', 'caretaker'])), fields=('target_type', 'target_id'), name='uniq_open_handover')],
            },
        ),
    ]
