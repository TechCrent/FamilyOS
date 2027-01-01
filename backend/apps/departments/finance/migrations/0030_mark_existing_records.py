"""Marks for the records made before marks existed. Repeatable: see finance/marks_existing.py, which also holds the
rehearsal that compares every book's and place's figures before and after. Rehearse on a copy of the real data first.

It only adds marks. It never changes a record, a balance or a book, so going back (the reverse) does nothing."""

from django.db import migrations


def mark(apps, schema_editor):
    from apps.departments.finance import marks_existing

    counts = marks_existing.mark_existing(models=marks_existing.historical_models(apps))
    print(f"\n  marks for existing records: {counts}")


class Migration(migrations.Migration):

    dependencies = [
        ("finance", "0029_money_marks"),
        ("businesses", "0007_many_places_one_book"),
        ("properties", "0010_many_places_one_book"),
        ("identity", "0008_username_change_and_details"),
    ]

    operations = [migrations.RunPython(mark, migrations.RunPython.noop)]
