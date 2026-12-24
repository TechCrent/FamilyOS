"""There's no "pending" in the family ledger any more. Existing pending entries become:
happened (date passed), expected (future, money in) or cancelled (future, money out),
each with a note and a revision saying it was converted."""

from django.db import migrations


def convert(apps, schema_editor):
    # Uses the live services so the ledger posting is exactly what the app does, but only when
    # there's something to convert: a fresh database has no pending rows, and other apps'
    # tables may not be up to date yet at this point in a fresh migration run.
    if not apps.get_model("finance", "Transaction").objects.filter(status="pending").exists():
        return
    from apps.departments.finance.services import convert_pending

    convert_pending()


class Migration(migrations.Migration):
    dependencies = [("finance", "0006_transaction_revisions")]

    operations = [migrations.RunPython(convert, migrations.RunPython.noop)]
