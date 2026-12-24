"""D15 visibility. Welfare cases are never put in search or the activity feed.

Stage 3 checks live here and every new view calls them. A hidden record is a
404: callers learn nothing about another family's cases, a confidential case,
or a safeguarding concern they are not allowed to see.
"""

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from rest_framework import status

from apps.platform.authz.record_visibility import register, valid_uuids
from apps.platform.authz.services import has_active_membership, has_permission
from apps.platform.common.exceptions import PlatformError

from .models import (
    Assessment,
    AssessmentTemplate,
    BereavementSupport,
    CareArrangement,
    EligibilityRule,
    SafeguardingConcern,
    Volunteer,
    VolunteerAssignment,
    WelfareCase,
)
from .services import Ctx, access

# Separate from case handling. A welfare officer does not receive this.
PERM_SAFEGUARDING = "d15.safeguarding.manage"


class RecordHidden(PlatformError):
    """The caller must not be able to tell whether the record exists."""

    code = "not_found"
    status_code = status.HTTP_404_NOT_FOUND


@register("WelfareCase")
def visible_cases(*, account, family_group, object_ids):
    ctx = Ctx(account, family_group)
    cases = WelfareCase.objects.filter(family_group=family_group, id__in=valid_uuids(object_ids))
    return [str(c.id) for c in cases if access(ctx, c).level]


def _ctx(account, family_group) -> Ctx:
    return Ctx(account, family_group)


def is_officer(account, family_group) -> bool:
    return bool(_ctx(account, family_group).officer)


def has_safeguarding(account, family_group) -> bool:
    ctx = _ctx(account, family_group)
    return bool(
        ctx.member
        and has_permission(account=account, family_group=family_group, permission_code=PERM_SAFEGUARDING)
    )


def my_permissions(account, family_group) -> dict:
    ctx = _ctx(account, family_group)
    return {
        "officer": bool(ctx.officer),
        "approve": bool(ctx.approver),
        "administer": bool(ctx.admin),
        "safeguarding": has_safeguarding(account, family_group),
    }


def require_member(account, family_group) -> Ctx:
    ctx = _ctx(account, family_group)
    if not ctx.member:
        raise RecordHidden("Not found.")
    return ctx


def require_officer(account, family_group) -> Ctx:
    ctx = require_member(account, family_group)
    if not ctx.officer:
        raise RecordHidden("Not found.")
    return ctx


def case_access(account, case):
    return access(_ctx(account, case.family_group), case)


def require_case(account, family_group, case_id, *, minimum="metadata"):
    try:
        case = WelfareCase.objects.select_related(
            "category", "owner", "beneficiary_person", "reported_by"
        ).get(id=case_id, family_group=family_group)
    except (WelfareCase.DoesNotExist, ValueError, ValidationError) as exc:
        raise RecordHidden("Not found.") from exc
    acc = access(_ctx(account, family_group), case)
    if not acc.at_least(minimum):
        raise RecordHidden("Not found.")
    return case, acc


def can_read_situation(account, case) -> bool:
    """Situation details, not the summary a reporter is given."""
    return case_access(account, case).at_least("full")


def can_write_situation(account, case) -> bool:
    acc = case_access(account, case)
    return acc.at_least("full") and not acc.via_emergency


def can_read_assessment_answers(account, case) -> bool:
    """Answers follow situation details. The beneficiary can read their own.
    A summary-only reporter cannot."""
    acc = case_access(account, case)
    return bool(acc.is_beneficiary or acc.at_least("full"))


def can_record_eligibility(account, case) -> bool:
    """An officer who can see the situation, and who is neither the owner
    nor the beneficiary. The outcome is not an assistance approval."""
    if not is_officer(account, case.family_group) or not can_write_situation(account, case):
        return False
    if case.owner_id == account.id:
        return False
    if case.beneficiary_person_id and case.beneficiary_person_id == account.person_id:
        return False
    return True


def can_see_concern(account, concern: SafeguardingConcern) -> bool:
    if not has_active_membership(person=account.person, family_group=concern.family_group):
        return False
    if concern.recorded_by_id == account.id:
        return True
    return has_safeguarding(account, concern.family_group)


def can_record_concern(account, family_group) -> bool:
    return is_officer(account, family_group) or has_safeguarding(account, family_group)


def can_close_concern(account, concern: SafeguardingConcern) -> bool:
    """A second person who holds safeguarding access. The recorder cannot
    close their own concern."""
    return bool(
        concern.status != SafeguardingConcern.Status.CLOSED
        and concern.recorded_by_id != account.id
        and has_safeguarding(account, concern.family_group)
    )


def require_concern(account, family_group, concern_id) -> SafeguardingConcern:
    try:
        concern = SafeguardingConcern.objects.select_related("case", "person", "recorded_by", "closed_by").get(
            id=concern_id, family_group=family_group
        )
    except (SafeguardingConcern.DoesNotExist, ValueError, ValidationError) as exc:
        raise RecordHidden("Not found.") from exc
    if not can_see_concern(account, concern):
        raise RecordHidden("Not found.")
    return concern


def require_template(account, family_group, template_id) -> AssessmentTemplate:
    require_officer(account, family_group)
    try:
        return AssessmentTemplate.objects.get(id=template_id, family_group=family_group)
    except (AssessmentTemplate.DoesNotExist, ValueError, ValidationError) as exc:
        raise RecordHidden("Not found.") from exc


def require_rule(account, family_group, rule_id) -> EligibilityRule:
    require_officer(account, family_group)
    try:
        return EligibilityRule.objects.get(id=rule_id, family_group=family_group)
    except (EligibilityRule.DoesNotExist, ValueError, ValidationError) as exc:
        raise RecordHidden("Not found.") from exc


def can_see_care(account, arrangement: CareArrangement) -> bool:
    """The caregiver sees the arrangement. Everyone else needs situation access.
    Case notes are never part of this check."""
    case = arrangement.case
    if case.family_group_id and arrangement.caregiver_id == account.person_id:
        if has_active_membership(person=account.person, family_group=case.family_group):
            return True
    return can_read_situation(account, case)


def require_care(account, family_group, arrangement_id) -> CareArrangement:
    try:
        row = CareArrangement.objects.select_related("case", "caregiver", "recipient", "consented_by").get(
            id=arrangement_id, case__family_group=family_group
        )
    except (CareArrangement.DoesNotExist, ValueError, ValidationError) as exc:
        raise RecordHidden("Not found.") from exc
    if not can_see_care(account, row):
        raise RecordHidden("Not found.")
    return row


def can_see_bereavement_notes(account, support: BereavementSupport) -> bool:
    """Notes stay with officers who already see internal case notes."""
    acc = case_access(account, support.case)
    return bool(acc.internal_notes and is_officer(account, support.case.family_group))


def can_see_assignment(account, assignment: VolunteerAssignment) -> bool:
    case = assignment.case
    if assignment.volunteer.person_id == account.person_id and has_active_membership(
        person=account.person, family_group=case.family_group
    ):
        return True
    return bool(case_access(account, case).level)


def require_assignment(account, family_group, assignment_id) -> VolunteerAssignment:
    try:
        row = VolunteerAssignment.objects.select_related("volunteer__person", "case").get(
            id=assignment_id, case__family_group=family_group
        )
    except (VolunteerAssignment.DoesNotExist, ValueError, ValidationError) as exc:
        raise RecordHidden("Not found.") from exc
    if not can_see_assignment(account, row):
        raise RecordHidden("Not found.")
    return row


def require_volunteer(account, family_group, volunteer_id) -> Volunteer:
    require_member(account, family_group)
    try:
        row = Volunteer.objects.select_related("person").get(id=volunteer_id, family_group=family_group)
    except (Volunteer.DoesNotExist, ValueError, ValidationError) as exc:
        raise RecordHidden("Not found.") from exc
    if is_officer(account, family_group) or row.person_id == account.person_id:
        return row
    raise RecordHidden("Not found.")


def require_assessment(account, family_group, assessment_id) -> Assessment:
    try:
        row = Assessment.objects.select_related("case", "template", "author").get(
            id=assessment_id, case__family_group=family_group
        )
    except (Assessment.DoesNotExist, ValueError, ValidationError) as exc:
        raise RecordHidden("Not found.") from exc
    if not case_access(account, row.case).at_least("general"):
        raise RecordHidden("Not found.")
    return row


def subject_account(person):
    """The person's login, if they have one. Used so safeguarding never writes to them."""
    if person is None:
        return None
    try:
        return person.account
    except ObjectDoesNotExist:
        return None