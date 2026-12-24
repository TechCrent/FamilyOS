"""Existing documents get version 1, pointing at their current file."""

from django.db import migrations


def forwards(apps, schema_editor):
    Document = apps.get_model("documents", "Document")
    DocumentVersion = apps.get_model("documents", "DocumentVersion")
    for doc in Document.objects.select_related("file"):
        if not DocumentVersion.objects.filter(document=doc).exists():
            DocumentVersion.objects.create(document=doc, number=1, file=doc.file, checksum_sha256=doc.file.checksum_sha256,
                                           summary="Original upload", created_by=doc.uploaded_by)


class Migration(migrations.Migration):
    dependencies = [("documents", "0003_phase2")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]