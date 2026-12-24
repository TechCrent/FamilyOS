"""D04 API. Access is worked out per contact record from its ownership."""

from django.http import HttpResponse
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.paging import paged
from apps.platform.identity.models import UserAccount

from . import services as s
from .models import ContactAddress, ContactChannel, ContactCollection, ContactImport, IdentityMergeRecord


def _user(username):
    return UserAccount.objects.filter(username=username or "").first() if username else None


class ContactListCreateView(APIView):
    def get(self, request):
        family = None
        if request.headers.get("X-Family-Group-Id") or request.query_params.get("family_group_id"):
            family = resolve_family_group(request)
        if family is None:
            return Response([s.serialize(request.user, r, s.access(request.user, r)) for r in s.visible_contact_records(account=request.user)[:200]])
        return paged(request, s.directory(request.user, family, request.query_params))

    def post(self, request):
        ownership = request.data.get("ownership_type") or "personal"
        family = resolve_family_group(request, required=ownership != "personal")
        if family is None:
            record = s.create_personal_contact(account=request.user, display_name=(request.data.get("display_name") or "").strip(),
                                               channel_type=request.data.get("channel_type") or "phone", value=(request.data.get("value") or "").strip())
        else:
            data = dict(request.data)
            if data.get("value") and not data.get("channels"):
                data["channels"] = [{"channel_type": data.get("channel_type") or "mobile", "value": data["value"], "is_primary": True}]
            record = s.create_contact(account=request.user, fg=family, data=data)
        from apps.platform.common.undo import token_for

        return Response({**s.serialize(request.user, record, s.access(request.user, record), full=True),
                         "undo": token_for(request.user, "contact", record)}, status=status.HTTP_201_CREATED)


class ContactDetailView(APIView):
    def get(self, request, record_id):
        r, acts = s.get_record(request.user, record_id)
        return Response(s.serialize(request.user, r, acts, full=True))


class OverviewView(APIView):
    def get(self, request):
        fg = resolve_family_group(request)
        me = request.user
        from apps.departments.businesses.models import Business
        from apps.departments.businesses.services import actions_for as business_actions

        return Response({
            "can": {"manage": s._perm(me, fg, s.PERM_MANAGE), "sensitive": s._perm(me, fg, s.PERM_SENSITIVE),
                    "review_identities": s._perm(me, fg, s.PERM_REVIEW)},
            "businesses": [{"id": str(b.id), "name": b.name} for b in Business.objects.filter(family_group=fg, is_archived=False)
                           if {"manage", "edit:registry"} & business_actions(me, b)],
            "channel_types": s.CHANNEL_TYPES, "address_types": s.ADDRESS_TYPES, "categories": s.CATEGORIES,
            "emergency_kinds": s.EMERGENCY_KINDS, "methods": s.METHODS, "sensitive_config": s.sensitive_config(fg),
            "collections": s.collections_for(me, fg), "maintenance": s.maintenance(me, fg),
            "emergency": s.emergency_directory(me, fg), "introductions": s.introductions_for(me),
        })


class IdentityReviewView(APIView):
    def get(self, request):
        fg = resolve_family_group(request)
        return Response({"candidates": s.identity_candidates(request.user, fg),
                         "merges": [{"id": str(m.id), "keep": m.keep.display_name, "duplicate": m.duplicate.display_name, "reason": m.reason,
                                     "undone": bool(m.undone_at)} for m in IdentityMergeRecord.objects.filter(family_group=fg).select_related("keep", "duplicate")]})


class ExportView(APIView):
    def get(self, request):
        fg = resolve_family_group(request)
        fmt = request.query_params.get("as", "csv")  # "format" is reserved by DRF
        if fmt == "vcf":
            resp = HttpResponse(s.export_vcard(request.user, fg, request.query_params), content_type="text/vcard; charset=utf-8")
            resp["Content-Disposition"] = 'attachment; filename="contacts.vcf"'
        else:
            resp = HttpResponse(s.export_csv(request.user, fg, request.query_params), content_type="text/csv; charset=utf-8")
            resp["Content-Disposition"] = 'attachment; filename="contacts.csv"'
        return resp


class ImportView(APIView):
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request):
        fg = resolve_family_group(request)
        f = request.FILES.get("file")
        if f is not None:
            raw = f.read(2_000_001)
            name = f.name
        else:
            raw = (request.data.get("text") or "").encode()
            name = request.data.get("file_name") or "pasted"
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("latin-1")
        imp = s.import_preview(account=request.user, fg=fg, text=text, file_name=name, ownership=request.data.get("ownership") or "personal")
        return Response(s.import_payload(imp), status=201)


def _rec(request, rid):
    return s.get_record(request.user, rid)


class ActionView(APIView):
    def post(self, request, action):
        fg = resolve_family_group(request)
        d, me = request.data, request.user
        out: object = {"ok": True}
        if action in ("update", "emergency", "deactivate", "reactivate", "verify", "channel", "address", "share", "unshare",
                      "representative", "document", "make-emergency-contact"):
            r, acts = _rec(request, d.get("id"))
            if action == "update":
                s.update_contact(account=me, record=r, acts=acts, data=d.get("changes") or {}, reason=d.get("reason") or "")
            elif action == "emergency":
                s.set_emergency(account=me, record=r, acts=acts, kind=d.get("kind") or "", priority=d.get("priority"))
            elif action in ("deactivate", "reactivate"):
                s.deactivate(account=me, record=r, acts=acts, active=action == "reactivate", reason=d.get("reason") or "")
            elif action == "verify":
                s.mark_verified(account=me, record=r, acts=acts)
            elif action == "channel":
                s.add_channel(account=me, record=r, acts=acts, data=d)
            elif action == "address":
                s.add_address(account=me, record=r, acts=acts, data=d)
            elif action == "share":
                s.share(account=me, record=r, acts=acts, with_account=_user(d.get("username")), sections=d.get("sections") or [],
                        can_edit=bool(d.get("can_edit")), expires_on=d.get("expires_on"))
            elif action == "unshare":
                s.unshare(account=me, record=r, acts=acts, share_id=d.get("share_id"))
            elif action == "representative":
                s.add_representative(account=me, record=r, acts=acts, name=d.get("name"), role=d.get("role") or "",
                                     representative_id=d.get("representative_id"), starts_on=d.get("starts_on"), ends_id=d.get("ends_id"),
                                     source=d.get("source") or "")
            elif action == "document":
                s.attach_document(account=me, record=r, acts=acts, document_id=d.get("document_id"))
            else:
                c = s.make_emergency_contact(account=me, record=r, acts=acts, purpose=d.get("purpose") or "primary",
                                             relationship=d.get("relationship") or "")
                out = {"emergency_contact_id": str(c.id)}
            if action not in ("make-emergency-contact",):
                r, acts = _rec(request, d.get("id"))
                out = s.serialize(me, r, acts, full=True)
        elif action == "channel-decide":
            c = ContactChannel.objects.filter(id=d.get("channel_id")).select_related("record").first() if s._uuid_ok(d.get("channel_id")) else None
            if c is None:
                raise PermissionDeniedError("Not found.")
            r, acts = s.get_record(me, c.record_id)
            s.decide_channel(account=me, record=r, acts=acts, channel=c, decision=d.get("decision") or "", reason=d.get("reason") or "")
        elif action == "address-decide":
            a = ContactAddress.objects.filter(id=d.get("address_id")).first() if s._uuid_ok(d.get("address_id")) else None
            if a is None:
                raise PermissionDeniedError("Not found.")
            r, acts = s.get_record(me, a.record_id)
            s.decide_address(account=me, record=r, acts=acts, address=a, decision=d.get("decision") or "", reason=d.get("reason") or "")
        elif action == "collection":
            c = s.create_collection(account=me, fg=fg, name=d.get("name"), description=d.get("description") or "",
                                    shared_with_family=bool(d.get("family")), tags=d.get("tags"))
            out = {"id": str(c.id)}
        elif action in ("collection-add", "collection-remove"):
            c = ContactCollection.objects.filter(id=d.get("collection_id"), family_group=fg, is_archived=False).first() if s._uuid_ok(d.get("collection_id")) else None
            if c is None or not s.collection_visible(me, c):
                raise PermissionDeniedError("Not found.")
            r, _ = _rec(request, d.get("id"))
            s.collection_add(account=me, c=c, record=r, remove=action == "collection-remove")
        elif action == "introduction":
            i = s.add_introduction(account=me, fg=fg, data=d)
            out = {"id": str(i.id)}
        elif action == "classification":
            s.set_sensitive_config(account=me, fg=fg, channels=d.get("channels"), addresses=d.get("addresses"))
        elif action == "identity-merge":
            m = s.merge_identities(account=me, fg=fg, keep_id=d.get("keep"), dup_id=d.get("duplicate"), reason=d.get("reason"))
            out = {"id": str(m.id)}
        elif action == "identity-unmerge":
            m = IdentityMergeRecord.objects.filter(id=d.get("id"), family_group=fg).first() if s._uuid_ok(d.get("id")) else None
            if m is None:
                raise PermissionDeniedError("Not found.")
            s.undo_merge(account=me, fg=fg, merge=m, reason=d.get("reason"))
        elif action in ("import-apply", "import-rollback", "import-discard"):
            imp = ContactImport.objects.filter(id=d.get("id"), family_group=fg, owner=me).first() if s._uuid_ok(d.get("id")) else None
            if imp is None:
                raise PermissionDeniedError("Not found.")
            if action == "import-apply":
                out = s.import_payload(s.import_apply(account=me, fg=fg, imp=imp, skip=d.get("skip") or []))
            elif action == "import-rollback":
                out = s.import_rollback(account=me, fg=fg, imp=imp)
            else:
                imp.status = "discarded"
                imp.save(update_fields=["status", "updated_at"])
        else:
            raise ValidationPlatformError("Unknown action.")
        return Response(out)
