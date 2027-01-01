"""The book of a privately owned property now records its owner, which makes it private money (finance/place_ownership.py).
Only books made for a property that belong to nobody yet: a family fund is never touched. A book somebody else keeps, can see
or is waiting on is left for the daily job, which does it once that is settled, so nobody loses access halfway."""

from django.db import migrations

from apps.departments.finance.place_ownership import give_owners


def run(apps, schema_editor):
    finance = lambda name: apps.get_model("finance", name)  # noqa: E731
    give_owners(apps.get_model("properties", "Property"), finance("FinancialEntity"), finance("FinancialAccount"),
                finance("FinancialAccessGrant"), finance("PaymentRequest"), finance("ExpenseClaim"))


class Migration(migrations.Migration):
    dependencies = [
        ("places", "0001_places"),
        ("finance", "0028_accounts_held_by_a_relative"),
        ("properties", "0009_private_waiting_become_approved"),
    ]

    operations = [migrations.RunPython(run, migrations.RunPython.noop)]
