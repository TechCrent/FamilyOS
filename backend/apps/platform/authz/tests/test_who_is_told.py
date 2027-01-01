"""Notices that ask someone to act go to everyone who can act now, the console included, and to nobody else."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.families import services as families
from apps.platform.authn import recovery
from apps.platform.authz.models import DirectPermissionGrant, Permission, Role, RoleAssignment
from apps.platform.notifications.models import Notification

from .test_private_access import _console, _member

pytestmark = pytest.mark.django_db


def _role(account, family_group, code, **dates):
    perm, _ = Permission.objects.get_or_create(code=code, defaults={"name": code, "department": "D02"})
    role, _ = Role.objects.get_or_create(family_group=family_group, code=f"r-{code}", defaults={"name": code})
    role.permissions.add(perm)
    return RoleAssignment.objects.create(account=account, family_group=family_group, role=role, **dates)


def test_the_console_is_told_and_an_ended_role_is_not(account, membership, family_group):
    console = _console(_member(family_group, "kojo", "Kojo Steward").person)
    now_in, before = _member(family_group, "esi", "Esi Now"), _member(family_group, "yaw", "Yaw Before")
    _role(now_in, family_group, families.PERM_MANAGE)
    _role(before, family_group, families.PERM_MANAGE, valid_until=timezone.now() - datetime.timedelta(days=1))
    families._notify_managers(family_group, account, "A change is waiting", "Please look")
    told = set(Notification.objects.filter(title="A change is waiting").values_list("recipient__username", flat=True))
    assert told == {"esi", console.username}


def test_nobody_is_asked_to_check_themselves_under_their_other_account(account, membership, family_group):
    steward = _member(family_group, "kojo", "Kojo Steward")
    console = _console(steward.person)
    _role(steward, family_group, recovery.PERM_ASSIST)
    assert {a.username for a in recovery.officers(family_group)} >= {"kojo", console.username}
    assert recovery.officers(family_group, exclude=[steward]) == []


def test_a_permission_given_directly_counts(account, membership, family_group):
    esi = _member(family_group, "esi", "Esi Now")
    perm, _ = Permission.objects.get_or_create(code=recovery.PERM_ASSIST, defaults={"name": "x", "department": "D01"})
    DirectPermissionGrant.objects.create(account=esi, family_group=family_group, permission=perm)
    assert esi in recovery.officers(family_group)
