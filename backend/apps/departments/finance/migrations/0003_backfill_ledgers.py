"""Give entities created before Phase 2 their chart of accounts, and their
existing accounts a ledger account, so every entity can post journals."""

from django.db import migrations


def forwards(apps, schema_editor):
    from apps.departments.finance.ledger import DEFAULT_CHART

    FinancialEntity = apps.get_model("finance", "FinancialEntity")
    LedgerAccount = apps.get_model("finance", "LedgerAccount")
    FinancialAccount = apps.get_model("finance", "FinancialAccount")
    liability_types = {"credit", "liability"}
    for entity in FinancialEntity.objects.all():
        existing = set(LedgerAccount.objects.filter(entity=entity).values_list("code", flat=True))
        LedgerAccount.objects.bulk_create([
            LedgerAccount(entity=entity, code=code, name=name, kind=kind, system_role=role)
            for code, name, kind, role in DEFAULT_CHART if code not in existing
        ])
        counters = {"10": 0, "20": 0}
        for fa in FinancialAccount.objects.filter(entity=entity, ledger_account__isnull=True).order_by("created_at"):
            prefix = "20" if fa.account_type in liability_types else "10"
            used = set(LedgerAccount.objects.filter(entity=entity, code__startswith=prefix).values_list("code", flat=True))
            n = counters[prefix] + 1
            while f"{prefix}{n:02d}" in used:
                n += 1
            counters[prefix] = n
            fa.ledger_account = LedgerAccount.objects.create(
                entity=entity, code=f"{prefix}{n:02d}", name=fa.name, kind="liability" if prefix == "20" else "asset"
            )
            fa.save(update_fields=["ledger_account"])


class Migration(migrations.Migration):
    dependencies = [("finance", "0002_phase2_accounting")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
