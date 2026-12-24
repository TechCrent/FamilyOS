"""D16 Stage 2 API."""

from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import stage2 as s
from .models_stage2 import (
    AssistanceRequest,
    FamilyProgramme,
    FundingOpportunity,
    GradingSystem,
    Mentorship,
)


class RecordsView(APIView):
    """Everything about one person's education the viewer may see."""

    def get(self, request, person_id):
        fg = resolve_family_group(request)
        person, _ = s.person_and_view(request.user, fg, person_id)
        return Response(s.records_for(account=request.user, fg=fg, person=person))


class FamilyView(APIView):
    """Family-level lists: options, grading systems, opportunities, programmes,
    resources, my mentorships and support requests."""

    def get(self, request):
        fg = resolve_family_group(request)
        me = request.user
        return Response({
            "options": {"grading_kinds": s.GRADING_KINDS, "course_status": s.COURSE_STATUS, "result_kinds": s.RESULT_KINDS,
                        "qualification_kinds": s.QUAL_KINDS, "qualification_status": s.QUAL_STATUS, "application_status": s.APP_STATUS,
                        "application_kinds": s.APP_KINDS, "funding_kinds": s.FUNDING_KINDS, "funding_status": s.FUNDING_STATUS,
                        "skill_categories": s.SKILL_CATEGORIES, "skill_levels": s.skill_levels(fg), "skill_basis": s.SKILL_BASIS,
                        "goal_categories": s.GOAL_CATEGORIES, "goal_status": s.GOAL_STATUS, "project_status": s.PROJECT_STATUS,
                        "achievement_kinds": s.ACHIEVEMENT_KINDS, "portfolios": s.PORTFOLIOS, "resource_kinds": s.RESOURCE_KINDS,
                        "programme_kinds": s.PROGRAMME_KINDS, "assistance_categories": s.ASSIST_CATEGORIES},
            "can": {"verify": s._perm(me, fg, s.PERM_VERIFY), "programmes": s._perm(me, fg, s.PERM_PROGRAMMES),
                    "coordinate": s._perm(me, fg, s.PERM_ASSIST), "administer": s._perm(me, fg, s.PERM_MANAGE_INSTITUTIONS)},
            "grading_systems": [{"id": str(g.id), "name": g.name, "kind": g.kind, "version": g.version, "bands": g.bands,
                                 "institution": g.institution.name if g.institution else None, "current": g.superseded_by_id is None}
                                for g in GradingSystem.objects.filter(family_group=fg).select_related("institution")],
            "opportunities": [s.opportunity_payload(o) for o in FundingOpportunity.objects.filter(family_group=fg).select_related("created_by")],
            "programmes": s.programmes_for(me, fg),
            "resources": s.resources_for(me, fg, request.query_params),
            "mentorships": s.my_mentorships(me, fg),
            "assistance": s.assistance_for(me, fg),
        })


def _one(model, oid, **f):
    obj = model.objects.filter(id=oid, **f).first() if s._uuid_ok(oid) else None
    if obj is None:
        raise PermissionDeniedError("Not found.")
    return obj


class ActionView(APIView):
    def post(self, request, action):
        fg = resolve_family_group(request)
        d, me = request.data, request.user
        out: object = {"ok": True}
        if action == "record":
            person, _ = s.person_and_view(me, fg, d.get("person_id"))
            obj = s.create_record(account=me, fg=fg, kind=d.get("kind"), person=person, data=d.get("data") or {})
            out = s.payload(d["kind"], obj, s.view_of(account=me, person=person, family_group=fg))
        elif action in ("record-update", "record-document", "record-verify"):
            obj, view = s.get_record(account=me, fg=fg, kind=d.get("kind"), rid=d.get("id"))
            if action == "record-update":
                s.update_record(account=me, fg=fg, kind=d["kind"], obj=obj, view=view, data=d.get("data") or {})
            elif action == "record-document":
                s.attach_document(account=me, fg=fg, kind=d["kind"], obj=obj, view=view, document_id=d.get("document_id"))
            else:
                s.verify_record(account=me, fg=fg, kind=d["kind"], obj=obj, note=d.get("note"))
            out = s.payload(d["kind"], obj, view)
        elif action == "result":
            course, view = s.get_record(account=me, fg=fg, kind="course", rid=d.get("course_id"))
            s.add_result(account=me, fg=fg, course=course, view=view, data=d)
            course.refresh_from_db()
            out = s.payload("course", course, view)
        elif action == "checklist":
            app, view = s.get_record(account=me, fg=fg, kind="application", rid=d.get("id"))
            s.checklist(account=me, fg=fg, app=app, view=view, item=d.get("item"), document_id=d.get("document_id"), done=d.get("done"),
                        index=d.get("index"))
        elif action == "milestone":
            kind = d.get("kind") if d.get("kind") in ("goal", "project") else "goal"
            obj, view = s.get_record(account=me, fg=fg, kind=kind, rid=d.get("id"))
            s.milestone(account=me, fg=fg, obj=obj, view=view, title=d.get("title"), due=d.get("due"), index=d.get("index"),
                        done=d.get("done"), make_task=bool(d.get("make_task")))
        elif action == "reflection":
            obj, view = s.get_record(account=me, fg=fg, kind="goal", rid=d.get("id"))
            s.reflect(account=me, obj=obj, view=view, text=d.get("text"))
        elif action == "import-results":
            person, _ = s.person_and_view(me, fg, d.get("person_id"))
            out = s.import_results(account=me, fg=fg, person=person, text=d.get("csv") or "", apply=bool(d.get("apply")))
        elif action == "grading-system":
            replaces = _one(GradingSystem, d["replaces"], family_group=fg) if d.get("replaces") else None
            g = s.create_grading_system(account=me, fg=fg, data=d, replaces=replaces)
            out = {"id": str(g.id), "version": g.version}
        elif action == "opportunity":
            out = s.opportunity_payload(s.create_opportunity(account=me, fg=fg, data=d))
        elif action == "opportunity-check":
            out = s.opportunity_payload(s.check_opportunity(account=me, fg=fg, opp=_one(FundingOpportunity, d.get("id"), family_group=fg), note=d.get("note")))
        elif action == "mentorship":
            out = s.mentorship_payload(me, s.propose_mentorship(account=me, fg=fg, data=d))
        elif action == "mentorship-respond":
            m = _one(Mentorship, d.get("id"), family_group=fg)
            out = s.mentorship_payload(me, s.respond_mentorship(account=me, m=m, action=d.get("response") or "", note=d.get("note") or ""))
        elif action == "mentorship-note":
            m = _one(Mentorship, d.get("id"), family_group=fg)
            s.add_mentorship_note(account=me, m=m, text=d.get("text"), private=bool(d.get("private")))
            out = s.mentorship_payload(me, m)
        elif action == "resource":
            r = s.create_resource(account=me, fg=fg, data=d)
            out = {"id": str(r.id)}
        elif action == "programme":
            out = s.programme_payload(me, s.create_programme(account=me, fg=fg, data=d))
        elif action == "programme-act":
            p = _one(FamilyProgramme, d.get("id"), family_group=fg)
            out = s.programme_payload(me, s.programme_act(account=me, p=p, action=d.get("step") or "", data=d))
        elif action == "assistance":
            person, _ = s.person_and_view(me, fg, d.get("person_id") or me.person_id)
            a = s.request_assistance(account=me, fg=fg, person=person, data=d)
            out = {"id": str(a.id)}
        elif action == "assistance-coordinate":
            a = _one(AssistanceRequest, d.get("id"), family_group=fg)
            if not s.assistance_access(me, a):
                raise PermissionDeniedError("Not found.")
            s.coordinate_assistance(account=me, a=a, data=d)
        else:
            raise ValidationPlatformError("Unknown action.")
        return Response(out)

