"""D02 Stage 2 API."""

from __future__ import annotations

import csv
import io

from django.db.models import Q
from django.http import HttpResponse
from rest_framework.exceptions import MethodNotAllowed
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import Person

from . import confirmations, gedcom, record_photos
from . import services as s
from .models import (
    FamilyBranch,
    FamilyMembership,
    FamilyRelationship,
    GedcomImport,
    HistoricalAccount,
    IdentityCorrection,
    IdentityMerge,
    RestrictionRequest,
    VerificationEvent,
)
from .models_stage2 import ARCHIVE_CATEGORIES, DIGITISATION


def _ctx(request):
    fg = resolve_family_group(request)
    return fg, request.user


def _one(model, oid, **filters):
    obj = model.objects.filter(id=oid, **filters).first() if s._is_uuid(oid) else None
    if obj is None:
        raise PermissionDeniedError("Not found.")
    return obj


def overview(account, fg) -> dict:
    manage, verify, curate = s.can_manage(account, fg), s.can_verify(account, fg), s.can_curate(account, fg)
    data = {
        "family": {"id": str(fg.id), "name": fg.name, "description": fg.description, "history": fg.history,
                   "status": fg.status, "submission_policy": s.submission_policy(fg)},
        "me": {"person_id": str(account.person_id), "username": account.username},
        "can": {"manage": manage, "verify": verify, "curate": curate},
        "branches": [{"id": str(b.id), "name": b.name, "description": b.description,
                      "parent_id": str(b.parent_branch_id) if b.parent_branch_id else None,
                      "members": b.memberships.exclude(status__in=["archived", "pending"]).count()}
                     for b in FamilyBranch.objects.filter(family_group=fg, is_archived=False)],
        "relationship_types": [c.value for c in FamilyRelationship.RelationshipType],
        "life_event_types": s.LIFE_EVENT_TYPES,
        "archive_categories": ARCHIVE_CATEGORIES,
        "digitisation": DIGITISATION,
        "collections": [{"id": str(c.id), "name": c.name, "restricted": c.restricted, "description": c.description}
                        for c in s.visible_collections(account, fg)],
        "my_submissions": [{"membership_id": str(m.id), "name": m.person.display_name, "status": m.status, "review_note": m.review_note}
                           for m in FamilyMembership.objects.filter(family_group=fg, requested_by=account).exclude(
                               person=account.person).select_related("person").order_by("-created_at")[:20]],
        # Added by one person and waiting for another to confirm them.
        "to_confirm": [confirmations.payload(account, m) for m in confirmations.waiting(fg).order_by("-created_at")[:200]],
    }
    if manage:
        data["pending_members"] = [{"membership_id": str(m.id), "person_id": str(m.person_id), "name": m.person.display_name,
                                    "requested_by": m.requested_by.username if m.requested_by else None, "notes": m.notes,
                                    "born": m.person.date_of_birth, "submitted": m.created_at}
                                   for m in FamilyMembership.objects.filter(family_group=fg, status="pending", is_archived=False)
                                   .select_related("person", "requested_by")]
        data["merges"] = [{"id": str(x.id), "keep": x.keep.display_name, "keep_id": x.keep.public_id, "duplicate": x.duplicate.display_name,
                           "duplicate_id": x.duplicate.public_id, "reason": x.reason, "status": x.status,
                           "proposed_by": x.proposed_by.username if x.proposed_by else None, "summary": x.summary}
                          for x in IdentityMerge.objects.filter(family_group=fg).select_related("keep", "duplicate", "proposed_by")[:30]]
        data["imports"] = [gedcom.preview_payload(i) | {"people": []} for i in GedcomImport.objects.filter(family_group=fg).order_by("-created_at")[:5]]
    if manage or verify:
        corr = IdentityCorrection.objects.filter(family_group=fg, status="pending").exclude(submitted_by=account).exclude(
            person=account.person).select_related("person", "submitted_by")
        if not verify:
            corr = corr.exclude(field__in=s.SENSITIVE_IDENTITY)
        data["corrections"] = [s.correction_payload(c) for c in corr[:50]]
        # What I sent is reviewed by someone else; it's listed so it isn't lost.
        data["my_corrections"] = [s.correction_payload(c) for c in IdentityCorrection.objects.filter(
            family_group=fg, status="pending", submitted_by=account).select_related("person", "submitted_by")[:50]]
    if verify:
        queue = FamilyRelationship.objects.filter(family_group=fg, is_archived=False, superseded_by__isnull=True,
                                                  verification_status__in=["evidence_submitted", "under_review", "disputed"]).select_related(
            "from_person", "to_person", "recorded_by")
        data["verification_queue"] = {
            "relationships": [s.relationship_payload(r) for r in queue[:100]],
            "life_events": [s.life_event_payload(e) for e in s.visible_life_events(account, fg).filter(
                verification_status__in=["evidence_submitted", "under_review", "disputed"])[:100]],
        }
    if curate:
        data["restriction_requests"] = [{"id": str(r.id), "item_id": str(r.item_id), "item": r.item.title, "reason": r.reason,
                                         "requested_by": r.requested_by.username if r.requested_by else None}
                                        for r in RestrictionRequest.objects.filter(item__family_group=fg, status="pending").select_related("item", "requested_by")]
    return data


class OverviewView(APIView):
    def get(self, request):
        fg, me = _ctx(request)
        return Response(overview(me, fg))


class PersonProfileView(APIView):
    def get(self, request, person_id):
        fg, me = _ctx(request)
        return Response(s.profile(me, fg, s.visible_person(me, fg, person_id)))


class PersonByPublicIdView(APIView):
    """A person link with the public ID (person/P-...) opens the same profile."""

    def get(self, request, public_id):
        from apps.platform.common.exceptions import PermissionDeniedError
        from apps.platform.identity.models import Person

        fg, me = _ctx(request)
        person_id = Person.objects.filter(public_id=public_id.upper()).values_list("id", flat=True).first()
        if person_id is None:
            raise PermissionDeniedError("Person not found.")  # the same answer as a hidden person
        return Response(s.profile(me, fg, s.visible_person(me, fg, person_id)))


class TreeView(APIView):
    def get(self, request):
        fg, me = _ctx(request)
        branch = request.query_params.get("branch")
        return Response(s.tree(me, fg, branch_id=branch if branch and s._is_uuid(branch) else None))


class PathView(APIView):
    def get(self, request):
        fg, me = _ctx(request)
        a = s.visible_person(me, fg, request.query_params.get("a"))
        b = s.visible_person(me, fg, request.query_params.get("b"))
        path = s.relationship_path(fg, a.id, b.id)
        return Response({"from": a.display_name, "to": b.display_name, "path": path, "found": path is not None,
                         "note": "Worked out from recorded relationships; it is never saved and never overrides them."})


class LineageView(APIView):
    def get(self, request, person_id):
        fg, me = _ctx(request)
        p = s.visible_person(me, fg, person_id)
        direction = request.query_params.get("direction", "up")
        if direction not in ("up", "down"):
            raise ValidationPlatformError("direction is up or down.")
        try:
            depth = int(request.query_params.get("depth", 6))
        except ValueError:
            depth = 6
        return Response({"person": p.display_name, "direction": direction, "people": s.lineage(fg, p.id, direction=direction, depth=depth)})


class TimelineView(APIView):
    def get(self, request):
        fg, me = _ctx(request)
        person = request.query_params.get("person")
        if person:
            s.visible_person(me, fg, person)
        branch = request.query_params.get("branch")
        return Response(s.timeline(me, fg, person_id=person or None, branch_id=branch if branch and s._is_uuid(branch) else None))


class ArchiveView(APIView):
    def get(self, request, item_id=None):
        fg, me = _ctx(request)
        if item_id:
            return Response(s.item_payload(me, fg, s.get_item(me, fg, item_id), full=True))
        qs = s.visible_items(me, fg).select_related("collection", "branch", "contributor", "custodian").prefetch_related("people", "photos")
        p = request.query_params
        if p.get("q"):
            qs = qs.filter(Q(title__icontains=p["q"]) | Q(description__icontains=p["q"]) | Q(transcript__icontains=p["q"])
                           | Q(subjects__icontains=p["q"]))
        if p.get("category"):
            qs = qs.filter(category=p["category"])
        if p.get("collection") and s._is_uuid(p["collection"]):
            qs = qs.filter(collection_id=p["collection"])
        if p.get("person") and s._is_uuid(p["person"]):
            qs = qs.filter(people=p["person"])
        items = [s.item_payload(me, fg, i) for i in qs[:300]]
        if p.get("tag"):
            items = [i for i in items if p["tag"].lower() in i["tags"]]
        return Response(items)


class RecordPhotosView(APIView):
    """Photos on an archive item (kind "item") or a family story (kind "story"): add one at a time (multipart
    "photo", optional "caption"), fetch one ("?size=full"), remove one. Every call checks the record again."""

    parser_classes = [MultiPartParser, FormParser, JSONParser]
    kind = "item"

    def _record(self, request, record_id):
        fg, me = _ctx(request)
        record = s.get_item(me, fg, record_id) if self.kind == "item" else s.get_account(me, fg, record_id)
        return fg, me, record

    def post(self, request, record_id):
        fg, me, record = self._record(request, record_id)
        photo = record_photos.add_photo(account=me, fg=fg, record=record, upload=request.FILES.get("photo"),
                                        caption=request.data.get("caption") or "")
        return Response({"id": str(photo.id), "caption": photo.caption, "position": photo.position}, status=201)

    def get(self, request, record_id, photo_id=None):
        if photo_id is None:
            raise MethodNotAllowed("GET")
        fg, me, record = self._record(request, record_id)
        size = "full" if request.query_params.get("size") == "full" else "preview"
        return record_photos.photo_response(account=me, fg=fg, record=record, photo_id=photo_id, size=size)

    def delete(self, request, record_id, photo_id):
        fg, me, record = self._record(request, record_id)
        record_photos.remove_photo(account=me, fg=fg, record=record, photo_id=photo_id)
        return Response({"ok": True})


class AccountsView(APIView):
    def get(self, request):
        fg, me = _ctx(request)
        return Response(s.accounts_for(me, fg, person_id=request.query_params.get("person") or None,
                                       event_id=request.query_params.get("event") or None))


class VerificationHistoryView(APIView):
    def get(self, request, kind, oid):
        fg, me = _ctx(request)
        if kind == "relationship":
            obj = _one(FamilyRelationship, oid, family_group=fg)
            s.visible_person(me, fg, obj.from_person_id)
        elif kind == "life_event":
            obj = s.get_life_event(me, fg, oid)
        else:
            raise PermissionDeniedError("Not found.")
        return Response({"evidence": s.evidence_payload(kind, obj.id),
                         "history": [{"from": v.from_status, "to": v.to_status, "note": v.note, "at": v.created_at,
                                      "by": v.actor.username if v.actor else None}
                                     for v in VerificationEvent.objects.filter(subject_type=kind, subject_id=obj.id).select_related("actor")]})


class GedcomExportView(APIView):
    def get(self, request):
        fg, me = _ctx(request)
        resp = HttpResponse(gedcom.export(me, fg), content_type="text/plain; charset=utf-8")
        resp["Content-Disposition"] = f'attachment; filename="{fg.slug}.ged"'
        return resp


class MembersCsvView(APIView):
    def get(self, request):
        fg, me = _ctx(request)
        s.require_member(me, fg)
        rows = s.directory(me, fg, request.query_params)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Name", "Public ID", "Status", "Branch", "Family role", "Generation", "Deceased", "Occupation", "Location"])
        for r in rows:
            w.writerow([_safe(r["display_name"]), r["public_id"], r["status"], _safe(r["branch"] or ""), _safe(r["family_role"]),
                        r["generation"] or "", "yes" if r["is_deceased"] else "no", _safe(r["occupation"]), _safe(r["location"])])
        s._audit(me, fg, "members.exported", f"Member list exported ({len(rows)})", "FamilyGroup", fg.id)
        resp = HttpResponse(buf.getvalue(), content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = f'attachment; filename="{fg.slug}-members.csv"'
        return resp


def _safe(v: str) -> str:
    """Stop spreadsheet formula injection in exported cells."""
    v = v or ""
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


class GedcomImportView(APIView):
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request, import_id):
        fg, me = _ctx(request)
        if not s.can_manage(me, fg):
            raise PermissionDeniedError("Not found.")
        return Response(gedcom.preview_payload(_one(GedcomImport, import_id, family_group=fg)))

    def post(self, request):
        fg, me = _ctx(request)
        f = request.FILES.get("file")
        if f is None:
            raise ValidationPlatformError("Choose a GEDCOM file.")
        imp = gedcom.preview(account=me, fg=fg, file_name=f.name, content=f.read(gedcom.MAX_BYTES + 1))
        return Response(gedcom.preview_payload(imp), status=201)


def _person(me, fg, pid):
    return s.visible_person(me, fg, pid)


class ActionView(APIView):
    def post(self, request, action):
        fg, me = _ctx(request)
        d = request.data
        out: object = {"ok": True}
        if action == "family-update":
            s.update_family(account=me, fg=fg, data=d)
        elif action == "submit-person":
            m = s.submit_person(account=me, fg=fg, data=d)
            out = {"membership_id": str(m.id), "person_id": str(m.person_id), "status": m.status}
        elif action == "person-confirm":
            m = s.membership_of(fg, _person(me, fg, d.get("person_id")))
            m = confirmations.confirm(account=me, membership=m)
            out = {"person_id": str(m.person_id), "status": m.status}
        elif action == "membership-details":
            s.update_membership_details(account=me, fg=fg, membership=_one(FamilyMembership, d.get("id"), family_group=fg), data=d)
        elif action == "profile-update":
            s.update_own_profile(account=me, data=d)
            out = s.profile(me, fg, me.person)
        elif action == "name-add":
            s.add_name_variation(account=me, fg=fg, person=_person(me, fg, d.get("person_id")), name=d.get("name"),
                                 name_type=d.get("name_type") or "alias")
        elif action == "correction-submit":
            c = s.submit_correction(account=me, fg=fg, person=_person(me, fg, d.get("person_id")), field=d.get("field"),
                                    new_value=d.get("new_value"), reason=d.get("reason"), document_id=d.get("document_id") or None,
                                    source=d.get("source") or "")
            out = s.correction_payload(c)
        elif action == "correction-review":
            c = s.review_correction(account=me, fg=fg, correction=_one(IdentityCorrection, d.get("id"), family_group=fg),
                                    approve=bool(d.get("approve")), note=d.get("note") or "")
            out = s.correction_payload(c)
        elif action in ("evidence-add", "verify", "dispute"):
            kind = d.get("kind")
            if kind == "relationship":
                obj = _one(FamilyRelationship, d.get("id"), family_group=fg, is_archived=False)
                s.visible_person(me, fg, obj.from_person_id)
            elif kind == "life_event":
                obj = s.get_life_event(me, fg, d.get("id"))
            elif kind == "correction" and action == "evidence-add":
                obj = _one(IdentityCorrection, d.get("id"), family_group=fg)
                if obj.submitted_by_id != me.id and not (s.can_manage(me, fg) or s.can_verify(me, fg)):
                    raise PermissionDeniedError("Not found.")
            else:
                raise ValidationPlatformError("Unknown record kind.")
            if action == "evidence-add":
                s.add_evidence(account=me, fg=fg, subject_type=kind, subject=obj, document_id=d.get("document_id") or None,
                               source=d.get("source") or "")
            elif action == "verify":
                s.verify(account=me, fg=fg, subject_type=kind, obj=obj, decision=d.get("decision") or "", note=d.get("note") or "")
            else:
                s.dispute(account=me, fg=fg, subject_type=kind, obj=obj, reason=d.get("reason"))
        elif action == "relationship-correct":
            rel = _one(FamilyRelationship, d.get("id"), family_group=fg, is_archived=False)
            s.visible_person(me, fg, rel.from_person_id)
            out = s.relationship_payload(s.correct_relationship(account=me, fg=fg, rel=rel, data=d.get("changes") or {}, reason=d.get("reason")))
        elif action == "relationship-remove":
            rel = _one(FamilyRelationship, d.get("id"), family_group=fg, is_archived=False)
            s.archive_relationship(account=me, fg=fg, rel=rel, reason=d.get("reason"))
        elif action == "merge-propose":
            keep = Person.objects.filter(public_id=(d.get("keep") or "").upper()).first()
            dup = Person.objects.filter(public_id=(d.get("duplicate") or "").upper()).first()
            if not keep or not dup:
                raise ValidationPlatformError("Give both public IDs.")
            s.visible_person(me, fg, keep.id), s.visible_person(me, fg, dup.id)
            s.propose_merge(account=me, fg=fg, keep=keep, duplicate=dup, reason=d.get("reason"))
        elif action == "merge-withdraw":
            s.withdraw_merge(account=me, fg=fg, merge=_one(IdentityMerge, d.get("id"), family_group=fg))
        elif action == "merge-decide":
            s.decide_merge(account=me, fg=fg, merge=_one(IdentityMerge, d.get("id"), family_group=fg), approve=bool(d.get("approve")),
                           note=d.get("note") or "")
        elif action == "collection-create":
            c = s.create_collection(account=me, fg=fg, name=d.get("name"), description=d.get("description") or "",
                                    restricted=bool(d.get("restricted")), allowed_people=d.get("allowed_people_ids") or [])
            out = {"id": str(c.id)}
        elif action == "item-add":
            out = s.item_payload(me, fg, s.add_item(account=me, fg=fg, data=d), full=True)
        elif action == "item-edit":
            out = s.item_payload(me, fg, s.edit_item(account=me, fg=fg, item=s.get_item(me, fg, d.get("id")), data=d.get("changes") or {}), full=True)
        elif action == "item-restrict":
            s.request_restriction(account=me, fg=fg, item=s.get_item(me, fg, d.get("id")), reason=d.get("reason"))
        elif action == "restriction-decide":
            req = _one(RestrictionRequest, d.get("id"), item__family_group=fg)
            s.decide_restriction(account=me, fg=fg, req=req, uphold=bool(d.get("uphold")), note=d.get("note") or "")
        elif action == "account-add":
            a = s.add_account(account=me, fg=fg, data=d)
            out = {"id": str(a.id)}
        elif action == "account-note":
            acc = _one(HistoricalAccount, d.get("id"), family_group=fg, is_archived=False)
            if acc.person_id:
                s.visible_person(me, fg, acc.person_id)
            if acc.life_event_id:
                s.get_life_event(me, fg, acc.life_event_id)
            s.add_account_note(account=me, fg=fg, acc=acc, kind=d.get("kind") or "context", text=d.get("text"))
        elif action == "gedcom-apply":
            imp = gedcom.apply(account=me, fg=fg, imp=_one(GedcomImport, d.get("id"), family_group=fg), matches=d.get("matches") or {})
            out = gedcom.preview_payload(imp)
        elif action == "gedcom-discard":
            if not s.can_manage(me, fg):
                raise PermissionDeniedError("Not found.")
            imp = _one(GedcomImport, d.get("id"), family_group=fg, status="preview")
            imp.status = GedcomImport.Status.DISCARDED
            imp.save(update_fields=["status", "updated_at"])
        else:
            raise ValidationPlatformError("Unknown action.")
        return Response(out)
