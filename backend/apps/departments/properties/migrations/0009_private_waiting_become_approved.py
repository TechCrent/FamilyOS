"""Individually owned properties are private now and need no review: any still waiting for review (or for more information) become
approved and active, so old phones show them normally. Nothing else changes; it can't be undone, and need not be."""

from django.db import migrations


def approve_private(apps, schema_editor):
    Property = apps.get_model("properties", "Property")
    PropertyEvent = apps.get_model("properties", "PropertyEvent")
    waiting = Property.objects.filter(ownership="individual", review_status__in=["pending", "needs_information"])
    for p in waiting:
        before = p.status
        p.review_status = "approved"
        if p.status in ("proposed", "under_review"):
            p.status = "active"
        p.save(update_fields=["review_status", "status"])
        PropertyEvent.objects.create(property=p, action="made_private", from_status=before, to_status=p.status,
                                     note="A private property needs no review, so it was approved.")


class Migration(migrations.Migration):
    dependencies = [("properties", "0008_medium_priority")]
    operations = [migrations.RunPython(approve_private, migrations.RunPython.noop)]
