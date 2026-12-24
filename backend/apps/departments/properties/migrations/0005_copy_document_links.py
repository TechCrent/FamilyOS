"""Copy the property document links made so far into D11's shared links: links kept by the property, a tenancy's lease, and an interest's evidence, but
only where whoever made the old link uploaded or keeps the document, since a shared link opens it to
the property's viewers. The old fields stay, untouched; nothing is deleted."""

from django.db import migrations


def kind_for(doc_type: str) -> str:
    t = (doc_type or "").lower()
    for words, kind in (
        (("title", "deed", "indenture"), "title_deed"),
        (("plan", "survey"), "site_plan"),
        (("permit", "approval"), "permit"),
        (("valuation",), "valuation"),
        (("insur",), "insurance"),
        (("lease", "tenan", "rent"), "lease"),
        (("receipt", "bill", "invoice"), "receipt"),
        (("photo", "picture", "image"), "photo"),
        (("evidence", "proof", "ownership"), "ownership_evidence"),
    ):
        if any(w in t for w in words):
            return kind
    return "other"


def copy(apps, schema_editor):
    Document = apps.get_model("documents", "Document")
    DocumentLink = apps.get_model("documents", "DocumentLink")
    PropertyDocumentLink = apps.get_model("properties", "PropertyDocumentLink")
    Tenancy = apps.get_model("properties", "Tenancy")
    PropertyInterest = apps.get_model("properties", "PropertyInterest")

    def link(prop, document_id, kind, added_by_id=None):
        if not document_id or not added_by_id:
            return
        # A link opens a document to the property's viewers. Copy it only where the person who made
        # the old link uploaded or keeps the document; old links were made on view rights alone.
        doc = Document.objects.filter(id=document_id, family_group_id=prop.family_group_id).first()
        if doc is None or added_by_id not in (doc.uploaded_by_id, doc.custodian_id):
            return
        DocumentLink.objects.get_or_create(
            document_id=document_id, record_type="Property", record_id=str(prop.id),
            defaults={"family_group_id": prop.family_group_id, "kind": kind, "added_by_id": added_by_id},
        )

    for row in PropertyDocumentLink.objects.select_related("property"):
        link(row.property, row.document_id, kind_for(row.doc_type), row.added_by_id)
    for t in Tenancy.objects.exclude(lease_document_id=None).select_related("property"):
        link(t.property, t.lease_document_id, "lease", t.created_by_id)
    for i in PropertyInterest.objects.exclude(evidence_document_id=None).select_related("property"):
        link(i.property, i.evidence_document_id, "ownership_evidence", i.recorded_by_id)


class Migration(migrations.Migration):
    dependencies = [
        ("properties", "0004_stage2"),
        ("documents", "0005_document_links"),
    ]

    operations = [migrations.RunPython(copy, migrations.RunPython.noop)]
