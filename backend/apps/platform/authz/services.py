"""Backend permission evaluation."""

from __future__ import annotations

from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError
from apps.departments.families.models import FamilyMembership

from .models import DirectPermissionGrant, RoleAssignment


def user_permission_codes(*, account, family_group) -> set[str]:
    from apps.platform.common.request_cache import remembered

    key = ("permission_codes", getattr(account, "pk", None), getattr(family_group, "pk", None))
    return set(remembered(key, lambda: _permission_codes(account=account, family_group=family_group)))


def _permission_codes(*, account, family_group) -> set[str]:
    now = timezone.now()
    codes: set[str] = set()

    assignments = (
        RoleAssignment.objects.filter(
            account=account,
            family_group=family_group,
            is_archived=False,
        )
        .filter(models_Q_valid(now))
        .select_related("role")
        .prefetch_related("role__permissions")
    )
    for assignment in assignments:
        for permission in assignment.role.permissions.all():
            codes.add(permission.code)

    grants = DirectPermissionGrant.objects.filter(
        account=account,
        family_group=family_group,
        is_archived=False,
    ).filter(models_Q_valid_until(now)).select_related("permission")
    for grant in grants:
        codes.add(grant.permission.code)
    return codes


def models_Q_valid(now):
    from django.db.models import Q

    return (Q(valid_from__isnull=True) | Q(valid_from__lte=now)) & (
        Q(valid_until__isnull=True) | Q(valid_until__gte=now)
    )


def models_Q_valid_until(now):
    from django.db.models import Q

    return Q(valid_until__isnull=True) | Q(valid_until__gte=now)


def has_active_membership(*, person, family_group) -> bool:
    from apps.platform.common.request_cache import remembered

    key = ("active_membership", getattr(person, "pk", None), getattr(family_group, "pk", None))
    return remembered(key, lambda: _has_active_membership(person=person, family_group=family_group))


def _has_active_membership(*, person, family_group) -> bool:
    from apps.surfaces.console import is_console_person

    if family_group is not None and is_console_person(person) and not family_group.is_archived:
        # ADR 0003: the console manages every family as a virtual member. It has
        # no membership row, so it never appears among a family's members, and
        # its powers are only CONSOLE_MANAGER_CODES (see has_permission). Rules
        # that open family-shared records to members open them to the console;
        # private records stay closed because the console owns none of them.
        return True
    return FamilyMembership.objects.filter(
        person=person,
        family_group=family_group,
        status=FamilyMembership.MembershipStatus.ACTIVE,
        is_archived=False,
    ).exists()


def has_permission(*, account, family_group, permission_code: str) -> bool:
    if not account or not account.is_active:
        return False
    from apps.surfaces.console import CONSOLE_MANAGER_CODES, manages_family

    if manages_family(account, family_group):
        if permission_code in CONSOLE_MANAGER_CODES:
            return True
        # Private records open to the console only record by record, and only the member's own; never through a department-wide permission.
        return False
    # Technical operators do not automatically receive family-content authority.
    if not has_active_membership(person=account.person, family_group=family_group):
        return False
    return permission_code in user_permission_codes(account=account, family_group=family_group)


def require_permission(*, account, family_group, permission_code: str) -> None:
    if not has_permission(
        account=account, family_group=family_group, permission_code=permission_code
    ):
        raise PermissionDeniedError(
            "You are not authorised to perform this operation.",
            details={
                "permission": permission_code,
                "family_group_id": str(family_group.id) if family_group else None,
            },
        )
