from django.db import migrations


def give_role(apps, schema_editor):
    """Every book already has 5900: it becomes the category charges go under. A name someone changed stays theirs."""
    rows = apps.get_model("finance", "LedgerAccount").objects.filter(code="5900", kind="expense", system_role="")
    rows.filter(name="Bank and service fees").update(name="Bank and mobile money charges")
    rows.update(system_role="bank_charges")


def take_back(apps, schema_editor):
    rows = apps.get_model("finance", "LedgerAccount").objects.filter(code="5900", system_role="bank_charges")
    rows.filter(name="Bank and mobile money charges").update(name="Bank and service fees")
    rows.update(system_role="")


class Migration(migrations.Migration):
    dependencies = [("finance", "0032_charges")]
    operations = [migrations.RunPython(give_role, take_back)]
