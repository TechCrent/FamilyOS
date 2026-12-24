"""Copy an enrolment's supporting document into D11's shared links, when it is the learner's own personal document (which a link never opens to
anyone else). The old field stays, untouched."""

from django.db import migrations


def copy(apps, schema_editor):
    DocumentLink = apps.get_model("documents", "DocumentLink")
    Enrolment = apps.get_model("education", "Enrolment")
    for e in Enrolment.objects.exclude(supporting_document=None).select_related("supporting_document"):
        doc = e.supporting_document
        if doc.owner_type != "personal" or doc.owner_person_id != e.person_id or doc.family_group_id != e.family_group_id:
            continue
        DocumentLink.objects.get_or_create(
            document_id=doc.id, record_type="Enrolment", record_id=str(e.id),
            defaults={"family_group_id": e.family_group_id, "kind": "other", "added_by_id": doc.uploaded_by_id},
        )


class Migration(migrations.Migration):
    dependencies = [
        ("education", "0002_stage2"),
        ("documents", "0005_document_links"),
    ]

    operations = [migrations.RunPython(copy, migrations.RunPython.noop)]
