"""D11 document access and operations (Phase 1).

Who may see a document (D11 §4.3, §13, private unless shared):
  - its uploader, its custodian, and accounts it is explicitly shared with;
  - for a personal document: the owner, and anyone holding a delegated
    authority from the owner covering D11 "Document" viewing;
  - for a document owned by the family, a business, a property or a legal
    entity: holders of d11.documents.view_collective (for business, property
    and legal-entity documents, only if they may also see that owning record).
  - a document attached to a record (links.py) that is neither personal nor Confidential
    or higher: whoever may see that record's documents.
Family membership alone never grants access. Classification labels never grant access by
themselves; Confidential and above only stop a record link from opening a document.
"""

from __future__ import annotations

import hashlib
import os

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.authz.authority import has_delegated_authority
from apps.platform.authz.models import DelegatedAuthority
from apps.platform.authz.record_visibility import filter_visible
from apps.platform.authz.services import has_active_membership, has_permission
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import Document, DocumentCategory, DocumentShare, DocumentTag

PERM_VIEW_COLLECTIVE = "d11.documents.view_collective"
PERM_MANAGE_COLLECTIVE = "d11.documents.manage_collective"

ENTITY_OWNER_TYPES = {
    Document.OwnerType.BUSINESS: "Business",
    Document.OwnerType.PROPERTY: "Property",
    Document.OwnerType.LEGAL_ENTITY: "LegalEntity",
}

# File types accepted at upload (D11 §6.2 step 2). Engineering default.
ALLOWED_EXTENSIONS = {
    ".pdf", ".doc", ".docx", ".odt", ".rtf", ".txt", ".md",
    ".xls", ".xlsx", ".ods", ".csv",
    ".ppt", ".pptx", ".odp",
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".tif", ".tiff",
    # .webm and .ogg: voice notes recorded in a browser (the console, finance plan Part D2).
    ".mp3", ".m4a", ".wav", ".mp4", ".mov", ".webm", ".ogg",
    ".zip",
}


def _max_upload_bytes() -> int:
    return int(getattr(settings, "DOCUMENT_MAX_UPLOAD_MB", 25)) * 1024 * 1024


# ---- access ----------------------------------------------------------------------


def _delegators(account, family_group, action: str) -> list:
    """People who have delegated D11 document `action` to this account."""
    from apps.platform.identity.models import Person

    represented_ids = (
        DelegatedAuthority.objects.filter(
            family_group=family_group,
            representative=account.person,
            status=DelegatedAuthority.Status.APPROVED,
            scopes__department="D11",
            scopes__resource_type="Document",
        )
        .values_list("represented_id", flat=True)
        .distinct()
    )
    people = Person.objects.filter(id__in=list(represented_ids))
    return [
        p.id
        for p in people
        if has_delegated_authority(
            representative_account=account,
            represented_person=p,
            family_group=family_group,
            department="D11",
            resource_type="Document",
            action=action,
        )
    ]


def _active_share_q(account, access=None):
    q = Q(shares__account=account) & (
        Q(shares__expires_at__isnull=True) | Q(shares__expires_at__gt=timezone.now())
    )
    if access:
        q &= Q(shares__access=access)
    return q


def visible_documents(*, account, family_group, include_archived: bool = False, via_links: bool = True):
    """Documents this account may see in this family, as a list. Remembered for the rest of the
    request (request_cache.py), since one request asks many times. `via_links=False` leaves out
    documents seen only because they're attached to a record (used for edit rights)."""
    from apps.platform.common.request_cache import remembered

    key = ("visible_documents", getattr(account, "pk", None), getattr(family_group, "pk", None), include_archived, via_links)
    return list(remembered(key, lambda: _visible_documents(account=account, family_group=family_group,
                                                               include_archived=include_archived, via_links=via_links)))


def _visible_documents(*, account, family_group, include_archived: bool, via_links: bool):
    if not has_active_membership(person=account.person, family_group=family_group):
        return []
    q = (
        Q(uploaded_by=account)
        | Q(custodian=account)
        | _active_share_q(account)
        | Q(owner_type=Document.OwnerType.PERSONAL, owner_person=account.person)
    )
    delegators = _delegators(account, family_group, "view")
    if delegators:
        q |= Q(owner_type=Document.OwnerType.PERSONAL, owner_person_id__in=delegators)
    collective = has_permission(
        account=account, family_group=family_group, permission_code=PERM_VIEW_COLLECTIVE
    )
    if collective:
        q |= ~Q(owner_type=Document.OwnerType.PERSONAL)

    qs = Document.objects.filter(family_group=family_group).filter(q).distinct()
    if not include_archived:
        qs = qs.filter(is_archived=False)
    docs = list(
        qs.select_related("category", "file", "owner_person", "uploaded_by").prefetch_related(
            "shares", "tags"
        )
    )
    # Papers someone added to a child's own money stay the child's: having added them opens nothing once that
    # person no longer looks after it (named otherwise, or the child is 18).
    from apps.departments.finance.services import no_longer_looked_after

    past = no_longer_looked_after(account, family_group)
    if past:
        docs = [d for d in docs if not _past_guardians_upload(d, account, past)
                or _has_direct_access(d, account, delegators, as_uploader=False)]

    # Entity-owned documents seen only through the collective permission also need the owning
    # record: its documents rule where the area has one (links.py), else its visibility rule.
    # Confidential or higher is never reached this way:
    # only the uploader, custodian and people it's shared with see those.
    from .links import OPEN_TO_RECORD, documents_opened_by_links, entity_documents_allowed

    direct = {d.id for d in docs if _has_direct_access(d, account, delegators)}
    needs_owner_check = [
        d for d in docs
        if d.owner_type in ENTITY_OWNER_TYPES and d.id not in direct and d.classification in OPEN_TO_RECORD
    ]
    allowed_ids = entity_documents_allowed(
        needs_owner_check,
        account=account,
        family_group=family_group,
        type_of=lambda d: ENTITY_OWNER_TYPES[d.owner_type],
        fallback=lambda rows: {
            d.id
            for d in filter_visible(
                rows,
                account=account,
                family_group=family_group,
                type_of=lambda d: ENTITY_OWNER_TYPES[d.owner_type],
                id_of=lambda d: d.owner_object_id,
            )
        },
    )
    seen = [
        d
        for d in docs
        if d.owner_type not in ENTITY_OWNER_TYPES or d.id in direct or d.id in allowed_ids
    ]
    # Attached to a record that keeps its documents private (a welfare case): only direct access here;
    # the record's own viewers get them through the link below.
    from .links import private_document_ids

    private = private_document_ids(family_group)
    if private:
        seen = [d for d in seen if d.id in direct or d.id not in private]
    if not via_links:
        return seen
    # Attached to a record this account may see (Part B): opened unless personal, confidential or disposed.
    opened = documents_opened_by_links(account=account, family_group=family_group, exclude_ids=[d.id for d in seen])
    if opened:
        more = Document.objects.filter(family_group=family_group, id__in=opened)
        if not include_archived:
            more = more.filter(is_archived=False)
        seen += list(more.select_related("category", "file", "owner_person", "uploaded_by").prefetch_related("shares", "tags"))
    return seen


def _past_guardians_upload(doc, account, past) -> bool:
    return doc.uploaded_by_id == account.id and doc.owner_type == Document.OwnerType.PERSONAL and doc.owner_person_id in past


def _has_direct_access(doc, account, delegators, *, as_uploader: bool = True) -> bool:
    if (as_uploader and doc.uploaded_by_id == account.id) or doc.custodian_id == account.id:
        return True
    if doc.owner_type == Document.OwnerType.PERSONAL and (
        doc.owner_person_id == account.person_id or doc.owner_person_id in delegators
    ):
        return True
    now = timezone.now()
    return any(
        s.account_id == account.id and (s.expires_at is None or s.expires_at > now)
        for s in doc.shares.all()
    )


def can_view(*, account, document, via_links: bool = True) -> bool:
    return any(
        d.id == document.id
        for d in visible_documents(
            account=account, family_group=document.family_group, include_archived=True, via_links=via_links
        )
    )


def can_edit(*, account, document) -> bool:
    """Owner (personal), custodian, an edit share, a delegate with D11 edit, or
    a collective-documents manager. The uploader alone cannot edit."""
    family = document.family_group
    if not has_active_membership(person=account.person, family_group=family):
        return False
    if document.custodian_id == account.id:
        return True
    if document.owner_type == Document.OwnerType.PERSONAL:
        if document.owner_person_id == account.person_id:
            return True
        if has_delegated_authority(
            representative_account=account,
            represented_person=document.owner_person,
            family_group=family,
            department="D11",
            resource_type="Document",
            action="edit",
        ):
            return True
    elif has_permission(account=account, family_group=family, permission_code=PERM_MANAGE_COLLECTIVE):
        # Reaching a document only through a record link never lets anyone change it.
        return can_view(account=account, document=document, via_links=False)
    return document.shares.filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now()),
        account=account,
        access=DocumentShare.Access.EDIT,
    ).exists()


def get_document(*, account, document_id, family_group) -> Document:
    """Fetch a document the account may see; anything else is 'not found'."""
    try:
        doc = Document.objects.select_related("family_group", "file", "category").get(
            id=document_id, family_group=family_group
        )
    except (Document.DoesNotExist, ValueError, DjangoValidationError) as exc:
        raise PermissionDeniedError("Document not found.") from exc
    if not can_view(account=account, document=doc):
        raise PermissionDeniedError("Document not found.")
    return doc


# ---- upload ----------------------------------------------------------------------


def _clean_tags(tags) -> list[str]:
    if tags is None:
        return []
    if isinstance(tags, str):
        tags = [t for t in tags.split(",")]
    cleaned = sorted({str(t).strip().lower()[:64] for t in tags if str(t).strip()})
    if len(cleaned) > 20:
        raise ValidationPlatformError("A document can have at most 20 tags.")
    return cleaned


def _resolve_category(category_id, family_group):
    if not category_id:
        return None
    try:
        return DocumentCategory.objects.get(
            Q(family_group__isnull=True) | Q(family_group=family_group),
            id=category_id,
            is_archived=False,
        )
    except (DocumentCategory.DoesNotExist, ValueError) as exc:
        raise ValidationPlatformError("Unknown category.") from exc
    except Exception as exc:  # malformed id
        raise ValidationPlatformError("Unknown category.") from exc


def _validate_owner(*, account, family_group, owner_type, owner_person, owner_object_id, owner_vouched=False):
    from apps.platform.authz.record_visibility import can_view_record

    try:
        owner_type = Document.OwnerType(owner_type)
    except ValueError as exc:
        raise ValidationPlatformError("Unknown owner type.") from exc
    if owner_type == Document.OwnerType.PERSONAL:
        if owner_person is None:
            owner_person = account.person
        if not has_active_membership(person=owner_person, family_group=family_group):
            raise ValidationPlatformError("The owner must be a member of this family group.")
        if owner_person.id != account.person_id and not owner_vouched and not has_delegated_authority(
            representative_account=account,
            represented_person=owner_person,
            family_group=family_group,
            department="D11",
            resource_type="Document",
            action="upload",
        ):
            raise PermissionDeniedError(
                "You can add personal documents only for yourself, or for someone "
                "who has delegated document uploads to you."
            )
        return owner_type, owner_person, ""
    if owner_type == Document.OwnerType.FAMILY:
        return owner_type, None, ""
    if not owner_object_id or not can_view_record(
        account=account,
        family_group=family_group,
        object_type=ENTITY_OWNER_TYPES[owner_type],
        object_id=owner_object_id,
    ):
        raise ValidationPlatformError("The owning record was not found.")
    return owner_type, None, str(owner_object_id)


def _validate_file(upload):
    if upload is None:
        raise ValidationPlatformError("A file is required.")
    ext = os.path.splitext(upload.name or "")[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValidationPlatformError(f"Files of type '{ext or 'unknown'}' are not accepted.")
    if upload.size == 0:
        raise ValidationPlatformError("The file is empty.")
    if upload.size > _max_upload_bytes():
        raise ValidationPlatformError(
            f"Files may be at most {getattr(settings, 'DOCUMENT_MAX_UPLOAD_MB', 25)} MB."
        )


def upload_document(
    *,
    account,
    family_group,
    upload,
    title: str,
    owner_type: str,
    owner_person=None,
    owner_object_id: str = "",
    description: str = "",
    kind: str = Document.Kind.DOCUMENT,
    category_id=None,
    classification: str = Document.Classification.RESTRICTED,
    tags=None,
    originator: str = "",
    source: str = "",
    document_date=None,
    allow_duplicate: bool = False,
    owner_vouched: bool = False,
    membership_vouched: bool = False,
) -> Document:
    """Validate, store and record a document. If anything fails, no document
    or file record is left behind (§6.2). `membership_vouched`: a record that takes members from
    outside the family (a chat with Family Circle people) has already checked who may add to it."""
    from apps.platform.files.models import FileAsset

    if not membership_vouched and not has_active_membership(person=account.person, family_group=family_group):
        raise PermissionDeniedError("You are not a member of this family group.")
    title = (title or "").strip()
    if not title:
        raise ValidationPlatformError("A title is required.")
    _validate_file(upload)
    owner_type, owner_person, owner_object_id = _validate_owner(
        account=account,
        family_group=family_group,
        owner_type=owner_type,
        owner_person=owner_person,
        owner_object_id=owner_object_id,
        owner_vouched=owner_vouched,
    )
    try:
        kind = Document.Kind(kind or Document.Kind.DOCUMENT)
        classification = Document.Classification(classification or Document.Classification.RESTRICTED)
    except ValueError as exc:
        raise ValidationPlatformError("Unknown kind or classification.") from exc
    category = _resolve_category(category_id, family_group)
    tag_names = _clean_tags(tags)
    # Phase 2 intake (§6.2): content must match its type, no executables or
    # virus signatures, the configured scanner must pass it.
    from .lifecycle import checksum, find_duplicate, first_version, inspect_upload

    scan_status = inspect_upload(upload)
    if not allow_duplicate:
        dup = find_duplicate(account=account, family_group=family_group, digest=checksum(upload))
        if dup is not None:
            err = ValidationPlatformError(f"You already have this exact file as '{dup.title}'. Upload it anyway only if you mean to.")
            err.code = "possible_duplicate"
            raise err

    digest = hashlib.sha256()
    for chunk in upload.chunks():
        digest.update(chunk)
    upload.seek(0)

    stored_name = None
    try:
        with transaction.atomic():
            asset = FileAsset.objects.create(
                family_group=family_group,
                uploaded_by=account,
                department="D11",
                original_filename=os.path.basename(upload.name)[:512],
                content_type=(getattr(upload, "content_type", "") or "")[:255],
                size_bytes=upload.size,
                checksum_sha256=digest.hexdigest(),
                file=upload,
                storage_backend="local",
            )
            stored_name = asset.file.name
            doc = Document.objects.create(
                family_group=family_group,
                title=title[:255],
                description=description or "",
                kind=kind,
                category=category,
                classification=classification,
                owner_type=owner_type,
                owner_person=owner_person,
                owner_object_id=owner_object_id,
                uploaded_by=account,
                originator=(originator or "")[:255],
                source=(source or "")[:255],
                document_date=document_date or None,
                file=asset,
            )
            for name in tag_names:
                DocumentTag.objects.create(document=doc, name=name)
            first_version(doc, account, scan_status)
    except Exception:
        # Don't leave orphaned bytes in storage after a failed upload.
        if stored_name:
            from django.core.files.storage import default_storage

            try:
                default_storage.delete(stored_name)
            except OSError:
                pass
        raise

    _after_change(doc, account, "uploaded")
    from apps.platform.activity.services import publish_activity_event

    publish_activity_event(
        family_group=family_group,
        department="D11",
        event_type="document.uploaded",
        title=f"Document added: {doc.title}",
        actor=account,
        source_object_type="Document",
        source_object_id=str(doc.id),
    )
    return doc


# ---- changes -----------------------------------------------------------------------


def _index(doc):
    """Keep the shared search index in step (ADR 0001). Visibility of each
    result is decided per record at search time."""
    from apps.platform.search.models import SearchIndexEntry
    from apps.platform.search.services import upsert_index_entry

    if doc.is_archived:
        SearchIndexEntry.objects.filter(
            family_group=doc.family_group, object_type="Document", object_id=str(doc.id)
        ).delete()
        return
    tags = " ".join(doc.tags.values_list("name", flat=True))
    upsert_index_entry(
        family_group=doc.family_group,
        department="D11",
        object_type="Document",
        object_id=str(doc.id),
        title=doc.title,
        body=doc.description[:1000],
        indexed_text=f"{doc.title}\n{doc.description}\n{tags}\n{doc.originator}",
    )


def _after_change(doc, actor, verb, after=None):
    _index(doc)
    record_audit(
        department="D11",
        action=f"document.{verb}",
        summary=f"Document {verb}: {doc.title}",
        actor=actor,
        family_group=doc.family_group,
        object_type="Document",
        object_id=str(doc.id),
        after=after,
    )


EDITABLE_FIELDS = {"title", "description", "classification", "originator", "source", "document_date"}


def update_document(*, account, document, changes: dict) -> Document:
    if not can_edit(account=account, document=document):
        raise PermissionDeniedError("You are not allowed to edit this document.")
    before = {}
    for field in EDITABLE_FIELDS & set(changes):
        value = changes[field]
        if field == "title" and not (value or "").strip():
            raise ValidationPlatformError("A title is required.")
        if field == "classification":
            try:
                value = Document.Classification(value).value
            except ValueError as exc:
                raise ValidationPlatformError("Unknown classification.") from exc
        before[field] = str(getattr(document, field))
        setattr(document, field, value or ("" if field != "document_date" else None))
    if "category_id" in changes:
        before["category_id"] = str(document.category_id)
        document.category = _resolve_category(changes["category_id"], document.family_group)
    document.save()
    if "tags" in changes:
        names = _clean_tags(changes["tags"])
        document.tags.exclude(name__in=names).delete()
        for name in names:
            DocumentTag.objects.get_or_create(document=document, name=name)
    _after_change(document, account, "updated", {"changed": sorted(set(changes))})
    return document


def set_archived(*, account, document, archived: bool, reason: str = "") -> Document:
    if not can_edit(account=account, document=document):
        raise PermissionDeniedError("You are not allowed to change this document.")
    document.is_archived = archived
    document.status = Document.Status.ARCHIVED if archived else Document.Status.ACTIVE
    document.archived_at = timezone.now() if archived else None
    document.archive_reason = (reason or "").strip() if archived else ""
    document.save()
    _after_change(document, account, "archived" if archived else "restored")
    return document


def can_manage_sharing(*, account, document) -> bool:
    """Sharing is for the owner, custodian, or a collective-documents manager -
    not someone who merely received a share or uploaded it."""
    if document.custodian_id == account.id:
        return True
    if document.owner_type == Document.OwnerType.PERSONAL:
        return document.owner_person_id == account.person_id
    return has_permission(
        account=account, family_group=document.family_group, permission_code=PERM_MANAGE_COLLECTIVE
    ) and can_view(account=account, document=document)


def share_document(*, account, document, recipient, access: str = "view", expires_at=None):
    if not can_manage_sharing(account=account, document=document):
        raise PermissionDeniedError("You are not allowed to share this document.")
    if not has_active_membership(person=recipient.person, family_group=document.family_group):
        raise ValidationPlatformError("You can only share with members of this family group.")
    try:
        access = DocumentShare.Access(access).value
    except ValueError as exc:
        raise ValidationPlatformError("access must be 'view' or 'edit'.") from exc
    share, _ = DocumentShare.objects.update_or_create(
        document=document,
        account=recipient,
        defaults={"access": access, "granted_by": account, "expires_at": expires_at},
    )
    _after_change(document, account, "shared", {"with": recipient.username, "access": access})
    if recipient.id != account.id:
        from apps.platform.notifications.services import create_notification
        from apps.surfaces.console import name_of

        create_notification(recipient=recipient, department="D11", family_group=document.family_group,
                            title=f"{name_of(account)} shared a document with you", body=f"“{document.title}”.",
                            locked_preview="Documents update", source_object_type="Document", source_object_id=str(document.id))
    return share


def unshare_document(*, account, document, share_id):
    if not can_manage_sharing(account=account, document=document):
        raise PermissionDeniedError("You are not allowed to change sharing on this document.")
    deleted, _ = DocumentShare.objects.filter(document=document, id=share_id).delete()
    if not deleted:
        raise ValidationPlatformError("Share not found.")
    _after_change(document, account, "unshared", {"share_id": str(share_id)})


def record_download(*, account, document):
    """Every download is logged (§13.3 access logs)."""
    record_audit(
        department="D11",
        action="document.downloaded",
        summary=f"Document downloaded: {document.title}",
        actor=account,
        family_group=document.family_group,
        object_type="Document",
        object_id=str(document.id),
    )


# ---- asking to see a document (Batch 12.2) ---------------------------------------------------------


def _knows_it_exists(*, account, document) -> bool:
    """Someone may ask only about a document they've been shown exists: it's attached to a record they
    can see (a chat, a property, a fund...). Nobody can fish for documents by id."""
    from apps.platform.authz.record_visibility import can_view_record

    return any(
        can_view_record(account=account, family_group=document.family_group, object_type=link.record_type, object_id=link.record_id)
        for link in document.links.all()
    )


def _who_decides(document) -> list:
    """Who gets the request: the person looking after it, else its owner, else whoever added it."""
    if document.custodian_id and document.custodian.is_active:
        return [document.custodian]
    if document.owner_type == Document.OwnerType.PERSONAL and document.owner_person_id:
        from apps.platform.identity.models import UserAccount

        return list(UserAccount.objects.filter(person_id=document.owner_person_id, is_active=True))
    if document.uploaded_by_id and document.uploaded_by.is_active:
        return [document.uploaded_by]
    # Nobody personal is left: the family's document managers who can see it.
    from apps.platform.authz.audience import family_accounts

    return [a for a in family_accounts(document.family_group)
            if has_permission(account=a, family_group=document.family_group, permission_code=PERM_MANAGE_COLLECTIVE)
            and can_view(account=a, document=document)]


ASKS_PER_DAY = 10


def ask_to_see(*, account, document_id, family_group, reason: str = "", shown_by=None) -> None:
    """`shown_by` names the record that showed the asker this document exists, when the caller has
    already checked it (a chat message they can see); otherwise a link to a visible record must exist."""
    from datetime import timedelta

    from apps.platform.notifications.models import Notification
    from apps.platform.notifications.services import create_notification
    from apps.surfaces.console import name_of

    doc = Document.objects.filter(id=document_id, family_group=family_group, is_archived=False).first()
    if doc is None or not has_active_membership(person=account.person, family_group=family_group) \
            or not (shown_by or _knows_it_exists(account=account, document=doc)):
        raise PermissionDeniedError("Document not found.")
    if can_view(account=account, document=doc):
        raise ValidationPlatformError("You can already open this.")
    # Kept in the notice itself (`tag` is the inbox filter, not a key): once a day per document, and at
    # most ASKS_PER_DAY documents a day per person, so asking can't become a way to pester someone.
    day = Notification.objects.filter(metadata__kind="doc-ask", metadata__asker=str(account.id),
                                      created_at__gte=timezone.now() - timedelta(days=1))
    if day.filter(source_object_id=str(doc.id)).exists():
        raise ValidationPlatformError("You've already asked today.")
    if len(set(day.values_list("source_object_id", flat=True))) >= ASKS_PER_DAY:
        raise ValidationPlatformError("You've asked about several documents today. Try again tomorrow.")
    people = [p for p in _who_decides(doc) if p.id != account.id]
    if not people:
        raise ValidationPlatformError("Nobody can share this right now.")
    note = (reason or "").strip()[:300]
    for p in people:
        create_notification(
            recipient=p, department="D11", family_group=family_group,
            metadata={"kind": "doc-ask", "asker": str(account.id)},
            title=f"{name_of(account)} asked to see a document",
            body=f"“{doc.title}”." + (f" {note}" if note else "") + " Share it from the document if you agree.",
            locked_preview="Documents request", source_object_type="Document", source_object_id=str(doc.id),
        )
