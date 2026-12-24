"""D15 Stage 3: assessments, eligibility, care, safeguarding, bereavement, volunteers.

Restricted records are refused here, not only in the view. Eligibility does not
create assistance. Care does not grant a permission or a delegation. Safeguarding
is not sent to the subject. Bereavement does not record a death. Notifications
carry no situation text.
"""

from __future__ import annotations

import datetime

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from apps.platform.audit.services import record_audit
from apps.platform.authz.services import has_active_membership, has_permission
from apps.platform.common.exceptions import ValidationPlatformError
from apps.departments.families.models import FamilyMembership

from . import services, visibility
from .models import (
    Assessment,
    AssessmentCorrection,
    AssessmentTemplate,
    BereavementSupport,
    CareArrangement,
    EligibilityDecision,
    EligibilityRule,
    SafeguardingConcern,
    Volunteer,
    VolunteerAssignment,
    WelfareCase,
)
from .visibility import PERM_SAFEGUARDING, RecordHidden

S = WelfareCase.Status


def _name(person) -> str | None:
    if person is None:
        return None
    return person.preferred_name or person.legal_name


def _text(value, label: str, *, required: bool = False, maximum: int = 5000) -> str:
    text = (value or "")
    text = text.strip() if isinstance(text, str) else str(text).strip()
    if required and not text:
        raise ValidationPlatformError(f"{label} is required.")
    return text[:maximum]


def _date(value, label: str, *, required: bool = False):
    if value in (None, ""):
        if required:
            raise ValidationPlatformError(f"{label} is required.")
        return None
    parsed = parse_date(str(value)[:10])
    if parsed is None:
        raise ValidationPlatformError(f"{label} must be a date.")
    return parsed


def _when(value):
    if not value:
        return timezone.now()
    parsed = parse_datetime(str(value))
    if parsed is None:
        day = parse_date(str(value)[:10])
        if day is None:
            raise ValidationPlatformError("Give the date and time consent was given.")
        parsed = datetime.datetime.combine(day, datetime.time.min, tzinfo=datetime.timezone.utc)
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, datetime.timezone.utc)
    return parsed


def _user(username: str, family_group):
    from apps.platform.identity.models import UserAccount

    account = UserAccount.objects.filter(username=(username or "").strip()).select_related("person").first()
    if account is None or not has_active_membership(person=account.person, family_group=family_group):
        raise ValidationPlatformError("No such family member.")
    return account


def _membership(family_group, person_id) -> FamilyMembership:
    row = (
        FamilyMembership.objects.filter(family_group=family_group, person_id=person_id, is_archived=False)
        .select_related("person")
        .first()
    )
    if row is None:
        raise ValidationPlatformError("That person isn't in this family.")
    return row


def _audit(actor, family_group, action: str, summary: str, *, object_type: str, object_id: str):
    record_audit(
        department="D15", action=action, summary=summary, actor=actor, family_group=family_group,
        object_type=object_type, object_id=str(object_id),
    )


def _notify(accounts, family_group, *, case=None):
    """Locked preview only. The body is empty and never carries situation text."""
    from apps.platform.notifications.services import create_notification

    title = "Welfare update" if case is None else f"Welfare update ({case.reference})"
    for account in {a.id: a for a in accounts if a is not None}.values():
        create_notification(
            recipient=account, department="D15", family_group=family_group, title=title[:255], body="",
            locked_preview="Welfare update",
            source_object_type="WelfareCase" if case is not None else "",
            source_object_id=str(case.id) if case is not None else "",
            metadata={},
        )


def _questions(raw) -> list:
    if not isinstance(raw, list) or not raw:
        raise ValidationPlatformError("Add at least one question, each with a key and a prompt.")
    seen: set[str] = set()
    out = []
    for item in raw:
        if not isinstance(item, dict):
            raise ValidationPlatformError("Each question needs a key and a prompt.")
        key = _text(item.get("key"), "Question key", required=True, maximum=64)
        prompt = _text(item.get("prompt"), "Question", required=True, maximum=500)
        if key in seen:
            raise ValidationPlatformError("Each question needs its own key.")
        seen.add(key)
        out.append({"key": key, "prompt": prompt})
    return out


def _answers(raw) -> dict:
    if not isinstance(raw, dict):
        raise ValidationPlatformError("Answers must be values for the questions.")
    return {_text(key, "Answer", required=True, maximum=64): "" if value is None else _text(value, "Answer", maximum=5000)
            for key, value in raw.items()}


# ---- templates and assessments ---------------------------------------------------------------


def create_template(*, account, family_group, name: str, questions) -> AssessmentTemplate:
    visibility.require_officer(account, family_group)
    name = _text(name, "Template name", required=True, maximum=255)
    try:
        row = AssessmentTemplate.objects.create(
            family_group=family_group, name=name, questions=_questions(questions), created_by=account
        )
    except IntegrityError as exc:
        raise ValidationPlatformError("A template with that name already exists.") from exc
    _audit(account, family_group, "assessment_template.created", f"Assessment template created in {family_group.name}",
           object_type="AssessmentTemplate", object_id=row.id)
    return row


def list_templates(*, account, family_group):
    visibility.require_officer(account, family_group)
    return list(AssessmentTemplate.objects.filter(family_group=family_group))


def serialize_template(row: AssessmentTemplate) -> dict:
    return {
        "id": str(row.id), "name": row.name, "questions": row.questions,
        "created_by": row.created_by.username, "created_at": row.created_at,
    }


def create_assessment(*, account, case, template_id, answers=None, submit: bool = False) -> Assessment:
    if not visibility.can_write_situation(account, case):
        raise RecordHidden("Not found.")
    try:
        template = AssessmentTemplate.objects.get(id=template_id, family_group=case.family_group)
    except (AssessmentTemplate.DoesNotExist, ValueError, ValidationError) as exc:
        raise ValidationPlatformError("Unknown assessment template.") from exc
    row = Assessment.objects.create(
        case=case, template=template, author=account, answers=_answers(answers or {}),
        status=Assessment.Status.DRAFT,
    )
    services._log(case, account, "assessment_started")
    if submit:
        return submit_assessment(account=account, assessment=row)
    return row


def update_assessment(*, account, assessment: Assessment, answers) -> Assessment:
    if not visibility.can_write_situation(account, assessment.case):
        raise RecordHidden("Not found.")
    if assessment.status != Assessment.Status.DRAFT:
        raise ValidationPlatformError("Submitted answers are kept. Add a correction instead of changing them.")
    assessment.answers = _answers(answers or {})
    assessment.save(update_fields=["answers", "updated_at"])
    return assessment


def submit_assessment(*, account, assessment: Assessment, answers=None) -> Assessment:
    if not visibility.can_write_situation(account, assessment.case):
        raise RecordHidden("Not found.")
    if assessment.status == Assessment.Status.SUBMITTED:
        raise ValidationPlatformError("This assessment is already submitted. Add a correction to record a change.")
    if answers is not None:
        assessment.answers = _answers(answers)
    assessment.status = Assessment.Status.SUBMITTED
    assessment.save(update_fields=["answers", "status", "updated_at"])
    services._log(assessment.case, account, "assessment_submitted")
    _audit(
        account, assessment.case.family_group, "assessment.submitted",
        f"Assessment submitted on {assessment.case.reference}",
        object_type="Assessment", object_id=assessment.id,
    )
    case = assessment.case
    recipients = []
    if case.owner_id and case.owner_id != account.id:
        recipients.append(case.owner)
    beneficiary = visibility.subject_account(case.beneficiary_person) if case.beneficiary_person_id else None
    if beneficiary is not None and beneficiary.id != account.id and beneficiary.id != case.owner_id:
        recipients.append(beneficiary)
    _notify(recipients, case.family_group, case=case)
    return assessment


def correct_assessment(*, account, assessment: Assessment, answers, note: str = "") -> AssessmentCorrection:
    """Append a correction. The submitted answers stay as they were."""
    if not visibility.can_write_situation(account, assessment.case):
        raise RecordHidden("Not found.")
    if assessment.status != Assessment.Status.SUBMITTED:
        raise ValidationPlatformError("Submit the assessment before adding a correction.")
    original = dict(assessment.answers)
    correction = AssessmentCorrection.objects.create(
        assessment=assessment, author=account, answers=_answers(answers or {}),
        note=_text(note, "Note", maximum=2000),
    )
    assessment.refresh_from_db()
    if assessment.answers != original:
        assessment.answers = original
        assessment.save(update_fields=["answers", "updated_at"])
    services._log(assessment.case, account, "assessment_corrected")
    return correction


def list_assessments(*, account, case):
    if not visibility.case_access(account, case).at_least("general"):
        raise RecordHidden("Not found.")
    return list(
        Assessment.objects.filter(case=case).select_related("template", "author").prefetch_related("corrections__author")
    )


def serialize_assessment(row: Assessment, account) -> dict:
    data = {
        "id": str(row.id),
        "template_id": str(row.template_id),
        "template": row.template.name,
        "status": row.status,
        "author": row.author.username,
        "created_at": row.created_at,
    }
    if not visibility.can_read_assessment_answers(account, row.case):
        return data
    data["questions"] = row.template.questions
    data["answers"] = row.answers
    data["corrections"] = [
        {
            "id": str(c.id), "author": c.author.username, "answers": c.answers, "note": c.note, "at": c.created_at,
        }
        for c in row.corrections.all()
    ]
    return data


# ---- eligibility -----------------------------------------------------------------------------


def create_rule(*, account, family_group, name: str, description: str = "", conditions: str = "") -> EligibilityRule:
    visibility.require_officer(account, family_group)
    name = _text(name, "Rule name", required=True, maximum=255)
    # Stored as the officer wrote it. Nothing evaluates this text against a person.
    try:
        row = EligibilityRule.objects.create(
            family_group=family_group, name=name,
            description=_text(description, "Description"),
            conditions=_text(conditions, "Conditions", required=True),
            created_by=account,
        )
    except IntegrityError as exc:
        raise ValidationPlatformError("A rule with that name already exists.") from exc
    _audit(account, family_group, "eligibility_rule.created", f"Eligibility rule created in {family_group.name}",
           object_type="EligibilityRule", object_id=row.id)
    return row


def list_rules(*, account, family_group):
    visibility.require_officer(account, family_group)
    return list(EligibilityRule.objects.filter(family_group=family_group))


def serialize_rule(row: EligibilityRule) -> dict:
    return {
        "id": str(row.id), "name": row.name, "description": row.description, "conditions": row.conditions,
        "created_by": row.created_by.username,
    }


def record_decision(*, account, case, rule_id, outcome: str, reason: str) -> EligibilityDecision:
    """Record a human decision. Does not change the case status, request assistance, or pay anyone."""
    if not visibility.can_write_situation(account, case):
        raise RecordHidden("Not found.")
    if not visibility.is_officer(account, case.family_group):
        raise RecordHidden("Not found.")
    if case.owner_id == account.id:
        raise ValidationPlatformError("The case owner can't record this eligibility decision.")
    if case.beneficiary_person_id and case.beneficiary_person_id == account.person_id:
        raise ValidationPlatformError("The beneficiary can't record this eligibility decision.")
    if case.status == S.ARCHIVED:
        raise ValidationPlatformError("This case is archived.")
    try:
        outcome = EligibilityDecision.Outcome(outcome).value
    except ValueError as exc:
        raise ValidationPlatformError("Outcome must be eligible, ineligible, or insufficient information.") from exc
    try:
        rule = EligibilityRule.objects.get(id=rule_id, family_group=case.family_group)
    except (EligibilityRule.DoesNotExist, ValueError, ValidationError) as exc:
        raise ValidationPlatformError("Unknown eligibility rule.") from exc
    reason = _text(reason, "Reason", required=True)
    decision = EligibilityDecision.objects.create(
        case=case, rule=rule, outcome=outcome, reason=reason, decided_by=account
    )
    services._log(case, account, "eligibility_recorded")
    _audit(
        account, case.family_group, "eligibility.recorded",
        f"Eligibility recorded on {case.reference}: {outcome}",
        object_type="EligibilityDecision", object_id=decision.id,
    )
    return decision


def list_decisions(*, account, case):
    if not visibility.can_read_situation(account, case):
        raise RecordHidden("Not found.")
    return list(EligibilityDecision.objects.filter(case=case).select_related("rule", "decided_by"))


def serialize_decision(row: EligibilityDecision) -> dict:
    return {
        "id": str(row.id), "rule_id": str(row.rule_id), "rule": row.rule.name, "outcome": row.outcome,
        "reason": row.reason, "decided_by": row.decided_by.username, "at": row.created_at,
        "creates_assistance": False,
    }


# ---- caregiving ------------------------------------------------------------------------------


def _caregiver_person(case, username: str):
    account = _user(username, case.family_group)
    if case.beneficiary_person_id and account.person_id == case.beneficiary_person_id:
        raise ValidationPlatformError("The beneficiary isn't their own caregiver.")
    return account.person


def arrange_care(
    *, account, case, caregiver_username: str, schedule: str = "", tasks: str = "", start=None, end=None,
    status: str = CareArrangement.Status.PROPOSED, consented_by: str = "", consented_at=None,
) -> CareArrangement:
    """Start care only with consent. Does not grant a permission or a delegation."""
    if not visibility.can_write_situation(account, case):
        raise RecordHidden("Not found.")
    if not case.beneficiary_person_id:
        raise ValidationPlatformError("Care is arranged for the person this case is about.")
    try:
        status = CareArrangement.Status(status or CareArrangement.Status.PROPOSED).value
    except ValueError as exc:
        raise ValidationPlatformError("Status must be proposed, active, or ended.") from exc
    caregiver = _caregiver_person(case, caregiver_username)
    start = _date(start, "Start date", required=True)
    end_on = _date(end, "End date")
    consenter = None
    stamp = None
    if consented_by:
        consenter = _user(consented_by, case.family_group)
        stamp = _when(consented_at)
    if status == CareArrangement.Status.ACTIVE and (consenter is None or stamp is None):
        raise ValidationPlatformError("Care starts only once consent is recorded: who consented, and when.")
    row = CareArrangement.objects.create(
        case=case, caregiver=caregiver, recipient=case.beneficiary_person, schedule=_text(schedule, "Schedule"),
        tasks=_text(tasks, "Tasks"), start=start, end=end_on, status=status,
        consented_by=consenter, consented_at=stamp,
    )
    services._log(case, account, "care_arrangement_recorded")
    _audit(
        account, case.family_group, "care.recorded", f"Care arrangement recorded on {case.reference}",
        object_type="CareArrangement", object_id=row.id,
    )
    return row


def end_care(*, account, arrangement: CareArrangement, end=None) -> CareArrangement:
    if not visibility.can_write_situation(account, arrangement.case):
        raise RecordHidden("Not found.")
    if arrangement.status == CareArrangement.Status.ENDED:
        return arrangement
    arrangement.status = CareArrangement.Status.ENDED
    arrangement.end = _date(end, "End date") or arrangement.end or timezone.localdate()
    arrangement.save(update_fields=["status", "end", "updated_at"])
    services._log(arrangement.case, account, "care_arrangement_ended")
    return arrangement


def list_care_for_case(*, account, case):
    if not visibility.can_read_situation(account, case):
        raise RecordHidden("Not found.")
    return list(
        CareArrangement.objects.filter(case=case).select_related("caregiver", "recipient", "consented_by")
    )


def list_my_care(*, account, family_group):
    """Arrangements where this person is the caregiver. Not case notes."""
    visibility.require_member(account, family_group)
    return list(
        CareArrangement.objects.filter(case__family_group=family_group, caregiver=account.person)
        .select_related("case", "caregiver", "recipient", "consented_by")
    )


def serialize_care(row: CareArrangement) -> dict:
    """Arrangement and care tasks only. Never the case's situation or notes."""
    return {
        "id": str(row.id),
        "case_id": str(row.case_id),
        "case_reference": row.case.reference,
        "caregiver": _name(row.caregiver),
        "recipient": _name(row.recipient),
        "schedule": row.schedule,
        "tasks": row.tasks,
        "start": row.start,
        "end": row.end,
        "status": row.status,
        "consented_by": row.consented_by.username if row.consented_by_id else None,
        "consented_at": row.consented_at,
    }


# ---- safeguarding ----------------------------------------------------------------------------


def _safeguarding_subject(concern: SafeguardingConcern):
    if concern.person_id:
        return concern.person
    if concern.case_id and concern.case.beneficiary_person_id:
        return concern.case.beneficiary_person
    return None


def record_concern(*, account, family_group, summary: str, case=None, person_username: str = "") -> SafeguardingConcern:
    if not visibility.can_record_concern(account, family_group):
        raise RecordHidden("Not found.")
    summary = _text(summary, "Summary", required=True)
    person = None
    if person_username:
        person = _user(person_username, family_group).person
    if case is None and person is None:
        raise ValidationPlatformError("Link the concern to a case or to a person in the family.")
    if case is not None and case.family_group_id != family_group.id:
        raise RecordHidden("Not found.")
    if case is not None and not visibility.case_access(account, case).level:
        raise RecordHidden("Not found.")
    concern = SafeguardingConcern(
        family_group=family_group, case=case, person=person, summary=summary,
        recorded_by=account, restricted=True,
    )
    concern.save()
    _audit(
        account, family_group, "safeguarding.recorded", "Safeguarding record updated",
        object_type="SafeguardingConcern", object_id=concern.id,
    )
    _tell_safeguarding_team(concern, except_account=account)
    return concern


def _tell_safeguarding_team(concern: SafeguardingConcern, *, except_account=None):
    """Other safeguarding holders only. Never the subject, and never the summary."""
    from apps.platform.authz.models import RoleAssignment

    subject = visibility.subject_account(_safeguarding_subject(concern))
    skip = {concern.recorded_by_id}
    if except_account is not None:
        skip.add(except_account.id)
    if subject is not None:
        skip.add(subject.id)
    holders = []
    for assignment in RoleAssignment.objects.filter(
        family_group=concern.family_group, role__permissions__code=PERM_SAFEGUARDING, is_archived=False
    ).select_related("account"):
        holder = assignment.account
        if holder.id in skip:
            continue
        if has_permission(account=holder, family_group=concern.family_group, permission_code=PERM_SAFEGUARDING):
            holders.append(holder)
    _notify(holders, concern.family_group, case=None)


def list_concerns(*, account, family_group):
    visibility.require_member(account, family_group)
    rows = SafeguardingConcern.objects.filter(family_group=family_group).select_related(
        "case", "person", "recorded_by", "closed_by"
    )
    return [row for row in rows if visibility.can_see_concern(account, row)]


def close_concern(*, account, concern: SafeguardingConcern, note: str) -> SafeguardingConcern:
    if not visibility.can_see_concern(account, concern):
        raise RecordHidden("Not found.")
    if concern.recorded_by_id == account.id:
        raise ValidationPlatformError("The person who recorded a concern can't close it.")
    if not visibility.has_safeguarding(account, concern.family_group):
        raise RecordHidden("Not found.")
    note = _text(note, "Closing note", required=True)
    if concern.status == SafeguardingConcern.Status.CLOSED:
        raise ValidationPlatformError("This concern is already closed.")
    concern.status = SafeguardingConcern.Status.CLOSED
    concern.closure_note = note
    concern.closed_by = account
    concern.restricted = True
    concern.save(update_fields=["status", "closure_note", "closed_by", "restricted", "updated_at"])
    _audit(
        account, concern.family_group, "safeguarding.closed", "Safeguarding record updated",
        object_type="SafeguardingConcern", object_id=concern.id,
    )
    _tell_safeguarding_team(concern, except_account=account)
    return concern


def serialize_concern(row: SafeguardingConcern, account) -> dict:
    return {
        "id": str(row.id),
        "summary": row.summary,
        "status": row.status,
        "restricted": True,
        "case_id": str(row.case_id) if row.case_id else None,
        "case_reference": row.case.reference if row.case_id else None,
        "person": _name(row.person) if row.person_id else None,
        "recorded_by": row.recorded_by.username,
        "closure_note": row.closure_note,
        "closed_by": row.closed_by.username if row.closed_by_id else None,
        "can_close": visibility.can_close_concern(account, row),
        "created_at": row.created_at,
    }


# ---- bereavement -----------------------------------------------------------------------------


def record_bereavement(
    *, account, case, membership_id, kind: str, coordinator_username: str = "", notes: str = "",
) -> BereavementSupport:
    """Coordinate support. Does not mark anyone deceased or edit their identity."""
    if not visibility.is_officer(account, case.family_group) or not visibility.can_write_situation(account, case):
        raise RecordHidden("Not found.")
    try:
        kind = BereavementSupport.Kind(kind).value
    except ValueError as exc:
        raise ValidationPlatformError("Kind of support: practical, gathering, or ongoing.") from exc
    try:
        membership = FamilyMembership.objects.select_related("person").get(id=membership_id, family_group=case.family_group)
    except (FamilyMembership.DoesNotExist, ValueError, ValidationError) as exc:
        raise ValidationPlatformError("That membership isn't in this family.") from exc
    person = membership.person
    deceased = bool(person.is_deceased or membership.status == FamilyMembership.MembershipStatus.DECEASED)
    if not deceased:
        raise ValidationPlatformError(
            "Bereavement support needs someone already marked deceased in the family register. This does not record a death."
        )
    coordinator = account if not (coordinator_username or "").strip() else _user(coordinator_username, case.family_group)
    if not visibility.is_officer(coordinator, case.family_group):
        raise ValidationPlatformError("The coordinator needs to be a welfare officer.")
    # Read the identity once so a later save of this row cannot be mistaken for an identity change.
    row = BereavementSupport.objects.create(
        case=case, person=person, membership=membership, kind=kind, coordinator=coordinator,
        notes=_text(notes, "Notes"),
    )
    services._log(case, account, "bereavement_support_recorded")
    _audit(
        account, case.family_group, "bereavement.recorded",
        f"Bereavement support recorded on {case.reference}",
        object_type="BereavementSupport", object_id=row.id,
    )
    return row


def list_bereavement(*, account, case):
    if not visibility.can_read_situation(account, case):
        raise RecordHidden("Not found.")
    return list(
        BereavementSupport.objects.filter(case=case).select_related("person", "membership", "coordinator")
    )


def serialize_bereavement(row: BereavementSupport, account) -> dict:
    data = {
        "id": str(row.id),
        "person": _name(row.person),
        "membership_id": str(row.membership_id),
        "kind": row.kind,
        "coordinator": row.coordinator.username,
        "case_reference": row.case.reference,
    }
    if visibility.can_see_bereavement_notes(account, row):
        data["notes"] = row.notes
    return data


# ---- volunteers ------------------------------------------------------------------------------


def register_volunteer(
    *, account, family_group, username: str, roles: str = "", availability: str = "", skills: str = "",
    status: str = Volunteer.Status.ACTIVE,
) -> Volunteer:
    visibility.require_officer(account, family_group)
    person = _user(username, family_group).person
    try:
        status = Volunteer.Status(status or Volunteer.Status.ACTIVE).value
    except ValueError as exc:
        raise ValidationPlatformError("Status must be active, paused, or ended.") from exc
    try:
        row = Volunteer.objects.create(
            family_group=family_group, person=person, roles=_text(roles, "Roles"),
            availability=_text(availability, "Availability"), skills=_text(skills, "Skills"), status=status,
        )
    except IntegrityError as exc:
        raise ValidationPlatformError("That person is already on the volunteer register.") from exc
    _audit(account, family_group, "volunteer.registered", f"Volunteer registered in {family_group.name}",
           object_type="Volunteer", object_id=row.id)
    return row


def update_volunteer(*, account, volunteer: Volunteer, changes: dict) -> Volunteer:
    family = volunteer.family_group
    visibility.require_member(account, family)
    own = volunteer.person_id == account.person_id
    if not visibility.is_officer(account, family) and not own:
        raise RecordHidden("Not found.")
    fields = []
    if own and not visibility.is_officer(account, family):
        allowed = {"availability", "skills"}
    else:
        allowed = {"availability", "skills", "roles", "status"}
    if "status" in changes and "status" in allowed:
        try:
            volunteer.status = Volunteer.Status(changes["status"]).value
        except ValueError as exc:
            raise ValidationPlatformError("Status must be active, paused, or ended.") from exc
        fields.append("status")
    for key in ("roles", "availability", "skills"):
        if key in changes and key in allowed:
            setattr(volunteer, key, _text(changes[key], key.title()))
            fields.append(key)
    if fields:
        volunteer.save(update_fields=[*fields, "updated_at"])
    return volunteer


def list_volunteers(*, account, family_group):
    visibility.require_member(account, family_group)
    rows = Volunteer.objects.filter(family_group=family_group).select_related("person")
    if visibility.is_officer(account, family_group):
        return list(rows)
    own = [row for row in rows if row.person_id == account.person_id]
    if not own:
        raise RecordHidden("Not found.")
    return own


def serialize_volunteer(row: Volunteer) -> dict:
    return {
        "id": str(row.id), "person": _name(row.person), "username": _username(row.person),
        "roles": row.roles, "availability": row.availability, "skills": row.skills, "status": row.status,
    }


def _username(person) -> str | None:
    try:
        return person.account.username
    except ObjectDoesNotExist:
        return None


def assign_volunteer(*, account, case, volunteer_id, role: str) -> VolunteerAssignment:
    """Summary-level participation only. Does not approve assistance or open a confidential case."""
    if not visibility.is_officer(account, case.family_group) or not visibility.can_write_situation(account, case):
        raise RecordHidden("Not found.")
    if case.confidential:
        raise ValidationPlatformError("Volunteers are not assigned to a confidential case.")
    try:
        volunteer = Volunteer.objects.select_related("person").get(id=volunteer_id, family_group=case.family_group)
    except (Volunteer.DoesNotExist, ValueError, ValidationError) as exc:
        raise ValidationPlatformError("Unknown volunteer.") from exc
    if volunteer.status != Volunteer.Status.ACTIVE:
        raise ValidationPlatformError("Only an active volunteer can be assigned.")
    role = _text(role, "Role", required=True, maximum=255)
    try:
        user = volunteer.person.account
    except ObjectDoesNotExist:
        user = None
    with transaction.atomic():
        try:
            assignment = VolunteerAssignment.objects.create(
                volunteer=volunteer, case=case, role=role, assigned_by=account, summary_only=True
            )
        except IntegrityError as exc:
            raise ValidationPlatformError("That volunteer is already assigned to this case.") from exc
        already = user is not None and case.participants.filter(account=user, removed_at__isnull=True).exists()
        if user is not None and not already:
            services.add_participant(
                account=account, case=case, participant=user,
                access_level="general", role="supporter",
            )
    services._log(case, account, "volunteer_assigned")
    return assignment


def list_assignments(*, account, family_group, case=None):
    visibility.require_member(account, family_group)
    qs = VolunteerAssignment.objects.filter(case__family_group=family_group).select_related(
        "volunteer__person", "case"
    )
    if case is not None:
        if not visibility.case_access(account, case).level:
            raise RecordHidden("Not found.")
        qs = qs.filter(case=case)
    return [row for row in qs if visibility.can_see_assignment(account, row)]


def serialize_assignment(row: VolunteerAssignment) -> dict:
    """Case reference and role only. Situation details and notes are not included."""
    return {
        "id": str(row.id),
        "volunteer_id": str(row.volunteer_id),
        "volunteer": _name(row.volunteer.person),
        "case_id": str(row.case_id),
        "case_reference": row.case.reference,
        "role": row.role,
        "summary_only": True,
    }
