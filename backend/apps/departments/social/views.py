"""D03 API. Every endpoint works out access from the record's ownership."""

from django.http import HttpResponse
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import UserAccount

from . import services as s
from .models import HandoverDesignation, RelationshipReminder, SocialInteraction, TrustedResponsibility
from .models_stage2 import CLASSIFICATIONS, HANDOVER_PARTS, RESPONSIBILITY_CATEGORIES, SENSITIVE_CATEGORIES


def _fg(request, required=True):
    return resolve_family_group(request, required=required)


def _user(username):
    return UserAccount.objects.filter(username=username or "").first() if username else None


class SocialRelationshipListCreateView(APIView):
    def get(self, request):
        fg = _fg(request, required=False)
        if fg is None:
            qs = s.visible_relationships(account=request.user)
            return Response([s.payload(request.user, r, s.access(request.user, r)) for r in qs[:200]])
        return Response(s.directory(request.user, fg, request.query_params))

    def post(self, request):
        fg = _fg(request, required=False)
        if fg is None:
            rel = s.create_personal_relationship(account=request.user, counterpart_name=(request.data.get("counterpart_name") or "").strip(),
                                                 relationship_category=(request.data.get("relationship_category") or "").strip(),
                                                 description=request.data.get("description") or "",
                                                 sensitivity=request.data.get("sensitivity") or "normal")
        else:
            rel = s.create_relationship(account=request.user, fg=fg, data=request.data)
        return Response(s.payload(request.user, rel, s.access(request.user, rel)), status=status.HTTP_201_CREATED)


class RelationshipDetailView(APIView):
    def get(self, request, relationship_id):
        rel, acts = s.get_relationship(request.user, relationship_id)
        return Response(s.payload(request.user, rel, acts, full=True))


class SocialInteractionCreateView(APIView):
    def post(self, request, relationship_id):
        rel, acts = s.get_relationship(request.user, relationship_id)
        i = s.log_interaction(account=request.user, rel=rel, acts=acts, data=request.data)
        return Response(s.interaction_payload(request.user, i) | {"id": str(i.id), "summary": i.summary}, status=status.HTTP_201_CREATED)


class OverviewView(APIView):
    def get(self, request):
        fg = _fg(request)
        who = s._who(request.user, fg)
        from apps.departments.businesses.models import Business
        from apps.departments.businesses.services import actions_for as business_actions

        businesses = [{"id": str(b.id), "name": b.name} for b in Business.objects.filter(family_group=fg, is_archived=False)
                      if {"manage", "edit:registry"} & business_actions(request.user, b)]
        from apps.platform.authz.models import DelegatedAuthority

        represented = []
        for d in DelegatedAuthority.objects.filter(family_group=fg, representative=request.user.person, status="approved").select_related("represented"):
            probe = s.SocialRelationship(scope="personal", owner_person=d.represented, family_group=fg)
            if s._represents(request.user, probe, "manage"):
                represented.append({"id": str(d.represented_id), "name": d.represented.display_name})
        return Response({
            "can": {"manage_family": who["manage"], "authorise": who["authorise"], "release": who["release"]},
            "businesses": businesses, "represented": represented,
            "categories": {"personal": s.PERSONAL_CATEGORIES, "business": s.BUSINESS_CATEGORIES, "family": s.FAMILY_CATEGORIES},
            "institution_types": s.INSTITUTION_TYPES, "interaction_kinds": s.INTERACTION_KINDS, "reminder_kinds": s.REMINDER_KINDS,
            "responsibility_categories": RESPONSIBILITY_CATEGORIES, "sensitive_categories": SENSITIVE_CATEGORIES,
            "classifications": CLASSIFICATIONS, "handover_parts": HANDOVER_PARTS,
            "reminders": s.my_reminders(request.user),
        })


class TimelineView(APIView):
    def get(self, request):
        return Response(s.timeline(request.user, _fg(request), person_id=request.query_params.get("person") or None))


class MapView(APIView):
    def get(self, request):
        fg = _fg(request)
        p = request.query_params
        if p.get("a") and p.get("b"):
            return Response({"path": s.connection_path(request.user, fg, p["a"], p["b"])})
        kind = p.get("kind", "individual")
        if kind not in ("individual", "family", "organisation", "all"):
            raise ValidationPlatformError("Unknown map.")
        return Response(s.network(request.user, fg, kind=kind, business_id=p.get("business"), include_former=p.get("former") == "true",
                                  category=p.get("category") or None))


class ResponsibilitiesView(APIView):
    def get(self, request):
        return Response(s.responsibilities_for(request.user, _fg(request)))


class SensitiveView(APIView):
    def get(self, request, record_id=None):
        fg = _fg(request)
        if record_id is None:
            return Response(s.my_sensitive(request.user, fg))
        rec, acts = s.get_sensitive(request.user, record_id)
        if rec.family_group_id != fg.id:
            raise PermissionDeniedError("Not found.")
        return Response(s.sensitive_payload(request.user, rec, acts))


class SensitiveExportView(APIView):
    def get(self, request, record_id):
        rec, acts = s.get_sensitive(request.user, record_id, action="exported")
        if "export" not in acts:
            raise PermissionDeniedError("You may view this record but not export it.")
        import json

        data = s.sensitive_payload(request.user, rec, acts)
        data.pop("access_log", None)
        resp = HttpResponse(json.dumps(data, default=str, indent=2), content_type="application/json")
        resp["Content-Disposition"] = f'attachment; filename="restricted-record-{rec.id}.json"'
        return resp


class HandoverView(APIView):
    def get(self, request):
        return Response(s.handover_dashboard(request.user, _fg(request)))


class ExportView(APIView):
    def get(self, request):
        resp = HttpResponse(s.export_csv(request.user, _fg(request), request.query_params), content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = 'attachment; filename="relationships.csv"'
        return resp


def _rel(request, rid):
    return s.get_relationship(request.user, rid)


class ActionView(APIView):
    def post(self, request, action):
        fg = _fg(request)
        d, me = request.data, request.user
        out: object = {"ok": True}
        if action == "update":
            rel, acts = _rel(request, d.get("id"))
            out = s.payload(me, s.update_relationship(account=me, rel=rel, acts=acts, data=d.get("changes") or {}, note=d.get("note") or ""), acts, full=True)
        elif action == "share":
            rel, acts = _rel(request, d.get("id"))
            s.share(account=me, rel=rel, acts=acts, with_account=_user(d.get("username")), include_interactions=bool(d.get("include_interactions")),
                    expires_on=d.get("expires_on"))
        elif action == "unshare":
            rel, acts = _rel(request, d.get("id"))
            s.unshare(account=me, rel=rel, acts=acts, share_id=d.get("share_id"))
        elif action == "merge":
            keep, ka = _rel(request, d.get("keep"))
            dup, da = _rel(request, d.get("duplicate"))
            s.merge_duplicates(account=me, keep=keep, keep_acts=ka, dup=dup, dup_acts=da, reason=d.get("reason"))
        elif action == "representative":
            rel, acts = _rel(request, d.get("id"))
            s.add_representative(account=me, rel=rel, acts=acts, name=d.get("name"), role=d.get("role") or "", person_id=d.get("person_id"),
                                 starts_on=d.get("starts_on"), replaces_id=d.get("replaces_id"))
        elif action == "interaction-correct":
            i = SocialInteraction.objects.filter(id=d.get("id")).select_related("relationship").first() if s._uuid_ok(d.get("id")) else None
            if i is None or not s.access(me, i.relationship):
                raise PermissionDeniedError("Not found.")
            s.correct_interaction(account=me, interaction=i, data=d.get("changes") or {})
        elif action == "reminder":
            rel, acts = _rel(request, d.get("id"))
            r = s.add_reminder(account=me, rel=rel, acts=acts, title=d.get("title"), due_on=d.get("due_on"), kind=d.get("kind") or "follow_up",
                               repeat=d.get("repeat") or "none", assigned_to=_user(d.get("assigned_to")))
            out = s.reminder_payload(r)
        elif action == "reminder-done":
            r = RelationshipReminder.objects.filter(id=d.get("id")).select_related("relationship").first() if s._uuid_ok(d.get("id")) else None
            if r is None:
                raise PermissionDeniedError("Not found.")
            s.complete_reminder(account=me, reminder=r)
        elif action == "responsibility":
            r = s.propose_responsibility(account=me, fg=fg, data=d)
            out = s.resp_payload(me, r, s.resp_access(me, r))
        elif action.startswith("responsibility-"):
            r = TrustedResponsibility.objects.filter(id=d.get("id"), family_group=fg).first() if s._uuid_ok(d.get("id")) else None
            if r is None:
                raise PermissionDeniedError("Not found.")
            r = s.act_responsibility(account=me, r=r, action=action.split("-", 1)[1], data=d)
            out = s.resp_payload(me, r, s.resp_access(me, r))
        elif action == "sensitive":
            rec = s.create_sensitive(account=me, fg=fg, data=d)
            out = {"id": str(rec.id)}
        elif action in ("sensitive-grant", "sensitive-revoke", "sensitive-move"):
            rec, acts = s.get_sensitive(me, d.get("id"), action=action.split("-")[1])
            if action == "sensitive-grant":
                s.grant_sensitive(account=me, rec=rec, acts=acts, to_username=d.get("username"), can_edit=d.get("can_edit"),
                                  can_review=d.get("can_review"), can_export=d.get("can_export"))
            elif action == "sensitive-revoke":
                s.revoke_sensitive(account=me, rec=rec, acts=acts, access_id=d.get("access_id"))
            else:
                s.move_sensitive(account=me, rec=rec, acts=acts, action=d.get("step") or "", note=d.get("note") or "")
        elif action == "handover":
            rel, acts = _rel(request, d.get("id"))
            recipient = _user(d.get("recipient"))
            if recipient is None:
                raise ValidationPlatformError("Choose a recipient.")
            s.designate_handover(account=me, rel=rel, acts=acts, recipient=recipient, parts=d.get("parts") or [], condition=d.get("condition") or "",
                                 instructions=d.get("instructions") or "", replacement=_user(d.get("replacement")),
                                 condition_detail=d.get("condition_detail") or "", effective_from=d.get("effective_from"),
                                 expires_on=d.get("expires_on"))
        elif action in ("handover-cancel", "handover-release"):
            h = HandoverDesignation.objects.filter(id=d.get("id"), relationship__family_group=fg).select_related(
                "relationship__owner_person", "recipient", "replacement").first() if s._uuid_ok(d.get("id")) else None
            if h is None:
                raise PermissionDeniedError("Not found.")
            if action == "handover-cancel":
                s.cancel_handover(account=me, h=h)
            else:
                s.release_handover(account=me, h=h, evidence=d.get("evidence"))
        elif action == "import":
            out = s.import_personal(account=me, fg=fg, text=d.get("csv") or "", apply=bool(d.get("apply")))
        else:
            raise ValidationPlatformError("Unknown action.")
        return Response(out)
