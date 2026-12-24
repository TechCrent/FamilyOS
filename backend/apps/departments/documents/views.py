import os

from django.db.models import Q
from django.http import FileResponse
from django.utils.dateparse import parse_date, parse_datetime
from apps.surfaces.console import name_of, name_of_person
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from apps.platform.common.paging import paged, wants_page
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import Person, UserAccount

from . import services
from .models import Document, DocumentCategory


def _serialize(doc: Document, account) -> dict:
    return {
        "id": str(doc.id),
        "title": doc.title,
        "description": doc.description,
        "kind": doc.kind,
        "category": (
            {"id": str(doc.category_id), "name": doc.category.name} if doc.category_id else None
        ),
        "classification": doc.classification,
        "status": doc.status,
        "owner_type": doc.owner_type,
        "owner_person_id": str(doc.owner_person_id) if doc.owner_person_id else None,
        "owner_object_id": doc.owner_object_id or None,
        "uploaded_by": doc.uploaded_by.username,
        # Whose it is, in lists.
        "owner_name": name_of_person(doc.owner_person) if doc.owner_person_id else None,
        "uploaded_by_name": name_of(doc.uploaded_by),
        "custodian": doc.custodian.username if doc.custodian_id else None,
        "originator": doc.originator,
        "source": doc.source,
        "document_date": doc.document_date,
        "verification_status": doc.verification_status,
        "tags": sorted(t.name for t in doc.tags.all()),
        "file": {
            "filename": doc.file.original_filename,
            "content_type": doc.file.content_type,
            "size_bytes": doc.file.size_bytes,
            "checksum_sha256": doc.file.checksum_sha256,
        },
        "created_at": doc.created_at,
        "updated_at": doc.updated_at,
        "can_edit": services.can_edit(account=account, document=doc),
        # Phase 2
        "current_version": doc.current_version,
        "scan_status": _scan_status(doc),
        "superseded_by": ({"id": str(doc.superseded_by_id), "title": doc.superseded_by.title, "on": doc.superseded_on,
                           "reason": doc.supersede_reason} if doc.superseded_by_id else None),
        "retain_until": doc.retain_until,
        "legal_hold": doc.legal_hold,
        "legal_hold_reason": doc.legal_hold_reason if doc.legal_hold else "",
        "disposal_requested_by": doc.disposal_requested_by.username if doc.disposal_requested_by_id else None,
        "disposal_reason": doc.disposal_reason,
        # Legal hold and disposal show only to those who may use them.
        "can_hold": lifecycle.may(account, doc.family_group, lifecycle.PERM_HOLD),
        "can_dispose": lifecycle.may(account, doc.family_group, lifecycle.PERM_DISPOSE),
        "previewable": os.path.splitext(doc.file.original_filename or "")[1].lower() in lifecycle.PREVIEW_TYPES,
    }


def _scan_status(doc) -> str:
    v = doc.versions.filter(number=doc.current_version).only("scan_status").first()
    return v.scan_status if v else "not_scanned"


class CategoryListView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        qs = DocumentCategory.objects.filter(
            Q(family_group__isnull=True) | Q(family_group=family), is_archived=False
        )
        return Response([{"id": str(c.id), "code": c.code, "name": c.name} for c in qs])


class DocumentListCreateView(APIView):
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request):
        family = resolve_family_group(request)
        docs = services.visible_documents(
            account=request.user,
            family_group=family,
            include_archived=request.query_params.get("archived") in {"1", "true", "yes"},
        )
        params = request.query_params
        if params.get("category"):
            docs = [d for d in docs if str(d.category_id) == params["category"]]
        if params.get("owner_type"):
            docs = [d for d in docs if d.owner_type == params["owner_type"]]
        if params.get("tag"):
            tag = params["tag"].strip().lower()
            docs = [d for d in docs if any(t.name == tag for t in d.tags.all())]
        if params.get("q"):
            q = params["q"].strip().lower()
            docs = [d for d in docs if q in d.title.lower() or q in d.description.lower()]
        from apps.platform.common.api.filters import person_ids

        people = person_ids(params)  # the administrator view's person filter
        if people is not None:
            docs = [d for d in docs if (d.owner_person_id and str(d.owner_person_id) in people)
                    or (d.uploaded_by_id and d.uploaded_by.person_id and str(d.uploaded_by.person_id) in people)]
        # Attached to records (Part B): which areas, and filters by record type and kind.
        from .links import attachment_summary

        attached = attachment_summary([d.id for d in docs])
        if params.get("record_type"):
            want = params["record_type"].strip().lower()
            kind = (params.get("link_kind") or "").strip()
            docs = [d for d in docs if any(a["record_type"].lower() == want and (not kind or a["kind"] == kind) for a in attached.get(d.id, []))]

        def row(d):
            return {**_serialize(d, request.user), "attached": attached.get(d.id, [])}

        if wants_page(request):
            # Page numbers: newest first, in a stable order.
            docs = sorted(docs, key=lambda d: (d.created_at, str(d.id)), reverse=True)
            return paged(request, docs, row)
        return Response([row(d) for d in docs[:200]])

    def post(self, request):
        family = resolve_family_group(request)
        owner_person = None
        if request.data.get("owner_person_id"):
            try:
                owner_person = Person.objects.get(id=request.data["owner_person_id"])
            except Exception as exc:
                raise ValidationPlatformError("Owner not found.") from exc
        doc = services.upload_document(
            account=request.user,
            family_group=family,
            upload=request.FILES.get("file"),
            title=request.data.get("title") or "",
            owner_type=request.data.get("owner_type") or Document.OwnerType.PERSONAL,
            owner_person=owner_person,
            owner_object_id=request.data.get("owner_object_id") or "",
            description=request.data.get("description") or "",
            kind=request.data.get("kind") or Document.Kind.DOCUMENT,
            category_id=request.data.get("category_id") or None,
            classification=request.data.get("classification") or Document.Classification.RESTRICTED,
            tags=request.data.get("tags"),
            originator=request.data.get("originator") or "",
            source=request.data.get("source") or "",
            document_date=parse_date(request.data.get("document_date") or "") or None,
            allow_duplicate=str(request.data.get("allow_duplicate") or "").lower() in {"1", "true", "yes", "on"},
        )
        return Response(_serialize(doc, request.user), status=status.HTTP_201_CREATED)


class DocumentDetailView(APIView):
    def get(self, request, document_id):
        family = resolve_family_group(request)
        doc = services.get_document(account=request.user, document_id=document_id, family_group=family)
        from .links import links_of_document

        # Where it is attached, limited to records this person may see (Part B).
        return Response({**_serialize(doc, request.user), "attached_to": links_of_document(account=request.user, document=doc)})

    def patch(self, request, document_id):
        family = resolve_family_group(request)
        doc = services.get_document(account=request.user, document_id=document_id, family_group=family)
        changes = request.data.dict() if hasattr(request.data, "dict") else dict(request.data)
        if "document_date" in changes:
            changes["document_date"] = parse_date(str(changes["document_date"] or "")) or None
        doc = services.update_document(account=request.user, document=doc, changes=changes)
        return Response(_serialize(doc, request.user))


class DocumentDownloadView(APIView):
    """The only way to get a document's bytes: checks access, logs it."""

    def get(self, request, document_id):
        family = resolve_family_group(request)
        doc = services.get_document(account=request.user, document_id=document_id, family_group=family)
        if doc.status == Document.Status.DISPOSED:
            raise ValidationPlatformError("This document was disposed of; only its disposal record remains.")
        services.record_download(account=request.user, document=doc)
        handle = doc.file.file.open("rb")
        return FileResponse(
            handle,
            as_attachment=True,
            filename=doc.file.original_filename,
            content_type=doc.file.content_type or "application/octet-stream",
        )


class DocumentArchiveView(APIView):
    def post(self, request, document_id):
        family = resolve_family_group(request)
        doc = services.get_document(account=request.user, document_id=document_id, family_group=family)
        doc = services.set_archived(
            account=request.user, document=doc, archived=True, reason=request.data.get("reason") or ""
        )
        return Response(_serialize(doc, request.user))


class DocumentRestoreView(APIView):
    def post(self, request, document_id):
        family = resolve_family_group(request)
        doc = services.get_document(account=request.user, document_id=document_id, family_group=family)
        doc = services.set_archived(account=request.user, document=doc, archived=False)
        return Response(_serialize(doc, request.user))


class DocumentShareListCreateView(APIView):
    def get(self, request, document_id):
        family = resolve_family_group(request)
        doc = services.get_document(account=request.user, document_id=document_id, family_group=family)
        if not services.can_manage_sharing(account=request.user, document=doc):
            raise PermissionDeniedError("You are not allowed to see this document's sharing.")
        return Response(
            [
                {
                    "id": str(s.id),
                    "username": s.account.username,
                    "access": s.access,
                    "expires_at": s.expires_at,
                }
                for s in doc.shares.select_related("account")
            ]
        )

    def post(self, request, document_id):
        family = resolve_family_group(request)
        doc = services.get_document(account=request.user, document_id=document_id, family_group=family)
        recipient = UserAccount.objects.filter(username=(request.data.get("username") or "").strip()).first()
        if recipient is None:
            raise ValidationPlatformError("No such user.")
        expires = request.data.get("expires_at")
        share = services.share_document(
            account=request.user,
            document=doc,
            recipient=recipient,
            access=request.data.get("access") or "view",
            expires_at=parse_datetime(expires) if expires else None,
        )
        return Response(
            {"id": str(share.id), "username": recipient.username, "access": share.access},
            status=status.HTTP_201_CREATED,
        )


class DocumentShareDeleteView(APIView):
    def delete(self, request, document_id, share_id):
        family = resolve_family_group(request)
        doc = services.get_document(account=request.user, document_id=document_id, family_group=family)
        services.unshare_document(account=request.user, document=doc, share_id=share_id)
        return Response(status=status.HTTP_204_NO_CONTENT)



# ---- Phase 2 ---------------------------------------------------------------

from django.http import HttpResponse  # noqa: E402

from apps.platform.common.exceptions import PermissionDeniedError as _Denied  # noqa: E402

from . import lifecycle  # noqa: E402
from .models import DocumentCategory as _Category  # noqa: E402
from .models import RetentionRule  # noqa: E402


def _doc(request, document_id):
    family = resolve_family_group(request)
    return services.get_document(account=request.user, document_id=document_id, family_group=family)


class VersionListView(APIView):
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request, document_id):
        doc = _doc(request, document_id)
        return Response([{"number": v.number, "summary": v.summary, "by": v.created_by.username if v.created_by_id else None,
                          "at": v.created_at, "size_bytes": v.file.size_bytes, "checksum_sha256": v.checksum_sha256,
                          "filename": v.file.original_filename, "restored_from": v.restored_from, "scan_status": v.scan_status,
                          "current": v.number == doc.current_version}
                         for v in doc.versions.select_related("file", "created_by")])

    def post(self, request, document_id):
        doc = _doc(request, document_id)
        based = request.data.get("based_on")
        v = lifecycle.add_version(account=request.user, document=doc, upload=request.FILES.get("file"),
                                  summary=request.data.get("summary") or "", based_on=int(based) if based not in (None, "") else None)
        return Response({"number": v.number, "document": _serialize(doc, request.user)}, status=status.HTTP_201_CREATED)


class VersionDownloadView(APIView):
    def get(self, request, document_id, number):
        doc = _doc(request, document_id)
        v = lifecycle.get_version(account=request.user, document=doc, number=number)
        services.record_download(account=request.user, document=doc)
        return FileResponse(v.file.file.open("rb"), as_attachment=True, filename=f"v{v.number}-{v.file.original_filename}",
                            content_type=v.file.content_type or "application/octet-stream")


class VersionRestoreView(APIView):
    def post(self, request, document_id, number):
        doc = _doc(request, document_id)
        v = lifecycle.restore_version(account=request.user, document=doc, number=number)
        return Response({"number": v.number})


class IntegrityView(APIView):
    def post(self, request, document_id):
        return Response(lifecycle.verify_integrity(account=request.user, document=_doc(request, document_id)))


class PreviewView(APIView):
    def get(self, request, document_id):
        result = lifecycle.preview(account=request.user, document=_doc(request, document_id))
        if result is None:
            raise ValidationPlatformError("No preview for this kind of file. Download it to open it.")
        content_type, body = result
        response = HttpResponse(body, content_type=content_type)
        # A derived preview, never the original; locked down so it can't run anything.
        response["X-Content-Type-Options"] = "nosniff"
        response["Content-Security-Policy"] = "default-src 'none'; sandbox"
        response["Cache-Control"] = "private, no-store"
        return response


class SupersedeView(APIView):
    def post(self, request, document_id):
        doc = _doc(request, document_id)
        replacement = _doc(request, request.data.get("replacement_id"))
        lifecycle.supersede(account=request.user, document=doc, replacement=replacement, reason=request.data.get("reason") or "",
                            effective=parse_date(request.data.get("effective") or "") or None)
        return Response(_serialize(doc, request.user))


class EventListView(APIView):
    def get(self, request, document_id):
        doc = _doc(request, document_id)
        if not services.can_edit(account=request.user, document=doc):
            raise _Denied("Only people who can edit the document see its history.")
        return Response([{"at": e.created_at, "actor": e.actor.username if e.actor_id else None, "action": e.action,
                          "summary": e.summary} for e in doc.events.select_related("actor")[:200]])


class RetentionView(APIView):
    """{action: keep, years, reason} | {action: hold|release, reason, authority} | {action: request_disposal|approve_disposal, reason}"""

    def post(self, request, document_id):
        doc = _doc(request, document_id)
        d = request.data
        action = d.get("action")
        if action == "keep":
            lifecycle.keep_longer(account=request.user, document=doc, years=d.get("years") or 1, reason=d.get("reason") or "")
        elif action in ("hold", "release"):
            lifecycle.set_legal_hold(account=request.user, document=doc, on=action == "hold", reason=d.get("reason") or "",
                                     authority=d.get("authority") or "")
        elif action == "request_disposal":
            lifecycle.request_disposal(account=request.user, document=doc, reason=d.get("reason") or "")
        elif action == "approve_disposal":
            record = lifecycle.approve_disposal(account=request.user, document=doc)
            return Response({"disposed": True, "certificate": str(record.id)})
        else:
            raise ValidationPlatformError("Unknown action.")
        doc.refresh_from_db()
        return Response(_serialize(doc, request.user))


class RetentionRuleView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        return Response([{"category": r.category.name, "category_id": str(r.category_id), "keep_years": r.keep_years, "basis": r.basis}
                         for r in RetentionRule.objects.filter(family_group=family).select_related("category")])

    def post(self, request):
        family = resolve_family_group(request)
        category = _Category.objects.filter(id=request.data.get("category_id")).filter(
            Q(family_group__isnull=True) | Q(family_group=family)).first()
        if category is None:
            raise ValidationPlatformError("Choose a category.")
        r = lifecycle.set_rule(account=request.user, family_group=family, category=category, keep_years=request.data.get("keep_years") or 0,
                               basis=request.data.get("basis") or "")
        return Response({"category": r.category.name, "keep_years": r.keep_years, "basis": r.basis}, status=status.HTTP_201_CREATED)


# ---- documents on other records -------------------


def _linked_row(link, doc, account, spec, record) -> dict:
    from . import links as L

    kind = next((k.label for k in spec.kinds if k.code == link.kind), link.kind)
    return {
        "link_id": str(link.id),
        "kind": link.kind,
        "kind_label": kind,
        "added_by_name": name_of(link.added_by) if link.added_by_id else None,
        "added_at": link.created_at,
        "can_unlink": L.can_unlink(account=account, link=link, spec=spec, record=record),
        "document": {
            "id": str(doc.id),
            "title": doc.title,
            "classification": doc.classification,
            "owner_type": doc.owner_type,
            "current_version": doc.current_version,
            "status": doc.status,
            "file": {"filename": doc.file.original_filename, "content_type": doc.file.content_type, "size_bytes": doc.file.size_bytes},
            "previewable": os.path.splitext(doc.file.original_filename or "")[1].lower() in lifecycle.PREVIEW_TYPES,
            "created_at": doc.created_at,
        },
    }


class RecordTypesView(APIView):
    """The records that take documents, and the kinds of document for each."""

    def get(self, request):
        from . import links as L

        return Response([
            {"record_type": s.record_type, "area": s.area, "label": L.RECORD_LABELS.get(s.record_type, s.record_type),
             "can_check_missing": s.all_ids is not None,
             "kinds": [{"code": k.code, "label": k.label} for k in s.kinds]}
            for s in L.registered_types()
        ])


class RecordDocumentsView(APIView):
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request, record_type, record_id):
        from . import links as L

        family = resolve_family_group(request)
        spec, record, rows = L.linked_documents(account=request.user, family_group=family, record_type=record_type, record_id=record_id)
        return Response({
            "record_type": spec.record_type,
            "record_id": str(record_id),
            "label": spec.label(record),
            "can_add": spec.can_add(request.user, record),
            "kinds": [{"code": k.code, "label": k.label} for k in spec.kinds],
            "documents": [_linked_row(link, doc, request.user, spec, record) for link, doc in rows],
        })

    def post(self, request, record_type, record_id):
        from . import links as L

        family = resolve_family_group(request)
        link, doc = L.attach_upload(
            account=request.user,
            family_group=family,
            record_type=record_type,
            record_id=record_id,
            upload=request.FILES.get("file"),
            title=request.data.get("title") or "",
            kind=request.data.get("kind") or "",
            classification=request.data.get("classification") or "",
            description=request.data.get("description") or "",
            document_date=parse_date(request.data.get("document_date") or "") or None,
            allow_duplicate=str(request.data.get("allow_duplicate") or "").lower() in {"1", "true", "yes", "on"},
        )
        spec, record = L.record_for(account=request.user, family_group=family, record_type=record_type, record_id=record_id)
        return Response(_linked_row(link, doc, request.user, spec, record), status=status.HTTP_201_CREATED)


class RecordAttachView(APIView):
    def post(self, request, record_type, record_id):
        from . import links as L

        family = resolve_family_group(request)
        link, doc = L.attach_existing(account=request.user, family_group=family, record_type=record_type, record_id=record_id,
                                      document_id=request.data.get("document_id"), kind=request.data.get("kind") or "")
        spec, record = L.record_for(account=request.user, family_group=family, record_type=record_type, record_id=record_id)
        return Response(_linked_row(link, doc, request.user, spec, record), status=status.HTTP_201_CREATED)


class DocumentLinkView(APIView):
    def delete(self, request, link_id):
        from . import links as L

        L.unlink(account=request.user, family_group=resolve_family_group(request), link_id=link_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class RecordsMissingView(APIView):
    """Records of one type with no document of one kind, e.g. properties with no title deed."""

    def get(self, request, record_type):
        from . import links as L

        family = resolve_family_group(request)
        kind, rows = L.records_missing(account=request.user, family_group=family, record_type=record_type,
                                       kind=request.query_params.get("kind") or "")
        return Response({"kind": {"code": kind.code, "label": kind.label}, "records": rows})


class AskToSeeView(APIView):
    """Ask the person who looks after a document to share it with you (Batch 12.2)."""

    def post(self, request, document_id):
        family = resolve_family_group(request)
        services.ask_to_see(account=request.user, document_id=document_id, family_group=family,
                            reason=str(request.data.get("reason") or ""))
        return Response({"status": "asked"}, status=status.HTTP_201_CREATED)
