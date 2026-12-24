from django.db import migrations


def mark_waiting(apps, schema_editor):
    """People already added by one person, whom nobody else has decided on, wait for a second person too."""
    Membership = apps.get_model("families", "FamilyMembership")
    Event = apps.get_model("families", "FamilyMembershipEvent")
    rows = Membership.objects.filter(requested_by__isnull=False, is_archived=False).exclude(status="archived").select_related("requested_by")
    for m in rows.iterator():
        if m.requested_by.person_id == m.person_id:
            continue
        decided = Event.objects.filter(membership=m, event_type="status_changed", actor__isnull=False).exclude(actor=m.requested_by)
        if not decided.exists():
            Membership.objects.filter(pk=m.pk).update(needs_confirmation=True)


class Migration(migrations.Migration):

    dependencies = [("families", "0006_person_confirmation")]

    operations = [migrations.RunPython(mark_waiting, migrations.RunPython.noop)]
