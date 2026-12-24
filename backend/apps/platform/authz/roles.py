"""Roles, defined and granted from the console.

The console holder defines a family's roles from the permission catalogue and grants them to named family
members. Every change asks for the holder's password and a reason, is written to the audit trail, and the
member is told. The console itself never holds a role: its own powers stay CONSOLE_MANAGER_CODES.
"""

from __future__ import annotations

import re

from django.db import transaction
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .catalogue import SENSITIVE_CODES
from .models import Permission, Role, RoleAssignment


def _guard(holder, password, request):
    from apps.platform.authn.services import _require_authorised_session, _require_console_holder, _require_password

    _require_console_holder(holder)
    _require_authorised_session(request)
    _require_password(holder, password, request)


def _reason(value) -> str:
    text = (value or "").strip()
    if len(text) < 5:
        raise ValidationPlatformError("Say why, in a few words.")
    return text[:2000]


def _audit(holder, family_group, action, summary, obj_type, obj_id, before=None, after=None):
    record_audit(department="D13", action=f"authz.role_{action}", summary=summary, actor=holder, family_group=family_group,
                 object_type=obj_type, object_id=str(obj_id), before=before, after=after)


def _tell(account, title, body):
    from apps.platform.notifications.models import Notification
    from apps.platform.notifications.services import create_notification

    create_notification(recipient=account, department="D13", tag=Notification.Tag.SECURITY, priority="high",
                        title=title[:255], body=body, locked_preview="Your roles changed",
                        source_object_type="UserAccount", source_object_id=str(account.id))


def sensitive_codes() -> set[str]:
    """The catalogue's sensitive codes plus any flagged in the database: one rule for the screen and the checks."""
    return set(SENSITIVE_CODES) | set(Permission.objects.filter(is_sensitive=True).values_list("code", flat=True))


def catalogue() -> list[dict]:
    sensitive = sensitive_codes()
    return [{"code": p.code, "name": p.name, "department": p.department, "sensitive": p.code in sensitive}
            for p in Permission.objects.order_by("department", "code")]


def _active(qs):
    now = timezone.now()
    from django.db.models import Q

    return qs.filter(is_archived=False).filter(Q(valid_from__isnull=True) | Q(valid_from__lte=now)).filter(
        Q(valid_until__isnull=True) | Q(valid_until__gt=now))


def _holder_dict(a: RoleAssignment) -> dict:
    from apps.surfaces.console import name_of

    return {"id": str(a.id), "username": a.account.username, "name": name_of(a.account), "person_id": str(a.account.person_id),
            "since": a.created_at, "until": a.valid_until, "reason": a.reason,
            "granted_by": a.granted_by.username if a.granted_by_id else None}


def role_dict(role: Role) -> dict:
    codes = sorted(role.permissions.values_list("code", flat=True))
    holders = _active(role.assignments.select_related("account", "granted_by")).order_by("created_at")
    return {"id": str(role.id), "code": role.code, "name": role.name, "description": role.description,
            "permissions": codes, "sensitive": sorted(set(codes) & sensitive_codes()), "is_system": role.is_system,
            "holders": [_holder_dict(a) for a in holders]}


def roles_for(family_group) -> list[dict]:
    return [role_dict(r) for r in Role.objects.filter(family_group=family_group, is_archived=False)
            .prefetch_related("permissions").order_by("name")]


def _codes(codes) -> list[Permission]:
    wanted = sorted({str(c).strip() for c in (codes or []) if str(c).strip()})
    if not wanted:
        raise ValidationPlatformError("Choose at least one power for the role.")
    found = list(Permission.objects.filter(code__in=wanted))
    missing = set(wanted) - {p.code for p in found}
    if missing:
        raise ValidationPlatformError(f"Not in the catalogue: {', '.join(sorted(missing))}.")
    return found


def _slug(name: str) -> str:
    return (re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "role")[:60]


@transaction.atomic
def save_role(*, holder, family_group, name, description="", permissions=(), reason="", password="", request=None, role=None) -> Role:
    _guard(holder, password, request)
    why = _reason(reason)
    name = (name or "").strip()[:255]
    if not name:
        raise ValidationPlatformError("Give the role a name.")
    if role is None:
        code = _slug(name)
        existing = Role.objects.filter(family_group=family_group, code=code).first()
        if existing is not None and not existing.is_archived:
            raise ValidationPlatformError("A role with that name already exists.")
        perms = _codes(permissions)
        if existing is not None:
            # A removed role's name can be used again: the old row comes back with the new powers.
            role = existing
            role.is_archived, role.archived_at, role.archive_reason = False, None, ""
            role.name, role.description = name, (description or "")[:2000]
            role.save(update_fields=["is_archived", "archived_at", "archive_reason", "name", "description", "updated_at"])
        else:
            role = Role.objects.create(family_group=family_group, code=code, name=name, description=(description or "")[:2000])
        before = None
    else:
        if role.family_group_id != family_group.id or role.is_archived:
            raise PermissionDeniedError("Role not found.")
        if role.is_system:
            raise PermissionDeniedError("Built-in roles can't be changed here.")
        perms = _codes(permissions if permissions is not None else role.permissions.values_list("code", flat=True))
        before = role_dict(role)
        role.name, role.description = name, (description or "")[:2000]
        role.save(update_fields=["name", "description", "updated_at"])
    # Adding a sensitive power to a role a child already holds would hand it to the child.
    added_sensitive = {p.code for p in perms} & sensitive_codes()
    if added_sensitive:
        for a in role.assignments.filter(is_archived=False).select_related("account__person"):
            _refuse_child(a.account)
    role.permissions.set(perms)
    after = role_dict(role)
    _audit(holder, family_group, "created" if before is None else "changed", f"Role \"{role.name}\" {'created' if before is None else 'changed'}: {why}",
           "Role", role.id, before=before, after=after)
    if before is not None and set(before["permissions"]) != set(after["permissions"]):
        for h in after["holders"]:
            from apps.platform.identity.models import UserAccount

            _tell(UserAccount.objects.get(username=h["username"]), f"Your role \"{role.name}\" changed", why)
    return role


@transaction.atomic
def remove_role(*, holder, role, reason="", password="", request=None) -> None:
    _guard(holder, password, request)
    why = _reason(reason)
    if role.is_system:
        raise PermissionDeniedError("Built-in roles can't be removed.")
    if role.assignments.filter(is_archived=False).exists():
        raise ValidationPlatformError("Take the role away from everyone who holds it first.")
    role.is_archived, role.archived_at, role.archive_reason = True, timezone.now(), why
    role.save(update_fields=["is_archived", "archived_at", "archive_reason", "updated_at"])
    _audit(holder, role.family_group, "removed", f"Role \"{role.name}\" removed: {why}", "Role", role.id)


def _refuse_child(account):
    from .authority import is_minor

    # An unknown date of birth counts as a child here: these powers need a known adult.
    if account.person_id and (account.person.date_of_birth is None or is_minor(account.person)):
        raise ValidationPlatformError("Legal holds, disposal, emergency access, safeguarding and education support can't go to a child.")


@transaction.atomic
def grant(*, holder, role, username, reason="", password="", request=None, valid_until=None) -> RoleAssignment:
    from apps.platform.identity.models import UserAccount
    from apps.surfaces.console import is_console_person

    from .services import has_active_membership

    _guard(holder, password, request)
    why = _reason(reason)
    account = UserAccount.objects.filter(username=(username or "").strip(), is_active=True).select_related("person").first()
    fg = role.family_group
    # Only active members of this family: never the console, a Circle person, or someone who has left or died.
    if (account is None or account.person_id is None or is_console_person(account.person)
            or not has_active_membership(person=account.person, family_group=fg)):
        raise ValidationPlatformError("Roles go to active members of this family.")
    if role.is_archived:
        raise PermissionDeniedError("Role not found.")
    if {c for c in role.permissions.values_list("code", flat=True)} & sensitive_codes():
        _refuse_child(account)
    if _active(RoleAssignment.objects.filter(account=account, family_group=fg, role=role)).exists():
        raise ValidationPlatformError(f"{account.username} already holds this role.")
    if valid_until is not None and valid_until <= timezone.now():
        raise ValidationPlatformError("The end date must be in the future.")
    a = RoleAssignment.objects.create(account=account, family_group=fg, role=role, granted_by=holder, reason=why,
                                      valid_from=timezone.now(), valid_until=valid_until)
    _audit(holder, fg, "granted", f"\"{role.name}\" given to {account.username}: {why}", "RoleAssignment", a.id,
           after={"role": role.name, "username": account.username, "until": str(valid_until) if valid_until else None})
    _tell(account, f"You were given the role \"{role.name}\"", why)
    return a


@transaction.atomic
def revoke(*, holder, assignment, reason="", password="", request=None) -> None:
    _guard(holder, password, request)
    why = _reason(reason)
    if assignment.is_archived:
        raise ValidationPlatformError("That role was already taken away.")
    if assignment.role.is_archived or assignment.family_group_id != assignment.role.family_group_id:
        raise PermissionDeniedError("Not found.")
    assignment.is_archived, assignment.archived_at, assignment.archive_reason = True, timezone.now(), why
    assignment.save(update_fields=["is_archived", "archived_at", "archive_reason", "updated_at"])
    _audit(holder, assignment.family_group, "revoked", f"\"{assignment.role.name}\" taken from {assignment.account.username}: {why}",
           "RoleAssignment", assignment.id)
    _tell(assignment.account, f"The role \"{assignment.role.name}\" was taken away", why)
