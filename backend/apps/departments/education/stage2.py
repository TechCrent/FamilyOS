"""D16 Stage 2 services.

Person-owned records (courses and results, qualifications, applications,
funding applications, skills, learning goals, research projects,
achievements) follow the Stage 1 privacy model: the person and their D16
delegates see and manage everything; others see only the sections the person
made family-visible or shared with them (§24). Family leaders get nothing
extra. Verification is by a d16.records.verify holder who is neither the
person nor whoever entered the record (rules 3, 7, 18).

Calculations never mix grading systems (rule 8, §25.1), and nothing here
ranks people.
"""

from __future__ import annotations

import csv
import datetime
import io
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.authz.record_visibility import can_view_record
from apps.platform.authz.services import has_active_membership, has_permission
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import Institution
from .models_stage2 import (
    Achievement,
    AdmissionApplication,
    AssistanceRequest,
    Course,
    FamilyProgramme,
    FundingApplication,
    FundingOpportunity,
    GradingSystem,
    LearningGoal,
    LearningResource,
    Mentorship,
    MentorshipNote,
    ProgrammeParticipant,
    Qualification,
    ResearchProject,
    Result,
    Skill,
)
from .services import PERM_MANAGE_INSTITUTIONS, PERM_VERIFY, view_of

PERM_PROGRAMMES = "d16.programmes.manage"
PERM_ASSIST = "d16.assistance.coordinate"

GRADING_KINDS = ["percentage", "letter", "points", "classification", "pass_fail", "competency"]
COURSE_STATUS = ["registered", "in_progress", "completed", "failed", "withdrawn"]
RESULT_KINDS = ["assignment", "exam", "continuous", "project", "practical", "research", "final"]
QUAL_KINDS = ["university_course", "online_course", "professional_certification", "technical", "vocational", "industry_credential",
              "short_course", "workshop", "language", "leadership", "other"]
QUAL_STATUS = ["registered", "in_progress", "completed", "awarded", "expired", "lapsed", "withdrawn"]
APP_STATUS = ["researching", "planned", "preparing", "awaiting_documents", "ready_to_submit", "submitted", "under_review",
              "interview_scheduled", "conditional_offer", "unconditional_offer", "waitlisted", "rejected", "accepted", "deferred",
              "withdrawn", "completed"]
APP_KINDS = ["school", "university", "training", "scholarship", "other"]
FUNDING_KINDS = ["scholarship", "bursary", "grant", "fellowship", "research_funding", "tuition_sponsorship", "allowance", "government",
                 "institutional", "private_sponsorship", "family_assistance", "international"]
FUNDING_STATUS = ["preparing", "submitted", "interview", "awarded", "rejected", "accepted", "declined", "renewal_due", "closed"]
SKILL_CATEGORIES = ["technical", "software", "engineering", "business", "finance", "communication", "leadership", "research", "creative",
                    "languages", "trades", "entrepreneurship", "interpersonal", "other"]
SKILL_BASIS = ["self", "peer", "professional", "verified"]
DEFAULT_LEVELS = ["beginner", "basic", "intermediate", "advanced", "expert"]
GOAL_CATEGORIES = ["academic", "qualification", "career", "technical", "language", "research", "personal", "leadership",
                   "financial_literacy", "entrepreneurship", "creative", "health"]
GOAL_STATUS = ["active", "paused", "achieved", "abandoned"]
PROJECT_STATUS = ["planning", "in_progress", "submitted", "completed", "published", "abandoned"]
ACHIEVEMENT_KINDS = ["award", "honour", "scholarship", "competition", "publication", "research", "certification", "project",
                     "recognition", "creative", "community", "leadership"]
PORTFOLIOS = ["academic", "professional", "public", "family"]
RESOURCE_KINDS = ["book", "textbook", "article", "paper", "video", "course", "tutorial", "documentation", "exercises", "lecture_notes",
                  "study_guide", "software", "website", "other"]
PROGRAMME_KINDS = ["learning_day", "technology", "financial_literacy", "leadership", "entrepreneurship", "career_guidance", "mentorship",
                   "language", "professional_skills", "intergenerational", "family_history", "other"]
ASSIST_CATEGORIES = ["tuition", "books", "exam_fees", "training", "internet_device", "transport", "accommodation", "equipment", "research"]

# Field specs: name -> kind. Kinds: text, long, date, decimal, bool, json, or a list of allowed values.
SPECS = {
    "course": (Course, "results", {"code": "text", "title": "text!", "period": "text", "credits": "decimal", "status": COURSE_STATUS,
                                   "enrolment_id": "fk", "grading_system_id": "fk", "final_grade": "text", "final_mark": "decimal"}),
    "qualification": (Qualification, "qualifications", {"kind": QUAL_KINDS, "title": "text!", "provider": "text", "awarding_body": "text",
                                                        "level": "text", "status": QUAL_STATUS, "started_on": "date", "completed_on": "date",
                                                        "credential_id": "text", "expires_on": "date", "continuing_requirements": "long"}),
    "application": (AdmissionApplication, "applications", {"institution_name": "text!", "programme_name": "text", "kind": APP_KINDS,
                                                           "status": APP_STATUS, "deadline": "date", "submitted_on": "date", "reference": "text",
                                                           "interview_on": "date", "offer_details": "long", "fee_reference": "text",
                                                           "notes": "long", "institution_id": "fk"}),
    "funding_application": (FundingApplication, "applications", {"opportunity_id": "fk!", "status": FUNDING_STATUS, "submitted_on": "date",
                                                                 "interview_on": "date", "decision_note": "long", "finance_reference": "text",
                                                                 "welfare_reference": "text", "renewal_due": "date"}),
    "skill": (Skill, "skills", {"name": "text!", "category": SKILL_CATEGORIES, "level": "level", "basis": SKILL_BASIS, "evidence": "long",
                                "last_practised": "date", "development_goal": "long"}),
    "goal": (LearningGoal, "goals", {"title": "text!", "category": GOAL_CATEGORIES, "objective": "long", "reason": "long",
                                     "current_level": "text", "target_level": "text", "target_date": "date", "assessment_method": "long",
                                     "status": GOAL_STATUS, "review_on": "date"}),
    "project": (ResearchProject, "projects", {"title": "text!", "question": "long", "objective": "long", "supervisor": "text",
                                              "participants": "long", "institution_name": "text", "area": "text", "publications": "long",
                                              "ethics_note": "long", "status": PROJECT_STATUS}),
    "achievement": (Achievement, "achievements", {"kind": ACHIEVEMENT_KINDS, "title": "text!", "issuer": "text", "achieved_on": "date",
                                                  "description": "long", "portfolios": "portfolios"}),
}
# Facts whose change sends a verified record back to "documented"/"self-reported".
KEY = {"course": {"title", "final_mark", "final_grade", "credits", "status"}, "qualification": {"title", "awarding_body", "status", "completed_on", "credential_id"},
       "achievement": {"title", "issuer", "achieved_on"}, "skill": {"level", "name"}, "application": {"status"}, "funding_application": {"status"},
       "goal": set(), "project": {"title", "status"}}


def _perm(account, fg, code):
    return has_permission(account=account, family_group=fg, permission_code=code)


def _uuid_ok(v) -> bool:
    import uuid

    try:
        uuid.UUID(str(v))
        return True
    except (ValueError, TypeError):
        return False


def _date(v, name):
    if v in (None, ""):
        return None
    if isinstance(v, datetime.date):
        return v
    try:
        return datetime.date.fromisoformat(str(v)[:10])
    except ValueError as exc:
        raise ValidationPlatformError(f"{name} must be a date (YYYY-MM-DD).") from exc


def _dec(v, name):
    if v in (None, ""):
        return None
    try:
        d = Decimal(str(v))
    except InvalidOperation as exc:
        raise ValidationPlatformError(f"{name} must be a number.") from exc
    if d < 0:
        raise ValidationPlatformError(f"{name} can't be negative.")
    return d


def _text(v, name, *, required=False, maximum=255, minimum=0):
    s = "" if v is None else str(v).strip()
    if required and not s:
        raise ValidationPlatformError(f"{name} is required.")
    if minimum and len(s) < minimum:
        raise ValidationPlatformError(f"{name} needs at least {minimum} characters.")
    if len(s) > maximum:
        raise ValidationPlatformError(f"{name} is too long.")
    return s


def _audit(fg, actor, action, summary, obj_type, obj_id):
    record_audit(department="D16", action=action, summary=summary, actor=actor, family_group=fg, object_type=obj_type, object_id=str(obj_id))


def _notify(recipient, fg, title, body="", preview="Education update"):
    from apps.platform.notifications.services import create_notification

    if recipient is not None:
        create_notification(recipient=recipient, department="D16", title=title, body=body, family_group=fg, locked_preview=preview)


def skill_levels(fg) -> list[str]:
    return ((fg.settings or {}).get("education") or {}).get("skill_levels") or DEFAULT_LEVELS


# --- generic person records -----------------------------------------------------------------------


def _label(f):
    return f.replace("_id", "").replace("_", " ").capitalize()


def _assign(kind, obj, data, *, account, fg, creating):
    _model, _section, spec = SPECS[kind]
    changed = set()
    for f, t in spec.items():
        required = isinstance(t, str) and t.endswith("!")
        t = t.rstrip("!") if isinstance(t, str) else t
        if f not in data:
            if creating and required:
                raise ValidationPlatformError(f"{_label(f)} is required.")
            continue
        v = data[f]
        if isinstance(t, list):
            if v not in t:
                raise ValidationPlatformError(f"{_label(f)} must be one of: {', '.join(x.replace('_', ' ') for x in t)}.")
        elif t == "text":
            v = _text(v, _label(f), required=required)
        elif t == "long":
            v = _text(v, _label(f), maximum=20000)
        elif t == "date":
            v = _date(v, _label(f))
        elif t == "decimal":
            v = _dec(v, _label(f))
        elif t == "level":
            if v not in skill_levels(fg):
                raise ValidationPlatformError(f"Level must be one of: {', '.join(skill_levels(fg))}.")
        elif t == "portfolios":
            v = [p for p in (v or []) if p in PORTFOLIOS]
        elif t == "fk":
            v = _fk(kind, f, v, account=account, fg=fg, person=obj.person)
            f = f[:-3]
            if required and v is None:
                raise ValidationPlatformError(f"{_label(f)} is required.")
        current = getattr(obj, f + "_id") if t == "fk" else getattr(obj, f)
        new = v.pk if t == "fk" and v is not None else v
        if current != new:
            setattr(obj, f, v)
            changed.add(f)
    return changed


def _fk(kind, f, v, *, account, fg, person):
    if v in (None, ""):
        return None
    if not _uuid_ok(v):
        raise ValidationPlatformError(f"{_label(f)} not found.")
    if f == "grading_system_id":
        g = GradingSystem.objects.filter(id=v, family_group=fg).first()
    elif f == "institution_id":
        g = Institution.objects.filter(id=v, family_group=fg).first()
    elif f == "opportunity_id":
        g = FundingOpportunity.objects.filter(id=v, family_group=fg).first()
    elif f == "enrolment_id":
        from .models import Enrolment

        g = Enrolment.objects.filter(id=v, family_group=fg, person=person).first()
    else:
        g = None
    if g is None:
        raise ValidationPlatformError(f"{_label(f)} not found.")
    return g


def _log(obj, account, action, detail=None):
    obj.history = [*obj.history, {"at": timezone.now().isoformat(), "by": account.username if account else "system", "action": action,
                                  **(detail or {})}]


def _check_rules(kind, obj):
    if kind == "qualification":
        if obj.status in ("completed", "awarded") and not obj.completed_on:
            raise ValidationPlatformError("A completed qualification needs its completion date.")
        if obj.expires_on and obj.completed_on and obj.expires_on < obj.completed_on:
            raise ValidationPlatformError("It can't expire before it was completed.")
    if kind == "course" and obj.status in ("completed", "failed") and obj.final_mark is None and not obj.final_grade and not obj.results.exists():
        raise ValidationPlatformError("Record a result or final grade before completing the course.")
    if kind == "application" and obj.status == "submitted" and not obj.submitted_on:
        obj.submitted_on = timezone.localdate()


def person_and_view(account, fg, person_id):
    from apps.platform.identity.models import Person

    person = Person.objects.filter(id=person_id).first() if _uuid_ok(person_id) else None
    if person is None:
        raise PermissionDeniedError("Not found.")
    view = view_of(account=account, person=person, family_group=fg)
    if not view.any:
        raise PermissionDeniedError("Not found.")
    return person, view


@transaction.atomic
def create_record(*, account, fg, kind, person, data) -> object:
    if kind not in SPECS:
        raise ValidationPlatformError("Unknown record type.")
    view = view_of(account=account, person=person, family_group=fg)
    if not view.edit:
        raise PermissionDeniedError("You can't add to this person's education records.")
    model = SPECS[kind][0]
    obj = model(person=person, family_group=fg, created_by=account, source=data.get("source") if data.get("source") in ("self", "imported") else "self")
    _assign(kind, obj, data, account=account, fg=fg, creating=True)
    if kind == "skill" and obj.basis == "verified":
        obj.basis = "self"  # "verified" is set by verification, not claimed
    if kind != "course":
        _check_rules(kind, obj)
    _log(obj, account, "created")
    obj.save()
    if kind == "course":
        _check_rules(kind, obj)
    _audit(fg, account, f"{kind}.created", f"{kind.replace('_', ' ')} recorded", kind, obj.id)
    return obj


def get_record(*, account, fg, kind, rid):
    if kind not in SPECS:
        raise ValidationPlatformError("Unknown record type.")
    model, section, _ = SPECS[kind]
    obj = model.objects.filter(id=rid, family_group=fg).select_related("person").first() if _uuid_ok(rid) else None
    if obj is None:
        raise PermissionDeniedError("Not found.")
    view = view_of(account=account, person=obj.person, family_group=fg)
    if not (view.full or section in view.sections):
        raise PermissionDeniedError("Not found.")
    return obj, view


@transaction.atomic
def update_record(*, account, fg, kind, obj, view, data) -> object:
    if not view.edit:
        raise PermissionDeniedError("You can't change this record.")
    changed = _assign(kind, obj, data, account=account, fg=fg, creating=False)
    _check_rules(kind, obj)
    if changed & KEY.get(kind, set()) and obj.verification == "verified":
        obj.verification, obj.verified_by, obj.verified_at = ("documented" if obj.document_id else "self_reported"), None, None
        changed.add("verification reset")
    if changed:
        _log(obj, account, "updated", {"fields": sorted(changed)})
    obj.save()
    if kind == "course":
        recalculate(obj)
    return obj


def attach_document(*, account, fg, kind, obj, view, document_id):
    if not view.edit:
        raise PermissionDeniedError("You can't change this record.")
    if not can_view_record(account=account, family_group=fg, object_type="Document", object_id=document_id):
        raise ValidationPlatformError("You can only attach a document you can see.")
    obj.document_id = document_id
    if obj.verification == "self_reported":
        obj.verification = "documented"
    _log(obj, account, "document_attached")
    obj.save()


def verify_record(*, account, fg, kind, obj, note) -> object:
    if not _perm(account, fg, PERM_VERIFY):
        raise PermissionDeniedError("Verifying education records needs a records verifier.")
    if obj.person_id == account.person_id or obj.created_by_id == account.id:
        raise PermissionDeniedError("Someone independent must verify this.")
    note = _text(note, "Basis for verification", required=True, minimum=10, maximum=2000)
    obj.verification, obj.verified_by, obj.verified_at, obj.verification_note = "verified", account, timezone.now(), note
    if kind == "skill":
        obj.basis = "verified"
    _log(obj, account, "verified", {"note": note})
    obj.save()
    _audit(fg, account, f"{kind}.verified", f"{kind} verified", kind, obj.id)
    return obj


def payload(kind, obj, view) -> dict:
    _model, _section, spec = SPECS[kind]
    data = {"id": str(obj.id), "kind": kind, "verification": obj.verification, "source": obj.source,
            "verified_by": obj.verified_by.username if obj.verified_by else None, "verification_note": obj.verification_note,
            "created_by": obj.created_by.username if obj.created_by else None, "has_document": bool(obj.document_id)}
    for f, t in spec.items():
        name = f[:-3] if isinstance(t, str) and t.startswith("fk") else f
        v = getattr(obj, name)
        if hasattr(v, "pk"):
            v = {"id": str(v.pk), "name": getattr(v, "name", None) or getattr(v, "programme_name", "") or str(v)}
        elif isinstance(v, Decimal):
            v = str(v)
        data[name] = v
    if view.full:
        data["history"] = obj.history
        if obj.document_id:
            data["document_id"] = str(obj.document_id)
        if kind in ("goal", "project"):
            data["milestones"] = obj.milestones
        if kind == "goal":
            data["reflections"] = obj.reflections
        if kind == "application":
            data["checklist"] = obj.checklist
    elif kind == "goal":
        data["milestones"] = [{"title": m.get("title"), "done": bool(m.get("done_on"))} for m in obj.milestones]
    if kind == "course":
        data["results"] = [{"id": str(r.id), "kind": r.kind, "title": r.title, "taken_on": r.taken_on, "score": str(r.score) if r.score is not None else None,
                            "max_score": str(r.max_score) if r.max_score is not None else None, "grade": r.grade,
                            "weight": str(r.weight) if r.weight is not None else None, "verification": r.verification, "source": r.source}
                           for r in obj.results.all()]
    if kind == "qualification":
        data["expired"] = bool(obj.expires_on and obj.expires_on < timezone.localdate())
        data["note"] = "A recorded certificate is not proof of authenticity." if obj.verification != "verified" else ""
    if kind == "goal" and obj.status == "achieved":
        data["note"] = "Achieving a goal isn't independently verified competence."
    return data


def records_for(*, account, fg, person) -> dict:
    view = view_of(account=account, person=person, family_group=fg)
    if not view.any:
        raise PermissionDeniedError("Not found.")
    out = {"can_edit": view.edit, "sections": sorted(view.sections) if not view.full else "all"}
    for kind, (model, section, _spec) in SPECS.items():
        if view.full or section in view.sections:
            qs = model.objects.filter(person=person, family_group=fg, archived=False)
            if kind == "achievement" and not view.full:
                qs = qs.exclude(portfolios=[])  # only items the person put in a portfolio show to others
            out[kind] = [payload(kind, o, view) for o in qs.select_related("verified_by", "created_by")]
    if view.full or "results" in view.sections:
        out["calculations"] = calculations(person, fg)
    if view.full:
        out["mentorships"] = [mentorship_payload(account, m) for m in Mentorship.objects.filter(family_group=fg, mentee=person)
                              if mentorship_access(account, m)]
    return out


# --- results and calculations ---------------------------------------------------------------------


def add_result(*, account, fg, course, view, data) -> Result:
    if not view.edit:
        raise PermissionDeniedError("You can't change this record.")
    if data.get("kind") not in RESULT_KINDS:
        raise ValidationPlatformError("Unknown kind of assessment.")
    score, mx = _dec(data.get("score"), "Score"), _dec(data.get("max_score"), "Out of")
    if score is not None and mx is not None and score > mx:
        raise ValidationPlatformError("The score is more than the maximum.")
    weight = _dec(data.get("weight"), "Weight")
    if weight is not None and weight > 100:
        raise ValidationPlatformError("A weight is a percentage up to 100.")
    if score is None and not (data.get("grade") or "").strip():
        raise ValidationPlatformError("Give a score or a grade.")
    r = Result.objects.create(person=course.person, family_group=fg, created_by=account, course=course, kind=data["kind"],
                              title=_text(data.get("title"), "Title", required=True), taken_on=_date(data.get("taken_on"), "Date"),
                              score=score, max_score=mx, grade=_text(data.get("grade"), "Grade", maximum=32), weight=weight,
                              source=data.get("source") if data.get("source") in ("self", "imported") else "self")
    recalculate(course)
    return r


def _band(gs: GradingSystem, mark: Decimal | None, label: str = ""):
    for b in gs.bands or []:
        if label and str(b.get("label", "")).lower() == label.lower():
            return b
        if mark is not None and b.get("min") is not None and Decimal(str(b["min"])) <= mark <= Decimal(str(b.get("max", 10**6))):
            return b
    return None


def recalculate(course: Course):
    """Final mark = weighted average of percentage scores (weights used only if
    every result has one); the grade comes from the course's own grading system."""
    scored = [r for r in course.results.all() if r.score is not None and r.max_score]
    if scored and course.status not in ("withdrawn",):
        pct = [(r.score / r.max_score * 100, r.weight) for r in scored]
        if all(w is not None for _, w in pct) and sum(w for _, w in pct) > 0:
            mark = sum(p * w for p, w in pct) / sum(w for _, w in pct)
        else:
            mark = sum(p for p, _ in pct) / len(pct)
        course.final_mark = mark.quantize(Decimal("0.01"))
        if course.grading_system:
            b = _band(course.grading_system, course.final_mark)
            course.final_grade = b["label"] if b else course.final_grade
        course.save(update_fields=["final_mark", "final_grade", "updated_at"])


def calculations(person, fg) -> list:
    """Per grading system: per-period and cumulative averages, GPA where the
    scale has points, and credits earned. Never combined across scales."""
    out = []
    courses = list(Course.objects.filter(person=person, family_group=fg, archived=False).select_related("grading_system"))
    groups: dict = {}
    for c in courses:
        groups.setdefault(c.grading_system_id, []).append(c)
    for cs in groups.values():
        gs = cs[0].grading_system
        periods: dict = {}
        total_pts, total_cr, earned, marks = Decimal(0), Decimal(0), Decimal(0), []
        unverified = False
        for c in cs:
            if c.status not in ("completed", "failed"):
                continue
            unverified = unverified or c.verification != "verified"
            band = _band(gs, c.final_mark, c.final_grade) if gs else None
            cr = c.credits or Decimal(1)
            p = periods.setdefault(c.period or "-", {"marks": [], "pts": Decimal(0), "cr": Decimal(0)})
            if c.final_mark is not None:
                p["marks"].append(c.final_mark)
                marks.append(c.final_mark)
            if band and band.get("points") is not None:
                pts = Decimal(str(band["points"]))
                p["pts"] += pts * cr
                p["cr"] += cr
                total_pts += pts * cr
                total_cr += cr
            passed = band.get("pass", True) if band else c.status == "completed"
            if passed and c.status == "completed":
                earned += c.credits or 0
        out.append({
            "grading_system": gs.name if gs else "No grading system",
            "grading_version": gs.version if gs else None,
            "periods": [{"period": k, "average": str((sum(v["marks"]) / len(v["marks"])).quantize(Decimal("0.01"))) if v["marks"] else None,
                         "gpa": str((v["pts"] / v["cr"]).quantize(Decimal("0.01"))) if v["cr"] else None} for k, v in sorted(periods.items())],
            "cumulative_average": str((sum(marks) / len(marks)).quantize(Decimal("0.01"))) if marks else None,
            "cumulative_gpa": str((total_pts / total_cr).quantize(Decimal("0.01"))) if total_cr else None,
            "credits_earned": str(earned),
            "includes_unverified": unverified,
            "note": "Calculated with this grading system only; other systems are not comparable.",
        })
    return out


def create_grading_system(*, account, fg, data, replaces=None) -> GradingSystem:
    if not (_perm(account, fg, PERM_MANAGE_INSTITUTIONS) or has_active_membership(person=account.person, family_group=fg)):
        raise PermissionDeniedError("Not allowed.")
    if replaces is not None and not _perm(account, fg, PERM_MANAGE_INSTITUTIONS) and replaces.created_by_id != account.id:
        raise PermissionDeniedError("Only its author or an education administrator can revise a grading system.")
    kind = data.get("kind")
    if kind not in GRADING_KINDS:
        raise ValidationPlatformError("Unknown kind of grading system.")
    bands = []
    for b in data.get("bands") or []:
        label = _text(b.get("label"), "Band label", required=True, maximum=32)
        lo, hi = _dec(b.get("min"), "From"), _dec(b.get("max"), "To")
        if lo is not None and hi is not None and lo > hi:
            raise ValidationPlatformError(f"Band {label}: 'from' is above 'to'.")
        pts = _dec(b.get("points"), "Points")
        bands.append({"label": label, "min": str(lo) if lo is not None else None, "max": str(hi) if hi is not None else None,
                      "points": str(pts) if pts is not None else None, "pass": bool(b.get("pass", True))})
    if kind != "competency" and not bands:
        raise ValidationPlatformError("Describe the grade bands.")
    inst = Institution.objects.filter(id=data.get("institution_id"), family_group=fg).first() if _uuid_ok(data.get("institution_id")) else None
    gs = GradingSystem.objects.create(family_group=fg, institution=inst or (replaces.institution if replaces else None),
                                      name=_text(data.get("name") or (replaces.name if replaces else ""), "Name", required=True), kind=kind,
                                      bands=bands, max_points=_dec(data.get("max_points"), "Maximum points"),
                                      applies_from=_text(data.get("applies_from"), "Applies from", maximum=64),
                                      version=(replaces.version + 1) if replaces else 1, created_by=account)
    if replaces:
        replaces.superseded_by = gs
        replaces.save(update_fields=["superseded_by", "updated_at"])
    return gs


def import_results(*, account, fg, person, text, apply=False) -> dict:
    """CSV: course, period, credits, assessment, score, max_score, weight, grade.
    Imported results are marked imported and never verified (§27)."""
    view = view_of(account=account, person=person, family_group=fg)
    if not view.edit:
        raise PermissionDeniedError("You can't add to this person's records.")
    reader = csv.DictReader(io.StringIO(text))
    if "course" not in {(f or "").strip().lower() for f in reader.fieldnames or []}:
        raise ValidationPlatformError("The CSV needs a course column.")
    ok, errors = [], []
    for n, raw in enumerate(reader, start=2):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
        try:
            for f in ("score", "max_score", "weight", "credits"):
                _dec(row.get(f), f)
            if not row.get("course"):
                raise ValidationPlatformError("no course")
            if not row.get("score") and not row.get("grade"):
                raise ValidationPlatformError("no score or grade")
            if row.get("score") and row.get("max_score") and Decimal(row["score"]) > Decimal(row["max_score"]):
                raise ValidationPlatformError("score above maximum")
        except (ValidationPlatformError, InvalidOperation) as exc:
            errors.append(f"Row {n}: {getattr(exc, 'message', str(exc))}")
            continue
        ok.append(row)
    created = 0
    if apply:
        with transaction.atomic():
            for row in ok:
                course = Course.objects.filter(person=person, family_group=fg, title=row["course"], period=row.get("period", "")).first()
                if course is None:
                    course = Course.objects.create(person=person, family_group=fg, created_by=account, title=row["course"][:255],
                                                   period=row.get("period", "")[:64], credits=_dec(row.get("credits"), "credits"),
                                                   source="imported", status="in_progress")
                Result.objects.create(person=person, family_group=fg, created_by=account, course=course, kind="exam",
                                      title=(row.get("assessment") or "Imported result")[:255], score=_dec(row.get("score"), "score"),
                                      max_score=_dec(row.get("max_score"), "max"), weight=_dec(row.get("weight"), "weight"),
                                      grade=row.get("grade", "")[:32], source="imported")
                recalculate(course)
                created += 1
    return {"valid_rows": len(ok), "errors": errors, "created": created}


# --- application checklists, goals, projects ------------------------------------------------------


def checklist(*, account, fg, app, view, item=None, document_id=None, done=None, index=None) -> AdmissionApplication:
    if not view.edit:
        raise PermissionDeniedError("You can't change this record.")
    items = list(app.checklist)
    if index is None:
        items.append({"item": _text(item, "Item", required=True), "document_id": None, "done": False})
    else:
        try:
            entry = items[int(index)]
        except (ValueError, IndexError) as exc:
            raise ValidationPlatformError("No such checklist item.") from exc
        if document_id:
            if not can_view_record(account=account, family_group=fg, object_type="Document", object_id=document_id):
                raise ValidationPlatformError("You can only attach a document you can see.")
            entry["document_id"] = str(document_id)
        if done is not None:
            entry["done"] = bool(done)
    app.checklist = items
    if app.status in ("preparing", "awaiting_documents") and items and all(i["done"] for i in items):
        app.status = "ready_to_submit"
    app.save()
    return app


def milestone(*, account, fg, obj, view, title=None, due=None, index=None, done=None, make_task=False):
    if not view.edit:
        raise PermissionDeniedError("You can't change this record.")
    ms = list(obj.milestones)
    if index is None:
        m = {"title": _text(title, "Milestone", required=True), "due": str(_date(due, "Due") or ""), "done_on": None, "task_id": None}
        if make_task:
            from apps.departments.tasks.services import create_task

            task = create_task(account=account, family_group=fg, title=f"{m['title']} ({obj.title})"[:255], owner_person=obj.person,
                               assignee=account if obj.person_id == account.person_id else getattr(obj.person, "account", None) or account,
                               due_date=_date(due, "Due"), originating_department="D16", source_object_type=type(obj).__name__,
                               source_object_id=str(obj.id))
            m["task_id"] = str(task.id)
        ms.append(m)
    else:
        try:
            m = ms[int(index)]
        except (ValueError, IndexError) as exc:
            raise ValidationPlatformError("No such milestone.") from exc
        m["done_on"] = str(timezone.localdate()) if done else None
    obj.milestones = ms
    obj.save(update_fields=["milestones", "updated_at"])
    return obj


def reflect(*, account, obj, view, text):
    if not view.edit:
        raise PermissionDeniedError("You can't change this record.")
    obj.reflections = [*obj.reflections, {"on": str(timezone.localdate()), "text": _text(text, "Reflection", required=True, maximum=5000)}]
    obj.save(update_fields=["reflections", "updated_at"])


# --- funding opportunities ------------------------------------------------------------------------


def create_opportunity(*, account, fg, data, imported=False) -> FundingOpportunity:
    if not has_active_membership(person=account.person, family_group=fg):
        raise PermissionDeniedError("Not a member.")
    if data.get("kind") not in FUNDING_KINDS:
        raise ValidationPlatformError("Unknown funding type.")
    return FundingOpportunity.objects.create(
        family_group=fg, name=_text(data.get("name"), "Name", required=True), sponsor=_text(data.get("sponsor"), "Sponsor"),
        kind=data["kind"], country=_text(data.get("country"), "Country", maximum=64), eligibility=_text(data.get("eligibility"), "Eligibility", maximum=5000),
        coverage=_text(data.get("coverage"), "Coverage", maximum=2000), deadline=_date(data.get("deadline"), "Deadline"),
        source_url=_text(data.get("source_url"), "Source", maximum=500), imported=imported, created_by=account)


def check_opportunity(*, account, fg, opp, note) -> FundingOpportunity:
    if not _perm(account, fg, PERM_VERIFY):
        raise PermissionDeniedError("Checking opportunities needs a records verifier.")
    if opp.created_by_id == account.id:
        raise PermissionDeniedError("Someone other than whoever added it must check it.")
    _text(note, "What you checked", required=True, minimum=10)
    opp.verification, opp.last_checked_on = "verified", timezone.localdate()
    opp.save(update_fields=["verification", "last_checked_on", "updated_at"])
    return opp


def opportunity_payload(o) -> dict:
    return {"id": str(o.id), "name": o.name, "sponsor": o.sponsor, "kind": o.kind, "country": o.country, "eligibility": o.eligibility,
            "coverage": o.coverage, "deadline": o.deadline, "source_url": o.source_url, "verification": o.verification,
            "last_checked_on": o.last_checked_on, "imported": o.imported, "added_by": o.created_by.username if o.created_by else None,
            "open": not o.deadline or o.deadline >= timezone.localdate()}


# --- mentorship -----------------------------------------------------------------------------------


def _is_minor(person) -> bool:
    from apps.platform.authz.authority import is_minor

    return is_minor(person)


def mentorship_access(account, m: Mentorship) -> set:
    acts = set()
    if m.mentor_account_id == account.id:
        acts |= {"view", "mentor"}
    if m.mentee_id == account.person_id:
        acts |= {"view", "mentee"}
    elif view_of(account=account, person=m.mentee, family_group=m.family_group).edit:
        acts |= {"view", "guardian"}
    return acts


def propose_mentorship(*, account, fg, data) -> Mentorship:
    from apps.platform.identity.models import Person, UserAccount

    mentee = Person.objects.filter(id=data.get("mentee_id")).first() if _uuid_ok(data.get("mentee_id")) else account.person
    mentor = UserAccount.objects.filter(username=data.get("mentor_username") or "").first() if data.get("mentor_username") else None
    if data.get("mentor_username") and mentor is None:
        raise ValidationPlatformError("No one has that username. Check it, or give the mentor's name instead.")  
    if mentor is None and not (data.get("mentor_name") or "").strip():
        raise ValidationPlatformError("Name the mentor.")
    if mentor is not None and mentor.person_id == mentee.id:
        raise ValidationPlatformError("Someone can't mentor themselves.")
    if mentor is not None and not has_active_membership(person=mentor.person, family_group=fg):
        raise ValidationPlatformError("A mentor with an account must be a family member; otherwise give their name.")
    is_mentee_side = mentee.id == account.person_id or view_of(account=account, person=mentee, family_group=fg).edit
    if not is_mentee_side and (mentor is None or mentor.id != account.id):
        raise PermissionDeniedError("Only the mentee (or someone authorised for them) or the mentor can propose this.")
    if not has_active_membership(person=mentee, family_group=fg):
        raise ValidationPlatformError("The mentee must be a family member.")
    m = Mentorship.objects.create(family_group=fg, mentee=mentee, mentor_account=mentor, mentor_name=_text(data.get("mentor_name"), "Mentor"),
                                  purpose=_text(data.get("purpose"), "Purpose", required=True, maximum=2000), goals=_text(data.get("goals"), "Goals", maximum=5000),
                                  scope=_text(data.get("scope"), "Scope", maximum=2000), frequency=_text(data.get("frequency"), "Frequency", maximum=64),
                                  expectations=_text(data.get("expectations"), "Expectations", maximum=5000), starts_on=_date(data.get("starts_on"), "Start"),
                                  review_on=_date(data.get("review_on"), "Review"), proposed_by=account)
    now = timezone.now()
    if mentor is not None and mentor.id == account.id:
        m.mentor_agreed_at = now
    if mentee.id == account.person_id and not _is_minor(mentee):
        m.mentee_agreed_at = now
    if _is_minor(mentee) and mentee.id != account.person_id and is_mentee_side:
        m.guardian_consent_by = account
    _activate_if_agreed(m)
    m.save()
    other = mentor if (mentor and mentor.id != account.id) else getattr(mentee, "account", None)
    if other and other.id != account.id:
        _notify(other, fg, "A mentoring arrangement was proposed", "Open Education to accept or decline.", preview="Mentoring")
    return m


def _activate_if_agreed(m: Mentorship):
    mentor_ok = m.mentor_agreed_at is not None or m.mentor_account_id is None  # external mentors agree outside the platform
    mentee_ok = m.mentee_agreed_at is not None
    guardian_ok = not _is_minor(m.mentee) or m.guardian_consent_by_id is not None
    if m.status == "proposed" and mentor_ok and mentee_ok and guardian_ok:
        m.status = "active"


def respond_mentorship(*, account, m, action, note="") -> Mentorship:
    acts = mentorship_access(account, m)
    if not acts:
        raise PermissionDeniedError("Not found.")
    now = timezone.now()
    if action == "accept":
        if m.status != "proposed":
            raise ValidationPlatformError("Nothing to accept.")
        if "mentor" in acts:
            m.mentor_agreed_at = now
        if "mentee" in acts:
            m.mentee_agreed_at = now
        if "guardian" in acts:
            m.guardian_consent_by = account
        if not ({"mentor", "mentee", "guardian"} & acts):
            raise PermissionDeniedError("Not yours to accept.")
        _activate_if_agreed(m)
    elif action == "decline":
        if m.status != "proposed":
            raise ValidationPlatformError("Nothing to decline.")
        m.status, m.end_note = "declined", _text(note, "Note", maximum=2000)
    elif action in ("complete", "end"):
        if m.status != "active":
            raise ValidationPlatformError("Only an active arrangement can end.")
        m.status = "completed" if action == "complete" else "ended"
        m.end_note = _text(note, "Note", maximum=2000)
    else:
        raise ValidationPlatformError("Unknown action.")
    m.save()
    return m


def add_mentorship_note(*, account, m, text, private=False) -> MentorshipNote:
    if not ({"mentor", "mentee"} & mentorship_access(account, m)):
        raise PermissionDeniedError("Only the mentor and mentee keep notes.")
    if m.status != "active":
        raise ValidationPlatformError("Notes are kept while the arrangement is active.")
    return MentorshipNote.objects.create(mentorship=m, author=account, text=_text(text, "Note", required=True, maximum=10000), private_to_author=bool(private))


def mentorship_payload(account, m) -> dict:
    acts = mentorship_access(account, m)
    data = {"id": str(m.id), "mentee": m.mentee.display_name, "mentor": m.mentor_account.username if m.mentor_account else m.mentor_name,
            "purpose": m.purpose, "goals": m.goals, "frequency": m.frequency, "status": m.status, "review_on": m.review_on,
            # Only a proposal waits for anyone: a declined or ended one no longer does.
            "awaiting": [x for x, ok in (("mentor", m.mentor_agreed_at or not m.mentor_account_id), ("mentee", m.mentee_agreed_at),
                                         ("guardian", not _is_minor(m.mentee) or m.guardian_consent_by_id)) if not ok]
            if m.status == "proposed" else [],
            "my_role": sorted(acts)}
    # Guardians see the arrangement, not the conversation (§15.2).
    if {"mentor", "mentee"} & acts:
        data["notes"] = [{"by": n.author.username if n.author else None, "at": n.created_at, "text": n.text, "private": n.private_to_author}
                         for n in m.notes.select_related("author") if not n.private_to_author or n.author_id == account.id]
    return data


def my_mentorships(account, fg) -> list:
    qs = Mentorship.objects.filter(family_group=fg).filter(Q(mentor_account=account) | Q(mentee=account.person) | Q(proposed_by=account))
    return [mentorship_payload(account, m) for m in qs.select_related("mentee", "mentor_account") if mentorship_access(account, m)]


# --- learning resources ---------------------------------------------------------------------------


def create_resource(*, account, fg, data) -> LearningResource:
    if not has_active_membership(person=account.person, family_group=fg):
        raise PermissionDeniedError("Not a member.")
    if data.get("kind") not in RESOURCE_KINDS:
        raise ValidationPlatformError("Unknown resource type.")
    doc = data.get("document_id") or None
    if doc and not can_view_record(account=account, family_group=fg, object_type="Document", object_id=doc):
        raise ValidationPlatformError("You can only link a document you can see.")
    shared = bool(data.get("shared_with_family"))
    if shared and doc and not data.get("licence"):
        raise ValidationPlatformError("Say what licence lets the family use this file before sharing it.")
    return LearningResource.objects.create(
        family_group=fg, owner=account, shared_with_family=shared, collection=_text(data.get("collection"), "Collection", maximum=128),
        title=_text(data.get("title"), "Title", required=True), author=_text(data.get("author"), "Author"), provider=_text(data.get("provider"), "Provider"),
        kind=data["kind"], subject=_text(data.get("subject"), "Subject", maximum=128), url=_text(data.get("url"), "Link", maximum=500),
        language=_text(data.get("language"), "Language", maximum=32), cost=_text(data.get("cost"), "Cost", maximum=64),
        licence=_text(data.get("licence"), "Licence", maximum=128), document_id=doc, notes=_text(data.get("notes"), "Notes", maximum=5000))


def resources_for(account, fg, params) -> list:
    qs = LearningResource.objects.filter(family_group=fg).filter(Q(owner=account) | Q(shared_with_family=True))
    if params.get("q"):
        qs = qs.filter(Q(title__icontains=params["q"]) | Q(subject__icontains=params["q"]) | Q(author__icontains=params["q"]))
    if params.get("collection"):
        qs = qs.filter(collection=params["collection"])
    return [{"id": str(r.id), "title": r.title, "author": r.author, "provider": r.provider, "kind": r.kind, "subject": r.subject, "url": r.url,
             "language": r.language, "cost": r.cost, "licence": r.licence, "collection": r.collection, "shared": r.shared_with_family,
             "mine": r.owner_id == account.id, "has_file": bool(r.document_id),
             "file_available": bool(r.document_id) and can_view_record(account=account, family_group=fg, object_type="Document", object_id=r.document_id)}
            for r in qs[:300]]


# --- family programmes ----------------------------------------------------------------------------


def _programme_visible(account, p: FamilyProgramme) -> bool:
    if not has_active_membership(person=account.person, family_group=p.family_group):
        return False
    if p.branch_id is None:
        return True
    from apps.departments.families.models import FamilyMembership

    return (FamilyMembership.objects.filter(family_group=p.family_group, person=account.person, branch_id=p.branch_id).exists()
            or p.organisers.filter(id=account.id).exists() or _perm(account, p.family_group, PERM_PROGRAMMES))


def _organiser(account, p) -> bool:
    return p.organisers.filter(id=account.id).exists() or _perm(account, p.family_group, PERM_PROGRAMMES)


def create_programme(*, account, fg, data) -> FamilyProgramme:
    if not _perm(account, fg, PERM_PROGRAMMES):
        raise PermissionDeniedError("Family learning programmes are set up by programme managers.")
    if data.get("kind") not in PROGRAMME_KINDS:
        raise ValidationPlatformError("Unknown programme type.")
    from apps.departments.families.models import FamilyBranch

    branch = FamilyBranch.objects.filter(id=data.get("branch_id"), family_group=fg).first() if _uuid_ok(data.get("branch_id")) else None
    p = FamilyProgramme.objects.create(family_group=fg, branch=branch, title=_text(data.get("title"), "Title", required=True), kind=data["kind"],
                                       description=_text(data.get("description"), "Description", maximum=5000),
                                       agenda=_text(data.get("agenda"), "Agenda", maximum=10000), instructors=_text(data.get("instructors"), "Instructors"),
                                       certificate_on_completion=bool(data.get("certificate_on_completion")))
    p.organisers.add(account)
    return p


def programme_act(*, account, p, action, data) -> FamilyProgramme:
    import uuid

    if not _programme_visible(account, p):
        raise PermissionDeniedError("Not found.")
    if action == "join":
        if p.status not in ("open", "running"):
            raise ValidationPlatformError("This programme isn't taking participants.")
        part, _ = ProgrammeParticipant.objects.get_or_create(programme=p, person=account.person)
        part.withdrawn = False
        part.save()
    elif action == "leave":
        ProgrammeParticipant.objects.filter(programme=p, person=account.person).update(withdrawn=True)
    elif action == "feedback":
        part = ProgrammeParticipant.objects.filter(programme=p, person=account.person).first()
        if part is None:
            raise ValidationPlatformError("Only participants give feedback.")
        part.feedback = _text(data.get("text"), "Feedback", required=True, maximum=5000)
        part.save()
    else:
        if not _organiser(account, p):
            raise PermissionDeniedError("Only organisers can do that.")
        if action == "session":
            p.sessions = [*p.sessions, {"id": uuid.uuid4().hex[:8], "title": _text(data.get("title"), "Session", required=True),
                                        "on": str(_date(data.get("on"), "Date") or "")}]
        elif action == "attendance":
            part = p.participants.filter(id=data.get("participant_id")).first() if _uuid_ok(data.get("participant_id")) else None
            sid = data.get("session_id")
            if part is None or sid not in {s["id"] for s in p.sessions}:
                raise ValidationPlatformError("Unknown participant or session.")
            part.attended = sorted({*part.attended, sid})
            part.save()
        elif action == "complete":
            part = p.participants.filter(id=data.get("participant_id")).first() if _uuid_ok(data.get("participant_id")) else None
            if part is None:
                raise ValidationPlatformError("Unknown participant.")
            part.completed = True
            if p.certificate_on_completion:
                part.certificate_issued_on = timezone.localdate()
                Achievement.objects.create(person=part.person, family_group=p.family_group, created_by=account, kind="certification",
                                           title=f"Completed: {p.title}", issuer="Family learning programme", achieved_on=timezone.localdate(),
                                           source="institution", verification="documented")
            part.save()
        elif action == "status":
            if data.get("status") not in ("open", "running", "finished", "cancelled"):
                raise ValidationPlatformError("Unknown status.")
            p.status = data["status"]
            p.outcomes = _text(data.get("outcomes"), "Outcomes", maximum=5000) or p.outcomes
        elif action == "organiser":
            from apps.platform.identity.models import UserAccount

            u = UserAccount.objects.filter(username=data.get("username") or "").first()
            if u is None or not has_active_membership(person=u.person, family_group=p.family_group):
                raise ValidationPlatformError("Choose a family member.")
            p.organisers.add(u)
        else:
            raise ValidationPlatformError("Unknown action.")
    p.save()
    return p


def programme_payload(account, p) -> dict:
    org = _organiser(account, p)
    mine = p.participants.filter(person=account.person, withdrawn=False).first()
    data = {"id": str(p.id), "title": p.title, "kind": p.kind, "description": p.description, "agenda": p.agenda, "instructors": p.instructors,
            "branch": p.branch.name if p.branch else None, "status": p.status, "sessions": p.sessions,
            "organisers": [u.username for u in p.organisers.all()], "is_organiser": org,
            "participant_count": p.participants.filter(withdrawn=False).count(),
            "me": None if mine is None else {"attended": mine.attended, "completed": mine.completed,
                                             "certificate_issued_on": mine.certificate_issued_on, "feedback": mine.feedback}}
    if org:
        data["participants"] = [{"id": str(x.id), "name": x.person.display_name, "attended": x.attended, "completed": x.completed,
                                 "feedback": x.feedback} for x in p.participants.filter(withdrawn=False).select_related("person")]
    return data


def programmes_for(account, fg) -> list:
    return [programme_payload(account, p) for p in FamilyProgramme.objects.filter(family_group=fg).prefetch_related("organisers")
            if _programme_visible(account, p)]


# --- educational assistance -----------------------------------------------------------------------


def assistance_access(account, a) -> set:
    acts = set()
    if a.person_id == account.person_id or a.requested_by_id == account.id:
        acts.add("view")
    if view_of(account=account, person=a.person, family_group=a.family_group).edit:
        acts.add("view")
    if _perm(account, a.family_group, PERM_ASSIST) and a.person_id != account.person_id:
        acts |= {"view", "coordinate"}
    return acts


def request_assistance(*, account, fg, person, data) -> AssistanceRequest:
    if not view_of(account=account, person=person, family_group=fg).edit:
        raise PermissionDeniedError("You can only ask for support for yourself or someone you're authorised for.")
    if data.get("category") not in ASSIST_CATEGORIES:
        raise ValidationPlatformError("Unknown kind of support.")
    a = AssistanceRequest.objects.create(family_group=fg, person=person, category=data["category"],
                                         description=_text(data.get("description"), "What's needed", required=True, minimum=10, maximum=5000),
                                         estimated_cost=_text(data.get("estimated_cost"), "Estimated cost", maximum=64),
                                         needed_by=_date(data.get("needed_by"), "Needed by"), requested_by=account,
                                         history=[{"at": timezone.now().isoformat(), "by": account.username, "action": "requested"}])
    from apps.platform.authz.models import DirectPermissionGrant, RoleAssignment

    for acc in {ra.account for ra in RoleAssignment.objects.filter(family_group=fg, is_archived=False, role__permissions__code=PERM_ASSIST)} | {
            g.account for g in DirectPermissionGrant.objects.filter(family_group=fg, is_archived=False, permission__code=PERM_ASSIST)}:
        if acc.person_id != person.id and _perm(acc, fg, PERM_ASSIST):
            _notify(acc, fg, "An educational support request is waiting", preview="Education support")
    return a


def coordinate_assistance(*, account, a, data) -> AssistanceRequest:
    if "coordinate" not in assistance_access(account, a):
        raise PermissionDeniedError("Only an assistance coordinator can do that.")
    status = data.get("status")
    if status not in ("under_review", "arranged", "declined", "closed"):
        raise ValidationPlatformError("Unknown status.")
    if status == "arranged" and not (data.get("finance_reference") or data.get("welfare_reference") or data.get("arrangement")):
        raise ValidationPlatformError("Say how it's arranged (a finance or welfare reference, or a description).")
    if status == "declined":
        _text(data.get("arrangement"), "Reason", required=True, minimum=5)
    a.status, a.coordinator = status, account
    for f in ("arrangement", "finance_reference", "welfare_reference"):
        if f in data:
            setattr(a, f, _text(data[f], f, maximum=5000 if f == "arrangement" else 128))
    a.history = [*a.history, {"at": timezone.now().isoformat(), "by": account.username, "action": status}]
    a.save()
    who = getattr(a.person, "account", None) or a.requested_by
    _notify(who, a.family_group, f"Your educational support request: {status.replace('_', ' ')}", preview="Education support")
    return a


def assistance_for(account, fg) -> list:
    qs = AssistanceRequest.objects.filter(family_group=fg).select_related("person", "requested_by", "coordinator")
    return [{"id": str(a.id), "person": a.person.display_name, "category": a.category, "description": a.description,
             "estimated_cost": a.estimated_cost, "needed_by": a.needed_by, "status": a.status, "arrangement": a.arrangement,
             "finance_reference": a.finance_reference, "welfare_reference": a.welfare_reference,
             "can_coordinate": "coordinate" in assistance_access(account, a), "history": a.history}
            for a in qs if assistance_access(account, a)]


# --- reminders ------------------------------------------------------------------------------------


def education_daily(today=None) -> dict:
    today = today or timezone.localdate()
    c = {"renewals": 0, "deadlines": 0, "expired": 0}
    for q in Qualification.objects.filter(status__in=["completed", "awarded"], expires_on__lt=today, archived=False):
        q.status = "expired"
        _log(q, None, "expired")
        q.save()
        c["expired"] += 1
    for q in Qualification.objects.filter(status__in=["completed", "awarded"], expires_on__gte=today, expires_on__lte=today + datetime.timedelta(days=60),
                                          renewal_warned_on__isnull=True, archived=False).select_related("person"):
        _notify(getattr(q.person, "account", None), q.family_group, "A qualification needs renewing soon", f"{q.title}: {q.expires_on}")
        q.renewal_warned_on = today
        q.save(update_fields=["renewal_warned_on", "updated_at"])
        c["renewals"] += 1
    for a in AdmissionApplication.objects.filter(deadline__gte=today, deadline__lte=today + datetime.timedelta(days=7), deadline_warned_on__isnull=True,
                                                 status__in=["researching", "planned", "preparing", "awaiting_documents", "ready_to_submit"],
                                                 archived=False).select_related("person"):
        _notify(getattr(a.person, "account", None), a.family_group, "An application deadline is close", f"{a.institution_name}: {a.deadline}")
        a.deadline_warned_on = today
        a.save(update_fields=["deadline_warned_on", "updated_at"])
        c["deadlines"] += 1
    return c
