"""Delegated authority, emergency access and coming of age.

Implements specs/platform-delegated-authority-and-emergency-access.md:
  §2 DelegatedAuthority, one person acting for another within declared scopes.
  §3 EmergencyAccessGrant, time-boxed, audited break-glass access.
  §4 Minors, adult from the 18th birthday; guardian delegations end then.

Departments decide *who* may act in their area; these functions enforce the
platform-wide rules that every department shares.
"""

from __future__ import annotations

import datetime

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.common.departments import DEPARTMENT_CHOICES
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import DelegatedAuthority, DelegatedAuthorityScope, EmergencyAccessGrant
from .services import has_active_membership, has_permission

ADULT_AGE = 18
GUARDIAN_BASES = {
    DelegatedAuthority.Basis.PARENTAL_AUTHORITY,
    DelegatedAuthority.Basis.LEGAL_GUARDIANSHIP,
}
_DEPARTMENTS = {code for code, _ in DEPARTMENT_CHOICES}

PERM_APPROVE_DELEGATIONS = "d13.delegations.approve"
PERM_REQUEST_EMERGENCY = "d13.emergency_access.request"
PERM_REVIEW_EMERGENCY = "d13.emergency_access.review"


# ---- Age (spec §4) -------------------------------------------------------------


def eighteenth_birthday(person) -> datetime.date | None:
    dob = person.date_of_birth
    if dob is None:
        return None
    try:
        return dob.replace(year=dob.year + ADULT_AGE)
    except ValueError:  # born 29 February: adult from 28 February
        return dob.replace(year=dob.year + ADULT_AGE, day=28)


def is_minor(person, on: datetime.date | None = None) -> bool:
    """True if the person is under 18 on the given date. A person with no
    recorded date of birth is not treated as a minor (account holders always
    have one, so this only applies to people without accounts)."""
    birthday = eighteenth_birthday(person)
    if birthday is None:
        return False
    return (on or timezone.localdate()) < birthday


def _start_of_day(day: datetime.date) -> datetime.datetime:
    return timezone.make_aware(datetime.datetime.combine(day, datetime.time.min))


def _account_of(person):
    return getattr(person, "account", None) if person is not None else None


# ---- Delegated authority (spec §2) ---------------------------------------------


def _clean_scopes(scopes) -> list[dict]:
    if not scopes:
        raise ValidationPlatformError("A delegation needs at least one scope.")
    cleaned = []
    for scope in scopes:
        department = (scope.get("department") or "").strip().upper()
        resource_type = (scope.get("resource_type") or "").strip()
        actions = scope.get("permitted_actions") or []
        if department not in _DEPARTMENTS:
            raise ValidationPlatformError(f"Unknown department '{department}'.")
        if not resource_type:
            raise ValidationPlatformError("Each scope needs a resource_type.")
        if not isinstance(actions, list) or not actions or not all(
            isinstance(a, str) and a.strip() for a in actions
        ):
            raise ValidationPlatformError("Each scope needs a list of permitted_actions.")
        cleaned.append(
            {
                "department": department,
                "resource_type": resource_type,
                "permitted_actions": sorted({a.strip() for a in actions}),
            }
        )
    return cleaned


@transaction.atomic
def grant_delegation(
    *,
    family_group,
    represented,
    representative,
    basis: str,
    scopes,
    granted_by,
    reason: str = "",
    starts_at=None,
    expires_at=None,
    review_at=None,
    restricted_actions=None,
    may_subdelegate: bool = False,
    evidence=None,
) -> DelegatedAuthority:
    if represented.id == representative.id:
        raise ValidationPlatformError("A person cannot be their own representative.")
    try:
        basis_value = DelegatedAuthority.Basis(basis)
    except ValueError as exc:
        raise ValidationPlatformError("Unknown delegation basis.") from exc
    for person in (represented, representative):
        if not has_active_membership(person=person, family_group=family_group):
            raise ValidationPlatformError(
                "Both people must be active members of this family group."
            )
    if not has_active_membership(person=granted_by.person, family_group=family_group):
        raise PermissionDeniedError("Only members of this family group may grant delegations.")
    cleaned = _clean_scopes(scopes)

    if basis_value in GUARDIAN_BASES:
        # Spec §4.3: guardianship applies to minors only and ends at 18.
        if represented.date_of_birth is None:
            raise ValidationPlatformError(
                "A guardian delegation needs the represented person's date of birth."
            )
        if not is_minor(represented):
            raise ValidationPlatformError(
                "Parental authority and guardianship apply only to people under 18."
            )
        coming_of_age = _start_of_day(eighteenth_birthday(represented))
        if expires_at is None or expires_at > coming_of_age:
            expires_at = coming_of_age

    if expires_at is not None and starts_at is not None and expires_at <= starts_at:
        raise ValidationPlatformError("The delegation must expire after it starts.")

    # The represented adult granting their own delegation is their consent;
    # anything else waits for a separate approver.
    self_granted = (
        _account_of(represented) is not None
        and _account_of(represented).id == granted_by.id
        and not is_minor(represented)
    )
    now = timezone.now()
    delegation = DelegatedAuthority.objects.create(
        family_group=family_group,
        represented=represented,
        representative=representative,
        basis=basis_value.value,
        reason=(reason or "").strip(),
        restricted_actions=list(restricted_actions or []),
        evidence=evidence,
        status=(
            DelegatedAuthority.Status.APPROVED if self_granted else DelegatedAuthority.Status.PENDING
        ),
        starts_at=starts_at,
        expires_at=expires_at,
        review_at=review_at,
        may_subdelegate=may_subdelegate,
        granted_by=granted_by,
        approved_by=granted_by if self_granted else None,
        approved_at=now if self_granted else None,
    )
    for scope in cleaned:
        DelegatedAuthorityScope.objects.create(delegation=delegation, **scope)
    _audit_delegation(delegation, granted_by, "granted", {"scopes": cleaned})
    return delegation


def _audit_delegation(delegation, actor, verb, extra=None):
    record_audit(
        department="D13",
        action=f"delegation.{verb}",
        summary=f"Delegation {verb}: {delegation.representative} for {delegation.represented}",
        actor=actor,
        family_group=delegation.family_group,
        object_type="DelegatedAuthority",
        object_id=str(delegation.id),
        after={"status": delegation.status, "basis": delegation.basis, **(extra or {})},
    )


def _decide(delegation, actor, approve: bool, reason: str):
    if delegation.status != DelegatedAuthority.Status.PENDING:
        raise ValidationPlatformError("Only a pending delegation can be approved or rejected.")
    if not has_permission(
        account=actor, family_group=delegation.family_group, permission_code=PERM_APPROVE_DELEGATIONS
    ):
        raise PermissionDeniedError("You are not authorised to approve delegations.")
    # Separation of duties: neither the representative nor whoever asked for
    # the delegation may approve it.
    if actor.person_id == delegation.representative_id or actor.id == delegation.granted_by_id:
        raise PermissionDeniedError(
            "The representative and the person who requested a delegation cannot approve it."
        )
    delegation.status = (
        DelegatedAuthority.Status.APPROVED if approve else DelegatedAuthority.Status.REJECTED
    )
    delegation.approved_by = actor
    delegation.approved_at = timezone.now()
    delegation.end_reason = "" if approve else (reason or "").strip()
    delegation.save()
    _audit_delegation(delegation, actor, "approved" if approve else "rejected")
    return delegation


def approve_delegation(*, delegation, actor):
    return _decide(delegation, actor, True, "")


def reject_delegation(*, delegation, actor, reason: str = ""):
    return _decide(delegation, actor, False, reason)


def can_revoke(*, delegation, actor) -> bool:
    """The represented adult, the representative (stepping down), whoever
    granted it, or a delegation approver may revoke."""
    if actor.person_id == delegation.representative_id or actor.id == delegation.granted_by_id:
        return True
    if actor.person_id == delegation.represented_id and not is_minor(delegation.represented):
        return True
    return has_permission(
        account=actor, family_group=delegation.family_group, permission_code=PERM_APPROVE_DELEGATIONS
    )


def revoke_delegation(*, delegation, actor, reason: str):
    if delegation.status not in {
        DelegatedAuthority.Status.PENDING,
        DelegatedAuthority.Status.APPROVED,
    }:
        raise ValidationPlatformError("This delegation has already ended.")
    if not can_revoke(delegation=delegation, actor=actor):
        raise PermissionDeniedError("You are not authorised to revoke this delegation.")
    if not (reason or "").strip():
        raise ValidationPlatformError("A reason is required to revoke a delegation.")
    delegation.status = DelegatedAuthority.Status.REVOKED
    delegation.ended_at = timezone.now()
    delegation.ended_by = actor
    delegation.end_reason = reason.strip()
    delegation.save()
    _audit_delegation(delegation, actor, "revoked", {"reason": delegation.end_reason})
    return delegation


def active_delegations(*, representative_person, represented_person, family_group, at=None):
    at = at or timezone.now()
    return DelegatedAuthority.objects.filter(
        family_group=family_group,
        representative=representative_person,
        represented=represented_person,
        status=DelegatedAuthority.Status.APPROVED,
    ).filter(
        Q(starts_at__isnull=True) | Q(starts_at__lte=at),
        Q(expires_at__isnull=True) | Q(expires_at__gt=at),
    )


def has_delegated_authority(
    *,
    representative_account,
    represented_person,
    family_group,
    department: str,
    resource_type: str,
    action: str,
    at=None,
) -> bool:
    """May this account do `action` on `resource_type` in `department` for the
    represented person, right now? Departments call this before letting a
    representative act."""
    if representative_account is None or not representative_account.is_active:
        return False
    if not has_active_membership(person=representative_account.person, family_group=family_group):
        return False
    at = at or timezone.now()
    department = department.upper()
    denial = f"{department}:{resource_type}:{action}"
    for delegation in active_delegations(
        representative_person=representative_account.person,
        represented_person=represented_person,
        family_group=family_group,
        at=at,
    ).prefetch_related("scopes"):
        # Coming of age takes effect immediately, even before the daily task runs.
        if delegation.basis in GUARDIAN_BASES and not is_minor(
            delegation.represented, on=timezone.localtime(at).date()
        ):
            continue
        if denial in (delegation.restricted_actions or []):
            continue
        for scope in delegation.scopes.all():
            if (
                scope.department == department
                and scope.resource_type == resource_type
                and action in (scope.permitted_actions or [])
            ):
                return True
    return False


# ---- Coming of age (spec §4.4) -------------------------------------------------


def end_guardianship_at_coming_of_age(*, today: datetime.date | None = None) -> int:
    """End every guardian delegation over someone who has turned 18, notify the
    person and their former guardians, and audit it. Run daily."""
    from apps.platform.notifications.services import create_notification

    today = today or timezone.localdate()
    ended = 0
    candidates = DelegatedAuthority.objects.filter(
        basis__in=[b.value for b in GUARDIAN_BASES],
        status__in=[DelegatedAuthority.Status.PENDING, DelegatedAuthority.Status.APPROVED],
        represented__date_of_birth__isnull=False,
    ).select_related("represented", "representative", "family_group")
    for delegation in candidates:
        if is_minor(delegation.represented, on=today):
            continue
        delegation.status = DelegatedAuthority.Status.ENDED
        delegation.ended_at = timezone.now()
        delegation.end_reason = "Coming of age: the represented person turned 18."
        delegation.save()
        _audit_delegation(delegation, None, "ended_coming_of_age")
        recipients = {
            _account_of(delegation.represented): (
                "You are now an adult account",
                "You turned 18. Your account now has full adult rights, and guardian "
                "access to your records has ended.",
            ),
            _account_of(delegation.representative): (
                "Guardian access ended",
                f"{delegation.represented.display_name} turned 18. Your guardian access "
                "to their records has ended.",
            ),
        }
        for account, (title, body) in recipients.items():
            if account is not None:
                create_notification(
                    recipient=account,
                    department="D13",
                    title=title,
                    body=body,
                    family_group=delegation.family_group,
                    locked_preview="Account update",
                )
        ended += 1
    return ended


# ---- Emergency access (spec §3) ------------------------------------------------


def _max_duration() -> datetime.timedelta:
    return datetime.timedelta(hours=getattr(settings, "EMERGENCY_ACCESS_MAX_HOURS", 24))


@transaction.atomic
def request_emergency_access(
    *,
    family_group,
    account,
    department: str,
    resource_type: str,
    justification: str,
    verification_method: str,
    duration: datetime.timedelta,
    resource_id: str = "",
    notify=None,
) -> EmergencyAccessGrant:
    """Grant time-boxed break-glass access. Only accounts explicitly given the
    emergency-access permission may use it: no role (family leadership,
    technical administration) receives it automatically."""
    if not has_permission(
        account=account, family_group=family_group, permission_code=PERM_REQUEST_EMERGENCY
    ):
        raise PermissionDeniedError("You are not authorised to use emergency access.")
    department = (department or "").strip().upper()
    if department not in _DEPARTMENTS:
        raise ValidationPlatformError(f"Unknown department '{department}'.")
    if not (resource_type or "").strip():
        raise ValidationPlatformError("resource_type is required.")
    if not (justification or "").strip():
        raise ValidationPlatformError("Emergency access requires a justification.")
    if not (verification_method or "").strip():
        raise ValidationPlatformError("Record how identity and authority were verified.")
    if duration <= datetime.timedelta(0):
        raise ValidationPlatformError("Duration must be positive.")
    if duration > _max_duration():
        raise ValidationPlatformError(
            f"Emergency access is limited to {_max_duration()} at a time."
        )

    now = timezone.now()
    grant = EmergencyAccessGrant.objects.create(
        family_group=family_group,
        requested_by=account,
        department=department,
        resource_type=resource_type.strip(),
        resource_id=(resource_id or "").strip(),
        justification=justification.strip(),
        verification_method=verification_method.strip(),
        starts_at=now,
        expires_at=now + duration,
    )
    # Audited at the moment of grant (spec §3.2), not only on review.
    grant.audit_record = record_audit(
        department="D13",
        action="emergency_access.granted",
        summary=f"Emergency access to {department} {resource_type} by {account.username}",
        actor=account,
        family_group=family_group,
        object_type="EmergencyAccessGrant",
        object_id=str(grant.id),
        after={
            "department": department,
            "resource_type": grant.resource_type,
            "resource_id": grant.resource_id,
            "justification": grant.justification,
            "verification_method": grant.verification_method,
            "expires_at": grant.expires_at.isoformat(),
        },
    )
    grant.save(update_fields=["audit_record", "updated_at"])

    from apps.platform.notifications.models import Notification
    from apps.platform.notifications.services import create_notification

    for recipient in notify or []:
        if recipient is not None and recipient.id != account.id:
            create_notification(
                recipient=recipient,
                department="D13",
                title="Emergency access used",
                body=(
                    f"{account.username} used emergency access to {department} "
                    f"{grant.resource_type} until {grant.expires_at:%d %b %Y %H:%M}. "
                    f"Reason: {grant.justification}"
                ),
                family_group=family_group,
                priority=Notification.Priority.URGENT,
                locked_preview="Security notice",
            )
    return grant


def has_emergency_access(
    *, account, family_group, department: str, resource_type: str, resource_id: str = "", at=None
) -> bool:
    at = at or timezone.now()
    qs = EmergencyAccessGrant.objects.filter(
        family_group=family_group,
        requested_by=account,
        department=department.upper(),
        resource_type=resource_type,
        revoked_at__isnull=True,
        starts_at__lte=at,
        expires_at__gt=at,
    )
    if not resource_id:
        return qs.exists()
    # A grant that came from a private-access request opens only what the member chose to share. Its own resource_id is
    # blank when they were asked for a whole area, so the request decides, never the blank.
    if qs.filter(private_access_requests__isnull=True).filter(Q(resource_id="") | Q(resource_id=str(resource_id))).exists():
        return True
    if not qs.filter(private_access_requests__isnull=False).exists():
        return False
    from .private_access import granted_object_ids

    return bool(granted_object_ids(account=account, family_group=family_group, object_type=resource_type, object_ids=[resource_id]))


def revoke_emergency_access(*, grant, actor):
    if grant.revoked_at is not None:
        raise ValidationPlatformError("This emergency access has already been revoked.")
    if actor.id != grant.requested_by_id and not has_permission(
        account=actor, family_group=grant.family_group, permission_code=PERM_REVIEW_EMERGENCY
    ):
        raise PermissionDeniedError("You are not authorised to revoke this emergency access.")
    grant.revoked_at = timezone.now()
    grant.revoked_by = actor
    grant.save(update_fields=["revoked_at", "revoked_by", "updated_at"])
    record_audit(
        department="D13",
        action="emergency_access.revoked",
        summary=f"Emergency access revoked by {actor.username}",
        actor=actor,
        family_group=grant.family_group,
        object_type="EmergencyAccessGrant",
        object_id=str(grant.id),
    )
    return grant


def review_emergency_access(*, grant, reviewer, outcome: str, notes: str = ""):
    if grant.reviewed_at is not None:
        raise ValidationPlatformError("This emergency access has already been reviewed.")
    if not has_permission(
        account=reviewer, family_group=grant.family_group, permission_code=PERM_REVIEW_EMERGENCY
    ):
        raise PermissionDeniedError("You are not authorised to review emergency access.")
    if reviewer.id == grant.requested_by_id:
        raise PermissionDeniedError("You cannot review your own emergency access.")
    try:
        outcome_value = EmergencyAccessGrant.ReviewOutcome(outcome)
    except ValueError as exc:
        raise ValidationPlatformError("Outcome must be 'appropriate' or 'inappropriate'.") from exc
    if outcome_value == EmergencyAccessGrant.ReviewOutcome.INAPPROPRIATE and not (notes or "").strip():
        raise ValidationPlatformError("Explain why the access was inappropriate.")
    grant.reviewed_at = timezone.now()
    grant.reviewed_by = reviewer
    grant.review_outcome = outcome_value.value
    grant.review_notes = (notes or "").strip()
    grant.save()
    record_audit(
        department="D13",
        action="emergency_access.reviewed",
        summary=f"Emergency access reviewed: {outcome_value.value}",
        actor=reviewer,
        family_group=grant.family_group,
        object_type="EmergencyAccessGrant",
        object_id=str(grant.id),
        after={"outcome": outcome_value.value, "notes": grant.review_notes},
    )
    return grant


def outstanding_reviews(*, family_group):
    """Every grant that still needs its retrospective review, active or not."""
    return EmergencyAccessGrant.objects.filter(family_group=family_group, reviewed_at__isnull=True)
