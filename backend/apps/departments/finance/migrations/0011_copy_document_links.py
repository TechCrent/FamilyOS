"""Copy the documents already named on finance records into D11's shared links: an investment's documents, an expense claim's receipt and a loan's agreement,
but only where whoever recorded it uploaded or keeps the document, since a shared link opens it to the
record's viewers. The old fields stay, untouched."""

from django.db import migrations


def copy(apps, schema_editor):
    Document = apps.get_model("documents", "Document")
    DocumentLink = apps.get_model("documents", "DocumentLink")
    Investment = apps.get_model("finance", "Investment")
    ExpenseClaim = apps.get_model("finance", "ExpenseClaim")
    Loan = apps.get_model("finance", "Loan")

    def link(record_type, record, family_group_id, document_id, kind, by_id, entity):
        if not document_id or not by_id:
            return
        if entity.owner_person_id:  # a personal book: its documents are never opened by a link
            return
        doc = Document.objects.filter(id=document_id, family_group_id=family_group_id).first()
        if doc is None or by_id not in (doc.uploaded_by_id, doc.custodian_id):
            return
        DocumentLink.objects.get_or_create(
            document_id=doc.id, record_type=record_type, record_id=str(record.id),
            defaults={"family_group_id": family_group_id, "kind": kind, "added_by_id": by_id},
        )

    import uuid

    for inv in Investment.objects.select_related("entity"):
        for doc_id in inv.document_ids or []:
            try:
                uuid.UUID(str(doc_id))
            except (ValueError, TypeError, AttributeError):  # a malformed id in the old list: skip it
                continue
            link("Investment", inv, inv.entity.family_group_id, doc_id, "other", inv.recorded_by_id, inv.entity)
    for c in ExpenseClaim.objects.exclude(receipt_document_id=None).select_related("entity"):
        link("ExpenseClaim", c, c.entity.family_group_id, c.receipt_document_id, "receipt", c.claimant_id, c.entity)
    for loan in Loan.objects.exclude(agreement_document_id=None).select_related("entity"):
        link("Loan", loan, loan.entity.family_group_id, loan.agreement_document_id, "agreement", loan.created_by_id, loan.entity)


class Migration(migrations.Migration):
    dependencies = [
        ("finance", "0010_investment_base_cost"),
        ("documents", "0005_document_links"),
    ]

    operations = [migrations.RunPython(copy, migrations.RunPython.noop)]
