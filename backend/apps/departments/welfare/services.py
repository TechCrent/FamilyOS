"""D15 Stage 1 services: who sees which part of a welfare case, and how a case
moves through its lifecycle.

Access levels, highest first:
  full     - situation details, needs, notes (internal notes only for the team)
  general  - reference, category, summary, status, owner
  metadata - reference, category, status, urgency, owner (no summary if confidential)
Who gets what:
  - the case owner: full, internal notes, manages the case;
  - welfare officers (d15.welfare.officer): full on non-confidential cases;
  - welfare approvers (d15.welfare.approve): full on a non-confidential
    case awaiting approval (confidential ones need them added);
  - people explicitly added to the case: the level they were given;
  - the beneficiary, and their D15 delegates: full, without internal notes;
  - the reporter: general (full while it's still their draft);
  - welfare administrators (d15.welfare.administer): metadata, to make sure
    every case has an owner;
  - an active EmergencyAccessGrant for D15 WelfareCase: full, and recorded.
Everyone else - including family administrators and governance leaders -
sees nothing (rules 1-2, §22.3).
"""

from __future__ import annotations

from dataclasses import dataclass

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.authz.authority import has_delegated_authority, has_emergency_access
from apps.platform.authz.services import has_active_membership, has_permission
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import CaseEvent, CaseNote, CaseParticipant, WelfareCase, WelfareCategory

PERM_OFFICER = "d15.welfare.officer"
PERM_APPROVE = "d15.welfare.approve"
PERM_ADMIN = "d15.welfare.administer"

S = WelfareCase.Status
LEVELS = ["metadata", "general", "full"]
CLOSED = {S.RESOLVED, S.DECLINED, S.WITHDRAWN, S.INELIGIBLE}
NEEDS_OWNER = set(S.values) - {S.DRAFT, S.SUBMITTED, S.AWAITING_REVIEW, S.WITHDRAWN, S.ARCHIVED}
NEEDS_REASON = {S.DECLINED, S.INELIGIBLE, S.REOPENED, S.UNDER_REVIEW, S.WITHDRAWN}

# §5.3 lifecycle. Emergencies may jump straight to assistance (EMERGENCY_FAST_PATH).
TRANSITIONS = {
    S.DRAFT: {S.SUBMITTED, S.WITHDRAWN},
    S.SUBMITTED: {S.AWAITING_REVIEW, S.UNDER_ASSESSMENT, S.DECLINED, S.WITHDRAWN},
    S.AWAITING_REVIEW: {S.UNDER_ASSESSMENT, S.AWAITING_INFORMATION, S.DECLINED, S.WITHDRAWN},
    S.UNDER_ASSESSMENT: {S.AWAITING_INFORMATION, S.ELIGIBLE, S.INELIGIBLE, S.WITHDRAWN},
    S.AWAITING_INFORMATION: {S.UNDER_ASSESSMENT, S.DECLINED, S.WITHDRAWN},
    S.ELIGIBLE: {S.AWAITING_APPROVAL, S.UNDER_REVIEW, S.WITHDRAWN},
    S.AWAITING_APPROVAL: {S.APPROVED, S.DECLINED, S.UNDER_REVIEW, S.WITHDRAWN},
    S.APPROVED: {S.ASSISTANCE_IN_PROGRESS, S.UNDER_REVIEW},
    S.ASSISTANCE_IN_PROGRESS: {S.AWAITING_FOLLOW_UP, S.RESOLVED, S.UNDER_REVIEW},
    S.AWAITING_FOLLOW_UP: {S.ASSISTANCE_IN_PROGRESS, S.RESOLVED, S.UNDER_REVIEW},
    S.UNDER_REVIEW: {S.UNDER_ASSESSMENT, S.ELIGIBLE, S.INELIGIBLE, S.AWAITING_APPROVAL, S.ASSISTANCE_IN_PROGRESS, S.RESOLVED, S.DECLINED},
    S.RESOLVED: {S.REOPENED},
    S.DECLINED: {S.REOPENED, S.UNDER_REVIEW},
    S.WITHDRAWN: {S.REOPENED},
    S.INELIGIBLE: {S.REOPENED, S.UNDER_REVIEW},
    S.REOPENED: {S.AWAITING_REVIEW, S.UNDER_ASSESSMENT, S.ASSISTANCE_IN_PROGRESS},
    S.ARCHIVED: set(),
}
EMERGENCY_FAST_PATH = {S.SUBMITTED, S.AWAITING_REVIEW, S.UNDER_ASSESSMENT, S.AWAITING_INFORMATION}


@dataclass
class Access:
    level: str | None = None
    internal_notes: bool = False
    manage: bool = False  # change status, details, participants
    assign: bool = False  # set the owner
    via_emergency: bool = False
    is_beneficiary: bool = False

    def at_least(self, level: str) -> bool:
        return self.level is not None and LEVELS.index(self.level) >= LEVELS.index(level)


class Ctx:
    def __init__(self, account, family_group):
        self.account = account
        self.family_group = family_group
        self.member = has_active_membership(person=account.person, family_group=family_group)
        perm = lambda code: self.member and has_permission(account=account, family_group=family_group, permission_code=code)  # noqa: E731
        self.officer = perm(PERM_OFFICER)
        self.approver = perm(PERM_APPROVE)
        self.admin = perm(PERM_ADMIN)


def _higher(a: str | None, b: str | None) -> str | None:
    if a is None:
        return b
    if b is None:
        return a
    return a if LEVELS.index(a) >= LEVELS.index(b) else b


def _console_access(ctx: Ctx, case: WelfareCase) -> Access:
    """The administrator view of a support case.

    Every case in outline only (reference, status, urgency). The details only under a
    read-only private-access grant; the console never manages or assigns a case.
    """
    from apps.platform.authz.private_access import granted_object_ids, record_private_access_use

    if case.status == S.DRAFT:
        return Access()  # a draft is its reporter's own until submitted
    granted = granted_object_ids(
        account=ctx.account, family_group=case.family_group, object_type="WelfareCase", object_ids=[str(case.id)], action="view",
    )
    if granted:
        record_private_access_use(
            account=ctx.account, family_group=case.family_group, object_type="WelfareCase", object_ids=granted, action="view",
        )
        return Access(level="full")
    return Access(level="metadata")


def access(ctx: Ctx, case: WelfareCase, participant: CaseParticipant | None | bool = False) -> Access:
    acc = Access()
    if not ctx.member or case.family_group_id != ctx.family_group.id:
        return acc
    from apps.surfaces.console import manages_family

    if manages_family(ctx.account, case.family_group):
        return _console_access(ctx, case)
    me = ctx.account
    if case.status == S.DRAFT:
        # A draft is the reporter's own until submitted.
        if case.reported_by_id == me.id:
            return Access(level="full", manage=True)
        return acc
    if participant is False:
        participant = case.participants.filter(account=me, removed_at__isnull=True).first()
    if case.owner_id == me.id:
        return Access(level="full", internal_notes=True, manage=True, assign=ctx.officer or ctx.admin)
    if ctx.officer and not case.confidential:
        acc = Access(level="full", internal_notes=True, manage=True, assign=True)
    if ctx.approver and not case.confidential and (case.status == S.AWAITING_APPROVAL or case.assistance.filter(
            Q(status="requested") | Q(emergency_route=True, reviewed_by__isnull=True)).exists()):
        # Approvers see the case they're asked to decide on (not internal notes,
        # and they don't manage it). Confidential cases need them added explicitly.
        acc.level = _higher(acc.level, "full")
    if participant:
        acc.level = _higher(acc.level, participant.access)
        if participant.access == CaseParticipant.Access.FULL and participant.role != CaseParticipant.Role.REPRESENTATIVE:
            acc.internal_notes = True
    beneficiary = case.beneficiary_type == WelfareCase.BeneficiaryType.PERSON and case.beneficiary_person_id is not None
    if beneficiary and (
        case.beneficiary_person_id == me.person_id
        or has_delegated_authority(
            representative_account=me, represented_person=case.beneficiary_person, family_group=case.family_group,
            department="D15", resource_type="WelfareCase", action="view",
        )
    ):
        acc.level = _higher(acc.level, "full")
        acc.is_beneficiary = case.beneficiary_person_id == me.person_id
    if case.reported_by_id == me.id:
        acc.level = _higher(acc.level, "general")
    if ctx.admin:
        acc.level = _higher(acc.level, "metadata" if case.confidential else "general")
        acc.assign = True
    if acc.level != "full" and has_emergency_access(
        account=me, family_group=case.family_group, department="D15", resource_type="WelfareCase", resource_id=str(case.id)
    ):
        acc.level, acc.via_emergency = "full", True
    return acc


def can_decide(account, case) -> bool:
    """May this person approve or decline the case (§9.1)?"""
    ctx = Ctx(account, case.family_group)
    return bool(ctx.approver and case.owner_id != account.id and case.beneficiary_person_id != account.person_id
                and case.reported_by_id != account.id)


def visible_cases(*, account, family_group, include_archived=False):
    ctx = Ctx(account, family_group)
    if not ctx.member:
        return []
    qs = WelfareCase.objects.filter(family_group=family_group).select_related("category", "owner", "beneficiary_person")
    if not include_archived:
        qs = qs.exclude(status=S.ARCHIVED)
    participations = {
        p.case_id: p for p in CaseParticipant.objects.filter(account=account, removed_at__isnull=True, case__family_group=family_group)
    }
    out = []
    for case in qs:
        acc = access(ctx, case, participations.get(case.id))
        if acc.level:
            out.append((case, acc))
    return out


def get_case(*, account, case_id, family_group, minimum="metadata"):
    try:
        case = WelfareCase.objects.select_related("category", "owner", "beneficiary_person", "reported_by").get(
            id=case_id, family_group=family_group
        )
    except (WelfareCase.DoesNotExist, ValueError) as exc:
        raise PermissionDeniedError("Case not found.") from exc
    acc = access(Ctx(account, family_group), case)
    if acc.level is None:
        raise PermissionDeniedError("Case not found.")
    if not acc.at_least(minimum):
        raise PermissionDeniedError("You don't have access to that part of the case.")
    if acc.via_emergency and minimum == "full":
        # Every emergency read is recorded (§22.2).
        _log(case, account, "viewed_under_emergency_access", via_emergency=True)
    return case, acc


# ---- history -------------------------------------------------------------------------


def _log(case, actor, action, *, from_status="", to_status="", reason="", via_emergency=False):
    CaseEvent.objects.create(
        case=case, actor=actor, action=action, from_status=from_status, to_status=to_status,
        reason=reason, via_emergency_access=via_emergency,
    )
    # The audit record names the case and what happened, never its content (§23).
    record_audit(
        department="D15", action=f"welfare_case.{action}",
        summary=f"Welfare case {case.reference}: {action.replace('_', ' ')}",
        actor=actor, family_group=case.family_group, object_type="WelfareCase", object_id=str(case.id),
        after={"from": from_status, "to": to_status} if to_status else None,
    )


def _notify(account, case, title):
    from apps.platform.notifications.services import create_notification

    if account is not None:
        create_notification(
            recipient=account, department="D15", title=title, family_group=case.family_group,
            locked_preview="Welfare update", source_object_type="WelfareCase", source_object_id=str(case.id),
        )


# ---- creation and editing ------------------------------------------------------------


def _next_reference(family_group) -> str:
    year = timezone.localdate().year
    prefix = f"WC-{year}-"
    last = (
        WelfareCase.objects.filter(family_group=family_group, reference__startswith=prefix)
        .order_by("-reference").values_list("reference", flat=True).first()
    )
    number = int(last.rsplit("-", 1)[1]) + 1 if last else 1
    return f"{prefix}{number:04d}"


def _category(category_id, family_group):
    from django.db.models import Q

    try:
        return WelfareCategory.objects.get(Q(family_group__isnull=True) | Q(family_group=family_group), id=category_id, is_archived=False)
    except Exception as exc:
        raise ValidationPlatformError("Unknown welfare category.") from exc


def create_case(
    *,
    account,
    family_group,
    category_id,
    summary: str,
    beneficiary_type: str = WelfareCase.BeneficiaryType.PERSON,
    beneficiary_person=None,
    beneficiary_branch=None,
    beneficiary_description: str = "",
    details: str = "",
    immediate_needs: str = "",
    requested_assistance: str = "",
    urgency: str = WelfareCase.Urgency.ROUTINE,
    confidential: bool = False,
    reporting_basis: str = "",
    submit: bool = True,
) -> WelfareCase:
    ctx = Ctx(account, family_group)
    if not ctx.member:
        raise PermissionDeniedError("You are not a member of this family group.")
    summary = (summary or "").strip()
    if not summary:
        raise ValidationPlatformError("Give a short summary.")
    try:
        btype = WelfareCase.BeneficiaryType(beneficiary_type).value
        urgency = WelfareCase.Urgency(urgency or WelfareCase.Urgency.ROUTINE).value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown beneficiary type or urgency.") from exc
    if btype == WelfareCase.BeneficiaryType.PERSON:
        beneficiary_person = beneficiary_person or account.person
        if not has_active_membership(person=beneficiary_person, family_group=family_group):
            raise ValidationPlatformError("The beneficiary must be a member of this family group.")
        beneficiary_branch = None
    elif btype == WelfareCase.BeneficiaryType.BRANCH:
        if beneficiary_branch is None or beneficiary_branch.family_group_id != family_group.id:
            raise ValidationPlatformError("Choose a branch of this family group.")
        beneficiary_person = None
    else:
        beneficiary_person = beneficiary_branch = None
        if not (beneficiary_description or "").strip():
            raise ValidationPlatformError("Say who the case is for.")
    for_someone_else = not (btype == WelfareCase.BeneficiaryType.PERSON and beneficiary_person.id == account.person_id)
    if for_someone_else and not (reporting_basis or "").strip():
        # §5.1: someone raising a case for another person records why.
        raise ValidationPlatformError("Explain why you are raising this case for someone else.")
    category = _category(category_id, family_group)
    for attempt in range(3):
        try:
            with transaction.atomic():
                case = WelfareCase.objects.create(
                    family_group=family_group, reference=_next_reference(family_group), category=category,
                    beneficiary_type=btype, beneficiary_person=beneficiary_person, beneficiary_branch=beneficiary_branch,
                    beneficiary_description=(beneficiary_description or "").strip()[:255],
                    summary=summary[:255], details=details or "", immediate_needs=immediate_needs or "",
                    requested_assistance=requested_assistance or "", urgency=urgency, confidential=bool(confidential),
                    reported_by=account, reporting_basis=(reporting_basis or "").strip(),
                    consent=WelfareCase.Consent.GIVEN if not for_someone_else else WelfareCase.Consent.NOT_YET_SOUGHT,
                )
            break
        except IntegrityError:
            if attempt == 2:
                raise
    _log(case, account, "created", to_status=case.status)
    if submit:
        change_status(account=account, case=case, status=S.SUBMITTED)
    return case


EDITABLE = {"summary", "details", "immediate_needs", "requested_assistance", "urgency", "follow_up_on", "confidential"}


def update_case(*, account, case, changes: dict) -> WelfareCase:
    acc = access(Ctx(account, case.family_group), case)
    if not acc.manage:
        raise PermissionDeniedError("You can't change this case.")
    if case.status == S.ARCHIVED:
        raise ValidationPlatformError("This case is archived.")
    changed = []
    for field in EDITABLE & set(changes):
        value = changes[field]
        if field == "summary":
            value = (value or "").strip()[:255]
            if not value:
                raise ValidationPlatformError("Give a short summary.")
        elif field == "urgency":
            try:
                value = WelfareCase.Urgency(value).value
            except ValueError as exc:
                raise ValidationPlatformError("Unknown urgency.") from exc
        elif field == "confidential":
            value = bool(value)
        elif field != "follow_up_on":
            value = value or ""
        if getattr(case, field) != value:
            setattr(case, field, value)
            changed.append(field)
    if "category_id" in changes:
        case.category = _category(changes["category_id"], case.family_group)
        changed.append("category")
    if changed:
        case.save()
        # Names of changed fields only, never their content.
        _log(case, account, "updated", reason=", ".join(sorted(changed)))
    return case


def record_consent(*, account, case, consent: str, note: str = "") -> WelfareCase:
    acc = access(Ctx(account, case.family_group), case)
    if not (acc.manage or acc.is_beneficiary):
        raise PermissionDeniedError("You can't record consent on this case.")
    try:
        consent = WelfareCase.Consent(consent).value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown consent value.") from exc
    old = case.consent
    case.consent, case.consent_note = consent, (note or "").strip()
    case.save(update_fields=["consent", "consent_note", "updated_at"])
    _log(case, account, "consent_recorded", reason=f"{old} -> {consent}")
    return case


# ---- lifecycle ---------------------------------------------------------------------------


def change_status(*, account, case, status: str, reason: str = "", outcome: str = "") -> WelfareCase:
    ctx = Ctx(account, case.family_group)
    acc = access(ctx, case)
    try:
        status = S(status).value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown status.") from exc
    old = case.status
    allowed = set(TRANSITIONS.get(old, set()))
    if case.urgency == WelfareCase.Urgency.EMERGENCY and old in EMERGENCY_FAST_PATH:
        # §5.3: immediate safety measures don't wait for every administrative step.
        allowed.add(S.ASSISTANCE_IN_PROGRESS)
    if status not in allowed:
        raise ValidationPlatformError(f"A case can't go from {old} to {status}.")

    is_reporter = case.reported_by_id == account.id
    if status == S.SUBMITTED:
        if not is_reporter:
            raise PermissionDeniedError("Only the person who raised the case can submit it.")
    elif status == S.WITHDRAWN:
        if not (acc.manage or is_reporter or acc.is_beneficiary):
            raise PermissionDeniedError("You can't withdraw this case.")
    elif status == S.APPROVED or (status == S.DECLINED and case.status == S.AWAITING_APPROVAL and not acc.manage):
        # §9.1 separation of duties: approval needs its own permission, and
        # neither the case owner nor the beneficiary approves. The approver may
        # also decline what they're asked to decide.
        if not ctx.approver:
            raise PermissionDeniedError("Approving needs the welfare approval permission.")
        if case.owner_id == account.id or case.beneficiary_person_id == account.person_id or is_reporter:
            raise PermissionDeniedError("The case owner, the beneficiary and the reporter can't approve it.")
        if acc.level is None:
            raise PermissionDeniedError("Case not found.")
    elif not acc.manage:
        # Emergency access is read-only: it never gives "manage" (§22.2).
        raise PermissionDeniedError("You can't change this case's status.")

    if status in NEEDS_OWNER and case.owner_id is None:
        raise ValidationPlatformError("Assign an accountable case owner first.")
    reason = (reason or "").strip()
    if status in NEEDS_REASON and not reason and not (status == S.WITHDRAWN and is_reporter):
        raise ValidationPlatformError(f"Give a reason for {status.replace('_', ' ')}.")
    if status == S.RESOLVED:
        outcome = (outcome or "").strip()
        if not outcome:
            raise ValidationPlatformError("Record the outcome when resolving a case.")
        case.outcome = outcome
    if status in {S.DECLINED, S.WITHDRAWN, S.INELIGIBLE, S.RESOLVED}:
        case.closure_reason = reason or outcome
    with transaction.atomic():
        case.status = status
        case.save()
        _log(case, account, "status_changed", from_status=old, to_status=status, reason=reason, via_emergency=acc.via_emergency)
    if status == S.SUBMITTED:
        _after_submit(case)
    elif case.beneficiary_person_id and old != status and not case.confidential:
        beneficiary = getattr(case.beneficiary_person, "account", None)
        if beneficiary and beneficiary.id != account.id:
            _notify(beneficiary, case, f"Welfare case {case.reference} is now {case.get_status_display().lower()}")
    return case


def _after_submit(case):
    """Tell welfare officers a case needs triage (never the details), and the
    beneficiary that a case exists for them where that is safe (§5.1)."""
    from apps.platform.authz.models import RoleAssignment

    officers = RoleAssignment.objects.filter(
        family_group=case.family_group, role__permissions__code=PERM_OFFICER, is_archived=False
    ).select_related("account").distinct()
    seen = set()
    for ra in officers:
        if ra.account_id in seen or ra.account_id == case.reported_by_id:
            continue
        seen.add(ra.account_id)
        if case.confidential:
            continue  # officers see confidential cases only once assigned
        _notify(ra.account, case, f"New welfare case {case.reference} needs review" + (" (EMERGENCY)" if case.urgency == "emergency" else ""))
    if case.beneficiary_person_id and not case.confidential:
        beneficiary = getattr(case.beneficiary_person, "account", None)
        if beneficiary and beneficiary.id != case.reported_by_id:
            _notify(beneficiary, case, f"A welfare case ({case.reference}) has been raised to support you")


def set_archived(*, account, case, archived: bool) -> WelfareCase:
    acc = access(Ctx(account, case.family_group), case)
    if not acc.manage:
        raise PermissionDeniedError("You can't change this case.")
    if archived:
        if case.status not in CLOSED:
            raise ValidationPlatformError("Only closed cases can be archived.")
        case.status_before_archive, old, case.status = case.status, case.status, S.ARCHIVED
    else:
        if case.status != S.ARCHIVED:
            raise ValidationPlatformError("This case isn't archived.")
        old, case.status, case.status_before_archive = case.status, case.status_before_archive or S.RESOLVED, ""
    case.save()
    _log(case, account, "archived" if archived else "restored", from_status=old, to_status=case.status)
    return case


# ---- ownership and participants -------------------------------------------------------


def assign_owner(*, account, case, owner, reason: str = "") -> WelfareCase:
    ctx = Ctx(account, case.family_group)
    acc = access(ctx, case)
    if not acc.assign:
        raise PermissionDeniedError("You can't assign this case.")
    if not has_active_membership(person=owner.person, family_group=case.family_group):
        raise ValidationPlatformError("The owner must be a member of this family group.")
    if not has_permission(account=owner, family_group=case.family_group, permission_code=PERM_OFFICER):
        raise ValidationPlatformError("Case owners must be welfare officers.")
    if case.beneficiary_person_id and owner.person_id == case.beneficiary_person_id:
        raise ValidationPlatformError("A beneficiary can't own their own case.")
    old = case.owner.username if case.owner_id else None
    case.owner = owner
    case.save(update_fields=["owner", "updated_at"])
    _log(case, account, "owner_assigned", reason=(reason or "").strip() or f"{old} -> {owner.username}")
    _notify(owner, case, f"You are the case owner for welfare case {case.reference}")
    return case


def add_participant(*, account, case, participant, access_level: str = "general", role: str = "contributor"):
    acc = access(Ctx(account, case.family_group), case)
    if not acc.manage or acc.via_emergency:
        raise PermissionDeniedError("You can't change who is on this case.")
    if not has_active_membership(person=participant.person, family_group=case.family_group):
        raise ValidationPlatformError("Participants must be members of this family group.")
    try:
        access_level = CaseParticipant.Access(access_level).value
        role = CaseParticipant.Role(role).value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown access level or role.") from exc
    row, _ = CaseParticipant.objects.update_or_create(
        case=case, account=participant,
        defaults={"access": access_level, "role": role, "added_by": account, "removed_at": None},
    )
    _log(case, account, "participant_added", reason=f"{participant.username}: {role}, {access_level}")
    return row


def remove_participant(*, account, case, participant_id):
    acc = access(Ctx(account, case.family_group), case)
    if not acc.manage:
        raise PermissionDeniedError("You can't change who is on this case.")
    row = case.participants.filter(id=participant_id, removed_at__isnull=True).select_related("account").first()
    if row is None:
        raise ValidationPlatformError("Participant not found.")
    row.removed_at = timezone.now()
    row.save(update_fields=["removed_at", "updated_at"])
    _log(case, account, "participant_removed", reason=row.account.username)


# ---- notes ---------------------------------------------------------------------------------


def add_note(*, account, case, text: str, source: str = CaseNote.Source.OBSERVATION, source_detail: str = "",
             internal: bool = False, corrects=None) -> CaseNote:
    acc = access(Ctx(account, case.family_group), case)
    if not acc.at_least("full"):
        raise PermissionDeniedError("You can't add notes to this case.")
    text = (text or "").strip()
    if not text:
        raise ValidationPlatformError("A note can't be empty.")
    try:
        source = CaseNote.Source(source).value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown note source.") from exc
    if acc.is_beneficiary and not acc.internal_notes:
        source, internal = CaseNote.Source.BENEFICIARY, False  # beneficiaries add their own account
    if internal and not acc.internal_notes:
        raise PermissionDeniedError("You can't add internal notes.")
    if source == CaseNote.Source.VERIFIED and not (source_detail or "").strip():
        raise ValidationPlatformError("Say what verified it.")
    if corrects is not None and corrects.case_id != case.id:
        raise ValidationPlatformError("You can only correct a note on the same case.")
    note = CaseNote.objects.create(
        case=case, author=account, text=text, source=source, source_detail=(source_detail or "").strip()[:255],
        internal=bool(internal), corrects=corrects,
    )
    _log(case, account, "note_corrected" if corrects else "note_added", via_emergency=acc.via_emergency)
    return note


def visible_notes(*, acc: Access, case):
    notes = case.notes.select_related("author")
    if not acc.internal_notes:
        notes = notes.filter(internal=False)
    return list(notes)
