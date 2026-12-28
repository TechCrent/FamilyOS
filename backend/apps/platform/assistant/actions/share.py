"""Share a document with another family member (Sensitive; stage 4). Runs documents' own
`share_document` as the person, which needs the right to manage the document's sharing and only allows active
members of the same family. Sharing outside the family is deferred, in the app and in the assistant. Documents the
assistant must never read (health, highly confidential, legally restricted, vault or welfare-linked) are never
offered. Confirm needs the password or the phone's lock (ADR 0004, A5)."""

from __future__ import annotations

from types import SimpleNamespace

from . import Action, ActionError, Field, Prepared, display, member_options, options, person

ACCESS = {"view": "View and download", "edit": "Edit details"}
MOST_TO_CHOOSE = 500


def _uuid(value) -> bool:
    from ..rules import _uuid

    return _uuid(value)


def _words(value) -> list[str]:
    return [w for w in " ".join(str(value or "").split()).lower().split() if w]


def _shareable(account, family_group, words, most=50):
    from apps.departments.documents.services import can_manage_sharing, visible_documents

    from ..rules import _never_read

    docs = [d for d in visible_documents(account=account, family_group=family_group, via_links=False)
            if all(w in d.title.lower() for w in words)][:most]
    allowed = {e.object_id for e in _never_read(
        [SimpleNamespace(object_type="Document", object_id=str(d.id)) for d in docs])}
    return [d for d in docs if str(d.id) in allowed and can_manage_sharing(account=account, document=d)]


class ShareDocument(Action):
    code = "share_document"
    kind = "sensitive"
    label = "Share a document in the family"
    done = "Document shared"

    def prepare(self, *, account, family_group, document="", with_person="", access="view", **kw) -> Prepared:
        words = _words(document)
        if not words:
            raise ActionError("Say which document to share.")
        if not str(with_person or "").strip() or _words(with_person) in (["me"], ["myself"], ["i"]):
            raise ActionError("Say which family member to share it with.")
        recipient = person(account=account, family_group=family_group, name=with_person)
        if recipient.id == account.id:
            raise ActionError("That's you. Say which family member to share it with.")
        level = str(access or "view").strip().lower()
        if level not in ACCESS:
            raise ActionError("Access must be view or edit.")
        docs = ([d for d in _shareable(account, family_group, [], MOST_TO_CHOOSE) if str(d.id) == document]
                if _uuid(document) else []) or _shareable(account, family_group, words)
        if not docs:
            raise ActionError("No document you can share matches that. Only documents you own or manage can be "
                              "shared, and some private ones can't be shared from here.")
        if len(docs) > 1:
            listed = "; ".join(d.title for d in docs[:6])
            raise ActionError(f"More than one document matches: {listed}. Say which one.")
        doc = docs[0]
        rows = [("Document", doc.title), ("With", display(recipient)), ("Access", ACCESS[level]),
                ("Note", "Only family members can be shared with. You can stop sharing later in Documents.")]
        return Prepared(title="Share this document?", rows=rows, values={
            "document_id": str(doc.id), "recipient_id": str(recipient.id), "access": level})

    def fields(self, *, account, family_group, inputs, values) -> list[Field]:
        return [Field("document", "Document", values["document_id"], "choice", required=True, options=tuple(
                    (str(d.id), d.title) for d in _shareable(account, family_group, [], MOST_TO_CHOOSE))),
                Field("with_person", "With", values["recipient_id"], "choice", member_options(account, family_group, me=""), required=True),
                Field("access", "Access", values["access"], "choice", options(ACCESS.items()), required=True)]

    def run(self, *, account, family_group, values) -> dict:
        from apps.departments.documents.models import Document
        from apps.departments.documents.services import share_document
        from apps.platform.common.exceptions import ValidationPlatformError
        from apps.platform.identity.models import UserAccount

        doc = Document.objects.filter(id=values["document_id"], family_group=family_group).first()
        recipient = UserAccount.objects.filter(id=values["recipient_id"], is_active=True,
                                               is_console_holder=False).first()
        if doc is None or recipient is None:
            raise ValidationPlatformError("That document or person is no longer there.")
        if doc not in _shareable(account, family_group, _words(doc.title)):
            raise ValidationPlatformError("You can no longer share that document from here.")
        share_document(account=account, document=doc, recipient=recipient, access=values["access"])
        return {"type": "Document", "id": str(doc.id), "label": f"{doc.title}, shared with {display(recipient)}"}
