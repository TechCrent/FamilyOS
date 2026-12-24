import pytest

from apps.platform.authz.services import has_permission, require_permission
from apps.platform.common.exceptions import PermissionDeniedError
from apps.departments.families.models import FamilyMembership


@pytest.mark.django_db
def test_permission_requires_active_membership(
    account,
    family_group,
    other_family,
    membership,
    role_assignment,
    permission_view_members,
):
    assert has_permission(
        account=account,
        family_group=family_group,
        permission_code="d02.members.view",
    )
    # Same account, other family: no membership => no access
    assert not has_permission(
        account=account,
        family_group=other_family,
        permission_code="d02.members.view",
    )


@pytest.mark.django_db
def test_technical_staff_does_not_imply_family_access(
    account, family_group, permission_view_members
):
    account.is_staff = True
    account.is_superuser = True
    account.save()
    # No membership and no role assignment
    assert not has_permission(
        account=account,
        family_group=family_group,
        permission_code="d02.members.view",
    )


@pytest.mark.django_db
def test_require_permission_raises(
    account, family_group, membership, role_assignment
):
    require_permission(
        account=account,
        family_group=family_group,
        permission_code="d02.members.view",
    )
    with pytest.raises(PermissionDeniedError):
        require_permission(
            account=account,
            family_group=family_group,
            permission_code="d07.finance.view_all",
        )


@pytest.mark.django_db
def test_inactive_membership_blocks_access(
    account, family_group, membership, role_assignment
):
    membership.status = FamilyMembership.MembershipStatus.SUSPENDED
    membership.save()
    assert not has_permission(
        account=account,
        family_group=family_group,
        permission_code="d02.members.view",
    )
