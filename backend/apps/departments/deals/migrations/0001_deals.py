import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('families', '0009_record_photos'),
        ('finance', '0028_accounts_held_by_a_relative'),
        ('identity', '0008_username_change_and_details'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='Deal',
            fields=[
                ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('is_archived', models.BooleanField(db_index=True, default=False)),
                ('archived_at', models.DateTimeField(blank=True, null=True)),
                ('archive_reason', models.TextField(blank=True)),
                ('public_id', models.CharField(editable=False, max_length=32, unique=True)),
                ('name', models.CharField(max_length=255)),
                ('what', models.TextField(blank=True)),
                ('ownership', models.CharField(choices=[('private', 'Private'), ('family', 'Family')], max_length=8)),
                ('currency', models.CharField(max_length=3)),
                ('starts_on', models.DateField(blank=True, null=True)),
                ('ends_on', models.DateField(blank=True, null=True)),
                ('expected_return', models.DecimalField(blank=True, decimal_places=2, max_digits=18, null=True)),
                ('holder', models.CharField(choices=[('us', 'We hold the money'), ('partner', 'A partner holds the money')], default='us', max_length=8)),
                ('profit_split', models.CharField(choices=[('money', 'By the money each put in'), ('equal', 'Equal shares'), ('agreed', 'Agreed percentages')], default='money', max_length=8)),
                ('loss_split', models.CharField(choices=[('money', 'By the money each put in'), ('equal', 'Equal shares'), ('agreed', 'Agreed percentages')], default='money', max_length=8)),
                ('status', models.CharField(choices=[('draft', 'Draft'), ('open', 'Open'), ('closing', 'Closing'), ('closed', 'Closed'), ('cancelled', 'Cancelled')], db_index=True, default='open', max_length=12)),
                ('notes', models.TextField(blank=True)),
                ('closing', models.JSONField(blank=True, default=dict)),
                ('closed_on', models.DateField(blank=True, null=True)),
                ('business_id', models.UUIDField(blank=True, help_text='The business this deal was turned into.', null=True)),
                ('copied_from', models.UUIDField(blank=True, null=True)),
                ('last_reminded_on', models.DateField(blank=True, null=True)),
                ('account', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to='finance.financialaccount')),
                ('created_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('entity', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='deals', to='finance.financialentity')),
                ('family_group', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='deals', to='families.familygroup')),
                ('investment', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='deals', to='finance.investment')),
                ('owner_person', models.ForeignKey(blank=True, help_text='For a private deal: whose it is.', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='owned_deals', to='identity.person')),
                ('run_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'ordering': ['-created_at'],
            },
        ),
        migrations.CreateModel(
            name='DealPartner',
            fields=[
                ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('name', models.CharField(blank=True, max_length=255)),
                ('ours', models.BooleanField(default=False)),
                ('put_in', models.DecimalField(decimal_places=2, default=0, help_text='Kept up to date from the moves; never typed in.', max_digits=18)),
                ('percent', models.DecimalField(blank=True, decimal_places=4, help_text='Their share when the split is agreed.', max_digits=7, null=True)),
                ('agreed_at', models.DateTimeField(blank=True, help_text='When a family member said yes to being named.', null=True)),
                ('confirmed_at', models.DateTimeField(blank=True, null=True)),
                ('proof_document_id', models.UUIDField(blank=True, null=True)),
                ('dispute_note', models.TextField(blank=True)),
                ('disputed_at', models.DateTimeField(blank=True, null=True)),
                ('confirmed_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('deal', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='partners', to='deals.deal')),
                ('person', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to='identity.person')),
            ],
            options={
                'ordering': ['-ours', 'created_at'],
            },
        ),
        migrations.CreateModel(
            name='DealMove',
            fields=[
                ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('seq', models.PositiveIntegerField(default=1, help_text="Its place in the deal's history; newest has the highest.")),
                ('kind', models.CharField(choices=[('put_in', 'Money put in'), ('cost', 'A cost'), ('money_back', 'Money back'), ('share_paid', 'A share paid out'), ('settle', 'Closing'), ('reverse', 'Undone'), ('carried', 'Brought over from the last owner')], max_length=12)),
                ('status', models.CharField(choices=[('waiting', 'Waiting for the keeper'), ('recorded', 'Recorded'), ('declined', 'Not confirmed'), ('withdrawn', 'Taken back')], db_index=True, default='recorded', max_length=10)),
                ('amount', models.DecimalField(decimal_places=2, max_digits=18)),
                ('date', models.DateField()),
                ('note', models.CharField(blank=True, max_length=255)),
                ('reason', models.CharField(blank=True, max_length=255)),
                ('account', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to='finance.financialaccount')),
                ('activity', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to='finance.investmentactivity')),
                ('answered_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('deal', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='moves', to='deals.deal')),
                ('journal', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to='finance.journalentry')),
                ('recorded_by', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('reverses', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='reversal', to='deals.dealmove')),
                ('undone_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to='deals.dealmove')),
                ('partner', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='moves', to='deals.dealpartner')),
            ],
            options={
                'ordering': ['-seq'],
            },
        ),
        migrations.AddIndex(
            model_name='deal',
            index=models.Index(fields=['family_group', 'status'], name='deals_deal_family__964937_idx'),
        ),
        migrations.AddConstraint(
            model_name='dealpartner',
            constraint=models.UniqueConstraint(condition=models.Q(('ours', True)), fields=('deal',), name='uniq_deal_our_side'),
        ),
        migrations.AddConstraint(
            model_name='dealpartner',
            constraint=models.UniqueConstraint(condition=models.Q(('ours', False), ('person__isnull', False)), fields=('deal', 'person'), name='uniq_deal_partner_person'),
        ),
        migrations.AddIndex(
            model_name='dealmove',
            index=models.Index(fields=['deal', 'status'], name='deals_dealm_deal_id_534f7b_idx'),
        ),
        migrations.AddConstraint(
            model_name='dealmove',
            constraint=models.UniqueConstraint(fields=('deal', 'seq'), name='uniq_deal_move_seq'),
        ),
    ]
