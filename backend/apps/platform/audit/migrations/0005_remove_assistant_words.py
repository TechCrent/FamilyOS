"""What people asked FamilyAI, or had it remember, was once kept in the log. Those words are private,
so they are removed. The entries stay, with who and when; `content_hash` stays as it was, so the note on each says why it no
longer matches. Nothing else in the log is touched."""

from django.db import migrations

NOTE = "The words sent to FamilyAI were removed to keep them private."
# FamilyAI's own settings are changes to the family's setup, logged like any other (recorder.py ASSISTANT_SETTINGS).
SETTINGS = {"assistant-settings", "assistant-person", "assistant-provider", "assistant-route"}


def remove_words(apps, schema_editor):
    # The historical model has no append-only guard: this is the one place the words can be removed.
    AuditRecord = apps.get_model("audit", "AuditRecord")
    rows = AuditRecord.objects.filter(metadata__recorded_by="action-recorder",
                                      metadata__path__startswith="/api/v1/assistant/", after__isnull=False)
    for row in rows.iterator():
        if row.metadata.get("route") in SETTINGS:
            continue
        AuditRecord.objects.filter(pk=row.pk).update(after=None, metadata={**row.metadata, "words_removed": NOTE})


class Migration(migrations.Migration):
    dependencies = [("audit", "0004_disputes_and_full_log")]
    operations = [migrations.RunPython(remove_words, migrations.RunPython.noop)]
