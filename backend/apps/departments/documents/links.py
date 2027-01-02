"""Documents attached to records in other areas.

Each area registers the records that take documents, in its own `documents_links.py` (loaded
from its AppConfig.ready()), saying:
  - how to load a record, and a short label for it;
  - the kinds of document that fit it, each with its Documents category;
  - who owns a document added there (the record itself, the family, or a person);
  - who may add documents to it, and who may see the documents attached to it.

Who sees an attached document:
  - everyone who may see the record's documents, unless the document is personal or marked
    Confidential or higher;
  - personal and confidential documents keep their own rules: the owner, the uploader, people
    it is shared with, and anyone acting for the owner.
Removing a link never removes the document. It may be done by whoever attached it, anyone who
may add documents to the record, or the console holder.
"""

from __future__ import annotations

import datetime
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from django.db import transaction

from apps.platform.audit.services import record_audit
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import Document, DocumentCategory, DocumentLink

# A link opens a document to the record's viewers only below this level.
OPEN_TO_RECORD = (
    Document.Classification.PUBLIC,
    Document.Classification.FAMILY_SHARED,
    Document.Classification.RESTRICTED,
)


@dataclass(frozen=True)
class Kind:
    code: str
    label: str
    category: str  # a DocumentCategory code, e.g. "property-land"


@dataclass
class Attachable:
    record_type: str
    area: str
    kinds: list[Kind]
    load: Callable[[Any, str], Any]  # (family_group, record_id) -> record or None
    label: Callable[[Any], str]
    owner: Callable[[Any], tuple[str, Any, str]]  # record -> (owner_type, owner_person, owner_object_id)
    can_add: Callable[[Any, Any], bool]  # (account, record) -> bool
    # (account, family_group, record_ids) -> the ids whose documents the account may see.
    # Defaults to the area's ordinary record visibility rule.
    can_see: Callable[..., Iterable[str]] | None = None
    # (family_group) -> every record id of this type, for "records missing a kind of document".
    all_ids: Callable[[Any], Iterable[str]] | None = None
    # (account, record) -> may remove links from it; defaults to can_add.
    can_remove: Callable[[Any, Any], bool] | None = None
    # (account, family_group, [(document_id, record_id)]) -> the document ids this account may see on
    # those records, decided per document rather than per record (a chat: only files on messages the
    # reader can see). Overrides can_see for opening documents through links.
    documents_seen: Callable[..., Iterable] | None = None
    # Documents attached here are private to the record (e.g. a welfare case): the collective
    # documents permission never reaches them; only the record's own viewers and direct access do.
    private_to_record: bool = False
    # (family_group) -> the ids of the records of this type that keep their documents private, when only some do
    # (a private event).
    private_ids: Callable[[Any], Iterable] | None = None
    # Members of the record from outside the family (Family Circle people in a chat) may add files
    # here: the area's can_add stands in for family membership. Only chats opt in.
    outside_members: bool = False
    # The area's can_add stands in for D11's "upload on behalf" delegation when the document is the
    # record person's own (Education: acting for the learner). Off unless an area opts in.
    vouches_owner: bool = False
    # (account, record, document) -> may this existing document be attached here (beyond the usual
    # uploader-or-editor rule)? E.g. a personal book takes only its owner's personal documents.
    can_attach_existing: Callable[[Any, Any, Any], bool] | None = None
    # (record, account) -> owner, when it depends on who is adding (e.g. a personal book's owner).
    # Overrides `owner`; may raise PermissionDeniedError.
    owner_for: Callable[[Any, Any], tuple[str, Any, str]] | None = None
    # The most photos one record takes; each is made smaller as it is added. 0: no limit, and photos stay as they were.
    photo_limit: int = 0
    kind_codes: set[str] = field(init=False)

    def __post_init__(self):
        self.kind_codes = {k.code for k in self.kinds}


_REGISTRY: dict[str, Attachable] = {}

# What a record type is called in filters ("Attached to: Money requests").
RECORD_LABELS = {
    "Property": "Properties", "Business": "Businesses", "Deal": "Deals", "BuildProject": "Building work", "Investment": "Investments", "FinancialEntity": "Funds and books",
    "PaymentRequest": "Money requests", "Loan": "Loans", "ExpenseClaim": "Expense claims", "Enrolment": "Education",
    "MoneySubmission": "Money sent to be recorded", "Person": "People", "Household": "Households", "WelfareCase": "Welfare cases", "Event": "Events", "Task": "Tasks",
    "ContactRecord": "Contacts", "Conversation": "Chats",
}


def register_attachable(spec: Attachable) -> Attachable:
    key = spec.record_type.lower()
    if key in _REGISTRY and _REGISTRY[key] is not spec:
        raise ValueError(f"'{spec.record_type}' already takes documents.")
    _REGISTRY[key] = spec
    return spec


def attachable(record_type: str) -> Attachable:
    spec = _REGISTRY.get((record_type or "").lower())
    if spec is None:
        raise PermissionDeniedError("Record not found.")
    return spec


def registered_types() -> list[Attachable]:
    return list(_REGISTRY.values())


def private_document_ids(family_group) -> set:
    """Documents attached to records that keep their documents private (welfare cases)."""
    rows = DocumentLink.objects.filter(family_group=family_group)
    found = set(rows.filter(record_type__in=[s.record_type for s in _REGISTRY.values() if s.private_to_record]).values_list("document_id", flat=True))
    for spec in _REGISTRY.values():
        if spec.private_ids is not None:
            ids = [str(i) for i in spec.private_ids(family_group)]
            # Only what was added there. A paper that was in Documents before stays open to whoever could already see it.
            found |= {link.document_id for link in rows.filter(record_type=spec.record_type, record_id__in=ids).select_related("document")
                      if _made_here(link, link.document)}
    return found


def entity_documents_allowed(docs, *, account, family_group, type_of, fallback) -> set:
    """Of documents owned by a record (a property, a business...), the ids this account may see
    through the collective permission: the area's documents rule where it registered one, else
    `fallback` (its ordinary record visibility)."""
    by_rule: dict[str, list] = {}
    rest = []
    for d in docs:
        spec = _REGISTRY.get(type_of(d).lower())
        (by_rule.setdefault(spec.record_type, []) if spec else rest).append(d)
    allowed = set(fallback(rest)) if rest else set()
    for record_type, rows in by_rule.items():
        seen = _seeing(_REGISTRY[record_type.lower()], account=account, family_group=family_group,
                       record_ids={d.owner_object_id for d in rows})
        allowed |= {d.id for d in rows if d.owner_object_id in seen}
    return allowed


def link_if_allowed(*, account, family_group, record_type, record_id, document_id, kind):
    """For older paths that name a document on a record (a tenancy's lease, an interest's evidence):
    make the shared link only if this person uploaded the document or may change it, since a link
    opens it to the record's viewers. Otherwise nothing is opened."""
    from .services import can_edit

    spec = _REGISTRY.get((record_type or "").lower())
    if spec is None or not document_id or kind not in spec.kind_codes:
        return None
    doc = Document.objects.filter(id=document_id, family_group=family_group).first()
    if doc is None or (doc.uploaded_by_id != account.id and not can_edit(account=account, document=doc)):
        return None
    link, made = DocumentLink.objects.get_or_create(document=doc, record_type=spec.record_type, record_id=str(record_id),
                                                    defaults={"family_group": family_group, "kind": kind, "added_by": account})
    if made:
        _audit(account, family_group, "linked", doc, spec, record_id, kind)
    return link


def _seeing(spec: Attachable, *, account, family_group, record_ids) -> set[str]:
    ids = [str(i) for i in record_ids if i]
    if not ids:
        return set()
    if spec.can_see is not None:
        return {str(i) for i in spec.can_see(account=account, family_group=family_group, record_ids=ids)}
    from apps.platform.authz.record_visibility import visible_record_ids

    return visible_record_ids(account=account, family_group=family_group, object_type=spec.record_type, object_ids=ids)


def _manages(account, family_group) -> bool:
    from apps.surfaces.console import manages_family

    return manages_family(account, family_group)


def record_for(*, account, family_group, record_type, record_id):
    """The record, if this account may see its documents; anything else is 'not found'."""
    spec = attachable(record_type)
    record = spec.load(family_group, str(record_id))
    if record is None or str(record_id) not in _seeing(spec, account=account, family_group=family_group, record_ids=[record_id]):
        raise PermissionDeniedError("Record not found.")
    return spec, record


# ---- who sees linked documents ------------------------------------------------------------------


def documents_opened_by_links(*, account, family_group, exclude_ids) -> set:
    """Ids of documents this account sees only because they are attached to records it may see."""
    rows = (
        DocumentLink.objects.filter(family_group=family_group, document__classification__in=OPEN_TO_RECORD)
        .exclude(document__owner_type=Document.OwnerType.PERSONAL)
        .exclude(document__status=Document.Status.DISPOSED)
        .exclude(document_id__in=exclude_ids)
        .values_list("document_id", "record_type", "record_id")
    )
    by_type: dict[str, list[tuple]] = {}
    for doc_id, record_type, record_id in rows:
        by_type.setdefault(record_type.lower(), []).append((doc_id, record_id))
    opened = set()
    for key, pairs in by_type.items():
        spec = _REGISTRY.get(key)
        if spec is None:
            continue
        if spec.documents_seen is not None:
            opened |= set(spec.documents_seen(account=account, family_group=family_group, pairs=pairs))
            continue
        seen = _seeing(spec, account=account, family_group=family_group, record_ids={r for _, r in pairs})
        opened |= {doc_id for doc_id, record_id in pairs if record_id in seen}
    return opened


# ---- listing ------------------------------------------------------------------------------------


def linked_documents(*, account, family_group, record_type, record_id):
    """(spec, record, [(link, document)]) for the documents on this record the account may see."""
    from .services import visible_documents

    spec, record = record_for(account=account, family_group=family_group, record_type=record_type, record_id=record_id)
    links = list(
        DocumentLink.objects.filter(family_group=family_group, record_type=spec.record_type, record_id=str(record_id))
        .exclude(document__status=Document.Status.DISPOSED)
        .select_related("added_by")
    )
    visible = {d.id: d for d in visible_documents(account=account, family_group=family_group)}
    return spec, record, [(link, visible[link.document_id]) for link in links if link.document_id in visible]


def can_unlink(*, account, link, spec, record) -> bool:
    manages_record = (spec.can_remove or spec.can_add)(account, record)
    return bool((link.added_by_id and link.added_by_id == account.id) or manages_record or _manages(account, link.family_group))


def attachment_summary(document_ids) -> dict:
    """{document id: [{record_type, area, kind, kind_label}]} for lists. It names the kind of
    record only, never which record, so it says nothing about records the reader can't see."""
    out: dict = {}
    if not document_ids:
        return out
    for doc_id, record_type, kind in DocumentLink.objects.filter(document_id__in=list(document_ids)).values_list(
        "document_id", "record_type", "kind"
    ):
        spec = _REGISTRY.get(record_type.lower())
        if spec is None:
            continue
        label = next((k.label for k in spec.kinds if k.code == kind), kind)
        out.setdefault(doc_id, []).append({"record_type": spec.record_type, "area": spec.area, "kind": kind, "kind_label": label})
    return out


def links_of_document(*, account, document):
    """Where a document is attached, limited to records this account may see."""
    out = []
    links = list(DocumentLink.objects.filter(document=document))
    for link in links:
        spec = _REGISTRY.get(link.record_type.lower())
        if spec is None:
            continue
        if link.record_id not in _seeing(spec, account=account, family_group=document.family_group, record_ids=[link.record_id]):
            continue
        record = spec.load(document.family_group, link.record_id)
        if record is None:
            continue
        kind = next((k.label for k in spec.kinds if k.code == link.kind), link.kind)
        out.append({"link_id": str(link.id), "record_type": spec.record_type, "record_id": link.record_id,
                    "area": spec.area, "label": spec.label(record), "kind": link.kind, "kind_label": kind})
    return out


# ---- adding and removing ------------------------------------------------------------------------


def _kind(spec: Attachable, kind: str) -> Kind:
    found = next((k for k in spec.kinds if k.code == (kind or "").strip()), None)
    if found is None:
        raise ValidationPlatformError("Say what kind of document it is.")
    return found


def _category_id(code: str, family_group):
    from django.db.models import Q

    c = DocumentCategory.objects.filter(Q(family_group=family_group) | Q(family_group__isnull=True), code=code, is_archived=False).order_by("family_group").first()
    return c.id if c else None


def _audit(account, family_group, verb, document, spec, record_id, kind):
    record_audit(
        department="D11",
        action=f"document.{verb}",
        summary=f"Document {document.title} {verb} {'to' if verb == 'linked' else 'from'} {spec.record_type} ({kind}).",
        actor=account,
        family_group=family_group,
        object_type="Document",
        object_id=str(document.id),
        after={"record_type": spec.record_type, "record_id": str(record_id), "kind": kind},
    )


def attach_upload(*, account, family_group, record_type, record_id, upload, title, kind, classification="", description="",
                  document_date=None, allow_duplicate=False):
    """Upload a document straight onto a record: stored in Documents as usual, and linked."""
    from .services import upload_document

    spec, record = record_for(account=account, family_group=family_group, record_type=record_type, record_id=record_id)
    if not spec.can_add(account, record):
        raise PermissionDeniedError("You can't add documents to this record.")
    k = _kind(spec, kind)
    from .record_photo_rules import check_room, check_room_again, smaller

    check_room(spec, family_group, record_id, k.code)
    upload = smaller(spec, upload, k.code)
    owner_type, owner_person, owner_object_id = spec.owner_for(record, account) if spec.owner_for else spec.owner(record)
    stored = None
    try:
        with transaction.atomic():
            check_room_again(spec, record, family_group, record_id, k.code)
            doc = upload_document(
            account=account,
            family_group=family_group,
            upload=upload,
            title=title,
            owner_type=owner_type,
            owner_person=owner_person,
            owner_object_id=owner_object_id,
            description=description,
            category_id=_category_id(k.category, family_group),
            classification=classification or Document.Classification.RESTRICTED,
            document_date=document_date,
            allow_duplicate=allow_duplicate,
            # can_add above is the area's own check, where the area opts in to vouch for the owner.
            owner_vouched=spec.vouches_owner,
            membership_vouched=spec.outside_members,
            )
            stored = doc.file.file.name
            link = DocumentLink.objects.create(family_group=family_group, document=doc, record_type=spec.record_type,
                                               record_id=str(record_id), kind=k.code, added_by=account)
    except Exception:
        if stored:  # the rows rolled back; don't leave the bytes behind
            from django.core.files.storage import default_storage

            try:
                default_storage.delete(stored)
            except OSError:
                pass
        raise
    _audit(account, family_group, "linked", doc, spec, record_id, k.code)
    return link, doc


def attach_existing(*, account, family_group, record_type, record_id, document_id, kind):
    """Attach a document already in Documents. Attaching opens it to the record's viewers, so only
    someone who may change the document (or who uploaded it) can do it."""
    from .services import can_edit, get_document

    spec, record = record_for(account=account, family_group=family_group, record_type=record_type, record_id=record_id)
    if not spec.can_add(account, record):
        raise PermissionDeniedError("You can't add documents to this record.")
    k = _kind(spec, kind)
    doc = get_document(account=account, document_id=document_id, family_group=family_group)
    if doc.uploaded_by_id != account.id and not can_edit(account=account, document=doc):
        raise PermissionDeniedError("Only someone who can change that document can attach it here.")
    if spec.can_attach_existing and not spec.can_attach_existing(account, record, doc):
        raise PermissionDeniedError("That document can't be attached here; add it as a new document instead.")
    from .record_photo_rules import check_room_again

    with transaction.atomic():
        check_room_again(spec, record, family_group, record_id, k.code)
        link, made = DocumentLink.objects.get_or_create(document=doc, record_type=spec.record_type, record_id=str(record_id),
                                                        defaults={"family_group": family_group, "kind": k.code, "added_by": account})
    if not made:
        raise ValidationPlatformError("That document is already attached here.")
    _audit(account, family_group, "linked", doc, spec, record_id, k.code)
    return link, doc


def _made_here(link, document) -> bool:
    """Uploaded straight onto that record (stored and linked in one go), not a paper that was in Documents before."""
    return document.uploaded_by_id is not None and link.added_by_id == document.uploaded_by_id and abs(link.created_at - document.created_at) < datetime.timedelta(minutes=1)


def _keep_private(doc) -> None:
    """Taken off a private record, a paper added there must not become one the documents officer can open."""
    from .services import ENTITY_OWNER_TYPES

    if doc.owner_type == Document.OwnerType.FAMILY:
        # Family papers have no level the officer can't open, so it becomes its uploader's own.
        doc.owner_type, doc.owner_person_id = Document.OwnerType.PERSONAL, doc.uploaded_by.person_id
    elif doc.owner_type in ENTITY_OWNER_TYPES and doc.classification in OPEN_TO_RECORD:
        doc.classification = Document.Classification.CONFIDENTIAL
    else:
        return
    doc.save(update_fields=["owner_type", "owner_person", "classification", "updated_at"])


def unlink(*, account, family_group, link_id):
    try:
        link = DocumentLink.objects.select_related("document").get(id=link_id, family_group=family_group)
    except (DocumentLink.DoesNotExist, ValueError, ValidationPlatformError) as exc:
        raise PermissionDeniedError("Not found.") from exc
    spec, record = record_for(account=account, family_group=family_group, record_type=link.record_type, record_id=link.record_id)
    if not can_unlink(account=account, link=link, spec=spec, record=record):
        raise PermissionDeniedError("Only whoever attached it, or someone who manages this record, can remove it.")
    doc = link.document
    was_private = spec.private_to_record or (spec.private_ids is not None and str(link.record_id) in {str(i) for i in spec.private_ids(family_group)})
    with transaction.atomic():
        link.delete()
        if was_private and _made_here(link, doc) and not doc.links.exists():
            _keep_private(doc)
    _audit(account, family_group, "unlinked", doc, spec, link.record_id, link.kind)


def records_missing(*, account, family_group, record_type, kind):
    """Records this account may see that have no document of this kind attached (that it can see)."""
    from .services import visible_documents

    spec = attachable(record_type)
    if spec.all_ids is None:
        raise ValidationPlatformError("This kind of record can't be checked for missing documents.")
    k = _kind(spec, kind)
    ids = [str(i) for i in spec.all_ids(family_group)]
    seen = _seeing(spec, account=account, family_group=family_group, record_ids=ids)
    visible = {d.id for d in visible_documents(account=account, family_group=family_group)}
    having = {
        r for r, d in DocumentLink.objects.filter(family_group=family_group, record_type=spec.record_type, kind=k.code)
        .exclude(document__status=Document.Status.DISPOSED)
        .values_list("record_id", "document_id") if d in visible
    }
    out = []
    for record_id in ids:
        if record_id in seen and record_id not in having:
            record = spec.load(family_group, record_id)
            if record is not None:
                out.append({"record_type": spec.record_type, "record_id": record_id, "label": spec.label(record), "area": spec.area})
    return k, out
