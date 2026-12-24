"""The admin account owns the console and is kept across a wipe."""

import datetime

from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "AdminAcc-001"


def snapshot_admin_account() -> dict | None:
    """Copy the admin account before a flush. The password value is already hashed."""
    account = UserAccount.objects.filter(username=ADMIN_USERNAME).select_related("person").first()
    if account is None:
        return None
    person = account.person
    return {
        "username": account.username,
        "email": account.email,
        "password": account.password,
        "is_staff": account.is_staff,
        "is_superuser": account.is_superuser,
        "is_active": account.is_active,
        "is_console_holder": account.is_console_holder,
        "realm": account.realm,
        "must_change_password": account.must_change_password,
        "legal_name": person.legal_name,
        "preferred_name": person.preferred_name,
        "date_of_birth": person.date_of_birth,
        "gender": person.gender,
        "devices": _approved_devices(account),
    }


def _approved_devices(account) -> list[dict]:
    """The admin's approved devices, so the owner's own browser still signs in to the console after a wipe."""
    from apps.platform.authn.models import RegisteredDevice

    keep = ("device_label", "device_fingerprint_hash", "platform", "authorised_at", "verification_method", "last_seen_at")
    rows = RegisteredDevice.objects.filter(account=account, status=RegisteredDevice.Status.AUTHORISED)
    return [{field: getattr(device, field) for field in keep} for device in rows]


def restore_admin_account(saved: dict | None) -> None:
    """Put the admin account back after a flush, with the same password hash."""
    if not saved or UserAccount.objects.filter(username=saved["username"]).exists():
        return
    person = Person.objects.create(
        legal_name=saved["legal_name"],
        preferred_name=saved["preferred_name"],
        date_of_birth=saved["date_of_birth"],
        gender=saved["gender"] or "",
    )
    account = UserAccount(
        username=saved["username"],
        email=saved["email"],
        password=saved["password"],
        person=person,
        is_staff=saved["is_staff"],
        is_superuser=saved["is_superuser"],
        is_active=saved["is_active"],
        is_console_holder=saved["is_console_holder"],
        realm=saved["realm"],
        must_change_password=saved["must_change_password"],
    )
    account.save()
    from apps.platform.authn.models import RegisteredDevice

    for device in saved.get("devices", []):
        RegisteredDevice.objects.create(account=account, status=RegisteredDevice.Status.AUTHORISED, **device)
    if saved["is_console_holder"]:
        ConsoleOffice.objects.get_or_create(holder=account)


def ensure_console_admin() -> UserAccount:
    """Make username admin the only console owner.

    Creates the account with the default password when it is missing.
    An existing password is left as it is.
    """
    UserAccount.objects.exclude(username=ADMIN_USERNAME).filter(is_console_holder=True).update(is_console_holder=False)
    ConsoleOffice.objects.exclude(holder__username=ADMIN_USERNAME).delete()
    account = UserAccount.objects.filter(username=ADMIN_USERNAME).first()
    if account is None:
        person = Person.objects.create(
            legal_name="Console Admin",
            preferred_name="Admin",
            date_of_birth=datetime.date(1980, 1, 1),
            biography="Technical console account. Not a family member.",
        )
        account = UserAccount.objects.create_user(
            username=ADMIN_USERNAME,
            password=ADMIN_PASSWORD,
            person=person,
            email="admin@example.local",
            is_staff=True,
            is_console_holder=True,
        )
    elif not account.is_console_holder:
        account.is_console_holder = True
        account.save(update_fields=["is_console_holder", "updated_at"])
    office, _ = ConsoleOffice.objects.get_or_create(holder=account)
    _detach_family_context(account)
    _link_steward(office)
    return account


STEWARD_USERNAME = "ada"


def _detach_family_context(account: UserAccount) -> None:
    """ADR 0003: the console account is never a family member.

    It manages families through the console office (apps.surfaces.console),
    so any membership or member role left from older dev data is removed.
    """
    from apps.platform.authz.models import DirectPermissionGrant, RoleAssignment
    from apps.departments.families.models import FamilyMembership

    FamilyMembership.objects.filter(person=account.person).delete()
    RoleAssignment.objects.filter(account=account).delete()
    DirectPermissionGrant.objects.filter(account=account).delete()


def _link_steward(office) -> None:
    """In the dev data, ada holds the office through the separate admin account."""
    steward = UserAccount.objects.filter(username=STEWARD_USERNAME).select_related("person").first()
    if steward is not None and office.steward_id != steward.person_id:
        office.steward = steward.person
        office.save(update_fields=["steward", "updated_at"])
