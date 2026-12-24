"""Dev role. Ada and Kwame can open every family tab. Console cannot."""

from apps.platform.authz.models import Permission, Role, RoleAssignment

from .cast import DEV_PASSWORD

# The ordinary codes (the catalogue's sensitive ones are granted from the console only).
from apps.platform.authz.catalogue import PERMISSIONS as DEV_PERMISSIONS  # noqa: E402


def grant_dev_role(family, *accounts) -> Role:
    perms = []
    for code, name, department in DEV_PERMISSIONS:
        perm, _ = Permission.objects.get_or_create(
            code=code, defaults={"name": name, "department": department}
        )
        perms.append(perm)
    role, _ = Role.objects.get_or_create(
        family_group=family,
        code="member",
        defaults={"name": "Family member", "department": "D02"},
    )
    role.permissions.set(perms)
    for account in accounts:
        if account is None:
            continue
        RoleAssignment.objects.get_or_create(account=account, family_group=family, role=role)
    return role


def ensure_account(person, username: str, email: str):
    from apps.platform.identity.models import UserAccount

    # An existing username keeps its password. Fill never grants console access.
    existing = UserAccount.objects.filter(username=username).first()
    if existing is None:
        existing = UserAccount.objects.filter(person=person).first()
    if existing is None:
        existing = UserAccount.objects.create_user(
            username=username,
            password=DEV_PASSWORD,
            person=person,
            email=email,
        )
    return existing
