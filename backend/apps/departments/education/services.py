"""D16 Stage 1 services.

What a viewer sees of a person's education, in the current family context:
  - the person themselves: everything, and they manage it;
  - their D16 delegates (DelegatedAuthority, resource "EducationRecord":
    view / edit) - e.g. a parent of a child, which ends at 18 - everything;
  - people they shared sections with (unexpired): those sections;
  - other members of the family: the sections the person made family-visible.
Sections: current_study (where and what they study now), history (every
enrolment, no notes), qualifications (completed and graduated, with their
verification). Notes, funding references and documents: the person and
their delegates only. Family leaders and administrators get nothing extra.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.authz.authority import has_delegated_authority
from apps.platform.authz.services import has_active_membership, has_permission
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import SECTIONS, EducationProfile, Enrolment, EnrolmentChange, Institution, Programme, ProfileShare, Verification

PERM_VERIFY = "d16.records.verify"
PERM_MANAGE_INSTITUTIONS = "d16.institutions.manage"

S = Enrolment.Status
CURRENT = {S.ENROLLED, S.ACTIVE, S.DEFERRED, S.SUSPENDED}
COMPLETED = {S.COMPLETED, S.GRADUATED}
TRANSITIONS = {  # §6.1: application ≠ admission ≠ enrolment ≠ completion (rules 4-6)
    S.PLANNED: {S.APPLICATION_PREPARING, S.APPLICATION_SUBMITTED, S.ENROLLED, S.WITHDRAWN},
    S.APPLICATION_PREPARING: {S.APPLICATION_SUBMITTED, S.WITHDRAWN},
    S.APPLICATION_SUBMITTED: {S.AWAITING_ADMISSION, S.ADMITTED, S.WITHDRAWN},
    S.AWAITING_ADMISSION: {S.ADMITTED, S.WITHDRAWN},
    S.ADMITTED: {S.ENROLLED, S.DEFERRED, S.WITHDRAWN},
    S.ENROLLED: {S.ACTIVE, S.DEFERRED, S.WITHDRAWN},
    S.ACTIVE: {S.DEFERRED, S.SUSPENDED, S.WITHDRAWN, S.COMPLETED, S.TERMINATED},
    S.DEFERRED: {S.ENROLLED, S.ACTIVE, S.WITHDRAWN},
    S.SUSPENDED: {S.ACTIVE, S.WITHDRAWN, S.TERMINATED},
    S.COMPLETED: {S.GRADUATED},
    S.GRADUATED: set(),
    S.WITHDRAWN: set(),
    S.TERMINATED: set(),
    S.ARCHIVED: set(),
}
NEEDS_REASON = {S.WITHDRAWN, S.TERMINATED, S.SUSPENDED}
# Changing any of these after verification returns the record to unverified.
KEY_FACTS = {"institution", "programme_name", "qualification_sought", "starts_on", "completed_on", "award", "status"}


@dataclass
class View:
    sections: set = field(default_factory=set)
    full: bool = False
    edit: bool = False

    @property
    def any(self) -> bool:
        return self.full or bool(self.sections)


def _delegated(account, person, family_group, action) -> bool:
    return has_delegated_authority(
        representative_account=account, represented_person=person, family_group=family_group,
        department="D16", resource_type="EducationRecord", action=action,
    )


def view_of(*, account, person, family_group) -> View:
    if not has_active_membership(person=account.person, family_group=family_group):
        return View()
    if not has_active_membership(person=person, family_group=family_group):
        return View()
    if person.id == account.person_id:
        return View(set(SECTIONS), True, True)
    if _delegated(account, person, family_group, "edit"):
        return View(set(SECTIONS), True, True)
    if _delegated(account, person, family_group, "view"):
        return View(set(SECTIONS), True, False)
    profile = EducationProfile.objects.filter(person=person).first()
    if profile is None:
        return View()
    sections = set(profile.family_visible_sections or []) & set(SECTIONS)
    share = profile.shares.filter(account=account).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())).first()
    if share:
        sections |= set(share.sections or []) & set(SECTIONS)
    return View(sections)


def _require_edit(account, person, family_group):
    if not view_of(account=account, person=person, family_group=family_group).edit:
        raise PermissionDeniedError("You can't change this person's education records.")


def profile_for(person) -> EducationProfile:
    profile, _ = EducationProfile.objects.get_or_create(person=person)
    return profile


def _audit(family_group, actor, action, summary, object_type, object_id):
    record_audit(department="D16", action=action, summary=summary, actor=actor, family_group=family_group,
                 object_type=object_type, object_id=str(object_id))


# ---- profile and sharing -----------------------------------------------------------


def update_profile(*, account, person, family_group, changes: dict) -> EducationProfile:
    _require_edit(account, person, family_group)
    profile = profile_for(person)
    if "current_status" in changes:
        try:
            profile.current_status = EducationProfile.CurrentStatus(changes["current_status"]).value
        except ValueError as exc:
            raise ValidationPlatformError("Unknown current status.") from exc
    if "learning_interests" in changes:
        profile.learning_interests = (changes["learning_interests"] or "").strip()
    if "family_visible_sections" in changes:
        profile.family_visible_sections = _sections(changes["family_visible_sections"])
    profile.save()
    _audit(family_group, account, "education.profile_updated", "Education profile updated", "Person", person.id)
    return profile


def _sections(value) -> list[str]:
    if value in (None, ""):
        return []
    if not isinstance(value, list) or not set(value) <= set(SECTIONS):
        raise ValidationPlatformError(f"Sections must be chosen from: {', '.join(SECTIONS)}.")
    return sorted(set(value))


def share_profile(*, account, person, family_group, recipient, sections, expires_at=None) -> ProfileShare:
    _require_edit(account, person, family_group)
    if not has_active_membership(person=recipient.person, family_group=family_group):
        raise ValidationPlatformError("You can share only with members of this family group.")
    sections = _sections(sections)
    if not sections:
        raise ValidationPlatformError("Choose at least one section to share.")
    if expires_at is not None and expires_at <= timezone.now():
        raise ValidationPlatformError("The expiry must be in the future.")
    share, _ = ProfileShare.objects.update_or_create(
        profile=profile_for(person), account=recipient,
        defaults={"sections": sections, "granted_by": account, "expires_at": expires_at},
    )
    _audit(family_group, account, "education.shared", f"Education sections shared with {recipient.username}", "Person", person.id)
    return share


def revoke_share(*, account, person, family_group, share_id):
    _require_edit(account, person, family_group)
    deleted, _ = ProfileShare.objects.filter(profile__person=person, id=share_id).delete()
    if not deleted:
        raise ValidationPlatformError("Share not found.")
    _audit(family_group, account, "education.unshared", "Education sharing revoked", "Person", person.id)


# ---- institutions and programmes ---------------------------------------------------------


def create_institution(*, account, family_group, data: dict) -> Institution:
    if not has_active_membership(person=account.person, family_group=family_group):
        raise PermissionDeniedError("You are not a member of this family group.")
    name = (data.get("name") or "").strip()
    if not name:
        raise ValidationPlatformError("An institution needs a name.")
    try:
        kind = Institution.Kind(data.get("kind") or Institution.Kind.OTHER).value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown institution type.") from exc
    country = (data.get("country") or "").strip()[:64]
    # Reuse, don't duplicate (§5).
    existing = Institution.objects.filter(family_group=family_group, name__iexact=name, country__iexact=country).first()
    if existing:
        raise ValidationPlatformError("That institution is already recorded; choose it from the list.")
    inst = Institution.objects.create(
        family_group=family_group, name=name[:255], kind=kind, country=country, city=(data.get("city") or "").strip()[:128],
        website=(data.get("website") or "").strip(), accreditation=(data.get("accreditation") or "").strip(),
        contact_id=(data.get("contact_id") or "").strip()[:64], notes=(data.get("notes") or "").strip(), created_by=account,
    )
    _audit(family_group, account, "education.institution_created", f"Institution recorded: {inst.name}", "Institution", inst.id)
    return inst


def update_institution(*, account, institution, data: dict) -> Institution:
    family = institution.family_group
    if institution.created_by_id != account.id and not has_permission(account=account, family_group=family, permission_code=PERM_MANAGE_INSTITUTIONS):
        raise PermissionDeniedError("Only whoever recorded it, or an institutions manager, can change it.")
    for f in ("city", "website", "accreditation", "contact_id", "notes", "country"):
        if f in data:
            setattr(institution, f, (data[f] or "").strip())
    if "name" in data:
        name = (data["name"] or "").strip()
        if not name:
            raise ValidationPlatformError("An institution needs a name.")
        institution.name = name[:255]
    institution.save()
    _audit(family, account, "education.institution_updated", f"Institution updated: {institution.name}", "Institution", institution.id)
    return institution


def create_programme(*, account, institution, data: dict) -> Programme:
    if not has_active_membership(person=account.person, family_group=institution.family_group):
        raise PermissionDeniedError("You are not a member of this family group.")
    name = (data.get("name") or "").strip()
    if not name:
        raise ValidationPlatformError("A programme needs a name.")
    try:
        qualification = Programme.Qualification(data.get("qualification_type") or "other").value
        structure = Programme.Structure(data.get("structure") or "other").value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown qualification type or structure.") from exc
    return Programme.objects.create(
        institution=institution, name=name[:255], qualification_type=qualification, structure=structure,
        department=(data.get("department") or "").strip()[:255],
        duration_months=int(data["duration_months"]) if data.get("duration_months") else None,
        entry_requirements=(data.get("entry_requirements") or "").strip(),
        completion_requirements=(data.get("completion_requirements") or "").strip(), created_by=account,
    )


# ---- enrolments ------------------------------------------------------------------------


def _record(enrolment, actor, action, changes=None, reason=""):
    EnrolmentChange.objects.create(enrolment=enrolment, actor=actor, action=action, changes=changes or {}, reason=reason or "")
    _audit(enrolment.family_group, actor, f"education.enrolment_{action}", f"Enrolment {action.replace('_', ' ')}", "Enrolment", enrolment.id)


ENROLMENT_FIELDS = {
    "qualification_sought", "department", "campus", "level", "study_mode", "admitted_on", "starts_on",
    "expected_completion", "completed_on", "award", "funding_reference", "notes",
}


def create_enrolment(*, account, family_group, person, institution, programme=None, status: str = S.PLANNED, data: dict | None = None) -> Enrolment:
    _require_edit(account, person, family_group)
    data = data or {}
    if institution.family_group_id != family_group.id:
        raise ValidationPlatformError("Unknown institution.")
    if programme is not None and programme.institution_id != institution.id:
        raise ValidationPlatformError("That programme belongs to another institution.")
    try:
        status = S(status or S.PLANNED).value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown status.") from exc
    if status in COMPLETED | {S.ARCHIVED}:
        raise ValidationPlatformError("Record the enrolment first, then mark it completed with its completion date.")
    programme_name = (programme.name if programme else (data.get("programme_name") or "")).strip()
    if not programme_name:
        raise ValidationPlatformError("Name the programme or course.")
    try:
        study_mode = Enrolment.StudyMode(data.get("study_mode") or "full_time").value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown study mode.") from exc
    with transaction.atomic():
        enrolment = Enrolment.objects.create(
            person=person, family_group=family_group, institution=institution, programme=programme,
            programme_name=programme_name[:255], status=status, study_mode=study_mode, created_by=account,
            **{f: data.get(f) or (None if f in {"admitted_on", "starts_on", "expected_completion", "completed_on"} else "")
               for f in ENROLMENT_FIELDS - {"study_mode"}},
        )
        _record(enrolment, account, "created", {"status": status})
    return enrolment


def _unverify_if_key_facts_change(enrolment, changed: set, actor):
    if enrolment.verification == Verification.VERIFIED and changed & KEY_FACTS:
        enrolment.verification = Verification.DOCUMENTED if enrolment.supporting_document_id else Verification.SELF_REPORTED
        enrolment.verified_by = None
        enrolment.verified_at = None
        return True
    return False


def update_enrolment(*, account, enrolment, changes: dict) -> Enrolment:
    _require_edit(account, enrolment.person, enrolment.family_group)
    if enrolment.status == S.ARCHIVED:
        raise ValidationPlatformError("This enrolment is archived.")
    changed = {}
    for f in ENROLMENT_FIELDS & set(changes):
        value = changes[f]
        if f == "study_mode":
            try:
                value = Enrolment.StudyMode(value).value
            except ValueError as exc:
                raise ValidationPlatformError("Unknown study mode.") from exc
        elif f in {"admitted_on", "starts_on", "expected_completion", "completed_on"}:
            value = value or None
        else:
            value = (value or "").strip()
        old = getattr(enrolment, f)
        if old != value:
            changed[f] = [str(old) if old is not None else None, str(value) if value is not None else None]
            setattr(enrolment, f, value)
    if "programme_name" in changes and (changes["programme_name"] or "").strip() != enrolment.programme_name:
        changed["programme_name"] = [enrolment.programme_name, changes["programme_name"]]
        enrolment.programme_name = (changes["programme_name"] or "").strip()[:255]
    if not changed:
        return enrolment
    unverified = _unverify_if_key_facts_change(enrolment, set(changed), account)
    enrolment.save()
    _record(enrolment, account, "updated", {**changed, **({"verification": "reset"} if unverified else {})})
    return enrolment


def change_status(*, account, enrolment, status: str, reason: str = "", on=None) -> Enrolment:
    _require_edit(account, enrolment.person, enrolment.family_group)
    try:
        status = S(status).value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown status.") from exc
    old = enrolment.status
    if status not in TRANSITIONS.get(old, set()):
        raise ValidationPlatformError(f"An enrolment can't go from {old.replace('_', ' ')} to {status.replace('_', ' ')}.")
    reason = (reason or "").strip()
    if status in NEEDS_REASON and not reason:
        raise ValidationPlatformError(f"Give a reason for {status}.")
    if status in COMPLETED:
        enrolment.completed_on = on or enrolment.completed_on
        if enrolment.completed_on is None:
            raise ValidationPlatformError("Give the completion date.")
    if status == S.ADMITTED and on:
        enrolment.admitted_on = on
    if status in {S.ENROLLED, S.ACTIVE} and on and not enrolment.starts_on:
        enrolment.starts_on = on
    with transaction.atomic():
        enrolment.status = status
        _unverify_if_key_facts_change(enrolment, {"status"}, account)
        enrolment.save()
        _record(enrolment, account, "status_changed", {"status": [old, status]}, reason)
    return enrolment


def set_archived(*, account, enrolment, archived: bool) -> Enrolment:
    _require_edit(account, enrolment.person, enrolment.family_group)
    if archived:
        if enrolment.status == S.ARCHIVED:
            raise ValidationPlatformError("Already archived.")
        enrolment.status_before_archive, old, enrolment.status = enrolment.status, enrolment.status, S.ARCHIVED
    else:
        if enrolment.status != S.ARCHIVED:
            raise ValidationPlatformError("This enrolment isn't archived.")
        old, enrolment.status, enrolment.status_before_archive = enrolment.status, enrolment.status_before_archive or S.PLANNED, ""
    enrolment.save()
    _record(enrolment, account, "archived" if archived else "restored", {"status": [old, enrolment.status]})
    return enrolment


def attach_document(*, account, enrolment, document) -> Enrolment:
    """Self-reported -> documented. A document is evidence, not proof (rule 7)."""
    from apps.departments.documents.services import can_view

    _require_edit(account, enrolment.person, enrolment.family_group)
    if document.family_group_id != enrolment.family_group_id or not can_view(account=account, document=document):
        raise ValidationPlatformError("Document not found.")
    enrolment.supporting_document = document
    # Also on the enrolment's Documents (Part B), when it is the learner's own document.
    if document.owner_type == "personal" and document.owner_person_id == enrolment.person_id:
        from apps.departments.documents.links import link_if_allowed

        link_if_allowed(account=account, family_group=enrolment.family_group, record_type="Enrolment", record_id=str(enrolment.id),
                        document_id=document.id, kind="other")
    if enrolment.verification == Verification.SELF_REPORTED:
        enrolment.verification = Verification.DOCUMENTED
    enrolment.save()
    _record(enrolment, account, "document_attached", {"verification": enrolment.verification})
    return enrolment


def verify(*, account, enrolment, note: str) -> Enrolment:
    """Independent verification (rules 3, 18): needs d16.records.verify, never
    the person themselves or whoever entered the record, and the verifier
    must have been shown the record (history section)."""
    family = enrolment.family_group
    if not has_permission(account=account, family_group=family, permission_code=PERM_VERIFY):
        raise PermissionDeniedError("Verifying needs the education verification permission.")
    if account.person_id == enrolment.person_id or account.id == enrolment.created_by_id:
        raise PermissionDeniedError("Nobody verifies their own record, or one they entered.")
    if "history" not in view_of(account=account, person=enrolment.person, family_group=family).sections:
        raise PermissionDeniedError("Ask the person to share their education history with you first.")
    note = (note or "").strip()
    if not note:
        raise ValidationPlatformError("Say how you verified it (e.g. original certificate, institution letter).")
    enrolment.verification = Verification.VERIFIED
    enrolment.verification_note = note
    enrolment.verified_by = account
    enrolment.verified_at = timezone.now()
    enrolment.save()
    _record(enrolment, account, "verified", {"note": note})
    return enrolment


# ---- reading ------------------------------------------------------------------------------


def visible_enrolments(*, view: View, person, family_group):
    qs = Enrolment.objects.filter(person=person, family_group=family_group).select_related("institution", "verified_by")
    if not view.full:
        qs = qs.exclude(status=S.ARCHIVED)
    out = []
    for e in qs:
        if view.full or "history" in view.sections:
            out.append(e)
        elif "current_study" in view.sections and e.status in CURRENT:
            out.append(e)
        elif "qualifications" in view.sections and e.status in COMPLETED:
            out.append(e)
    return out


def people_i_can_see(*, account, family_group):
    """Members whose education I can see anything of (for the family directory)."""
    from apps.departments.families.models import FamilyMembership

    members = FamilyMembership.objects.filter(
        family_group=family_group, status=FamilyMembership.MembershipStatus.ACTIVE
    ).select_related("person")
    out = []
    for m in members:
        v = view_of(account=account, person=m.person, family_group=family_group)
        if v.any:
            out.append((m.person, v))
    return out
