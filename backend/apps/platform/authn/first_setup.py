"""First-run setup: one form makes the family, the owner's own account, the console account and
its authenticator, all together or not at all.

The page is public, so it opens only while the server is completely new (no account, no family) and only for someone
holding SETUP_CODE, which the owner sets on the server. Nothing here is reachable once the first account exists.
"""

from __future__ import annotations

import datetime
import hmac
import re

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import connection, transaction
from django.utils import timezone
from django.utils.text import slugify

from apps.departments.families.models import FamilyGroup, FamilyMembership
from apps.platform.audit.services import record_audit
from apps.platform.authz.authority import is_minor
from apps.platform.common import crypto
from apps.platform.common.exceptions import (
    PermissionDeniedError,
    TooManyAttemptsError,
    ValidationPlatformError,
)
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

from . import services, totp
from .models import AuthenticationEvent, TotpAuthenticator

MIN_CODE_LENGTH = 12  # a shorter code is refused, so the page can't be opened by guessing
MAX_WRONG_CODES = 10
WRONG_CODE_WINDOW = datetime.timedelta(minutes=15)
WRONG_CODE_EVENT = "setup_code_failed"
SETUP_LOCK = 7_230_001  # any fixed number: two people finishing at once take turns
_USERNAME = re.compile(r"[\w.@+-]{1,150}")
_SECRET = re.compile(r"[A-Z2-7]{32}")
_FIELDS = ("family_name", "legal_name", "date_of_birth", "admin_username", "admin_password",
           "member_username", "member_password")


def is_needed() -> bool:
    return not (UserAccount.objects.exists() or FamilyGroup.objects.exists() or ConsoleOffice.objects.exists())


def _expected_code() -> str:
    code = (getattr(settings, "SETUP_CODE", "") or "").strip()
    return code if len(code) >= MIN_CODE_LENGTH else ""


def status() -> dict:
    needed = is_needed()
    return {"needed": needed, "ready": needed and bool(_expected_code())}


def check_code(*, request, code) -> None:
    """Refuse unless this is a new server and the code is right."""
    if not is_needed():
        raise PermissionDeniedError("This server is already set up. Sign in instead.")
    expected = _expected_code()
    if not expected:
        raise PermissionDeniedError("Set-up isn't open yet. Add SETUP_CODE on the server first.")
    ip, ua = services._client_meta(request)
    wrong = AuthenticationEvent.objects.filter(
        event_type=WRONG_CODE_EVENT, ip_address=ip, created_at__gte=timezone.now() - WRONG_CODE_WINDOW)
    if wrong.count() >= MAX_WRONG_CODES:
        raise TooManyAttemptsError("Too many wrong codes. Wait 15 minutes and try again.")
    given = code.strip() if isinstance(code, str) else ""
    if not hmac.compare_digest(given.encode(), expected.encode()):
        AuthenticationEvent.objects.create(event_type=WRONG_CODE_EVENT, success=False, ip_address=ip, user_agent=ua)
        raise PermissionDeniedError("That setup code isn't right.")


def _bad(field: str, message: str) -> ValidationPlatformError:
    return ValidationPlatformError(message, details={"field": field})


def _name(field: str, value: str, label: str) -> str:
    if not value:
        raise _bad(field, f"Enter {label}.")
    if len(value) > 255:
        raise _bad(field, "That name is too long.")
    return value


def _username(field: str, value: str) -> str:
    if not _USERNAME.fullmatch(value):
        raise _bad(field, "Use letters, numbers and . _ - only, with no spaces.")
    return value


def _password(field: str, value: str, *, username: str) -> str:
    try:
        validate_password(value, user=UserAccount(username=username))
    except DjangoValidationError as exc:
        raise _bad(field, " ".join(exc.messages)) from exc
    return value


def _birth_date(value: str) -> datetime.date:
    try:
        born = datetime.date.fromisoformat(value)
    except ValueError as exc:
        raise _bad("date_of_birth", "Enter your date of birth.") from exc
    if born > timezone.localdate() or born.year < 1900:
        raise _bad("date_of_birth", "Check your date of birth.")
    if is_minor(Person(date_of_birth=born)):
        raise _bad("date_of_birth", "The person who sets the family up must be 18 or older.")
    return born


def clean(data) -> dict:
    """The checked details. The first problem is raised with the field it belongs to."""
    raw = {field: data.get(field) if isinstance(data.get(field), str) else "" for field in _FIELDS}
    text = {field: value.strip() for field, value in raw.items()}
    family_name = _name("family_name", text["family_name"], "your family's name")
    if not slugify(family_name):
        raise _bad("family_name", "Use at least one letter or number in the name.")
    details = {
        "family_name": family_name,
        "legal_name": _name("legal_name", text["legal_name"], "your full name"),
        "date_of_birth": _birth_date(text["date_of_birth"]),
        "admin_username": _username("admin_username", text["admin_username"]),
        "admin_password": _password("admin_password", text["admin_password"], username=text["admin_username"]),
        "member_username": _username("member_username", text["member_username"]),
    }
    if details["member_username"].lower() == details["admin_username"].lower():
        raise _bad("member_username", "Use a different username from the console one.")
    if text["member_password"] and text["member_password"] == details["admin_password"]:
        raise _bad("member_password", "Use a different password from the console one.")
    return {**details, "member_password": _password("member_password", text["member_password"],
                                                    username=details["member_username"])}


def new_authenticator(details: dict) -> dict:
    """A secret for the QR code. It is saved only when setup finishes."""
    secret = totp.new_secret()
    return {"secret": secret, "otpauth_uri": totp.provisioning_uri(secret, account_name=details["admin_username"])}


def _take_turns() -> None:
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [SETUP_LOCK])


def _create(details: dict, secret: str) -> tuple[FamilyGroup, UserAccount]:
    from apps.departments.families.services import _index_member

    family = FamilyGroup.objects.create(name=details["family_name"],
                                        slug=slugify(details["family_name"])[:64].strip("-"))
    me = Person.objects.create(legal_name=details["legal_name"], date_of_birth=details["date_of_birth"])
    UserAccount.objects.create_user(username=details["member_username"], password=details["member_password"], person=me)
    membership = FamilyMembership.objects.create(family_group=family, person=me,
                                                 status=FamilyMembership.MembershipStatus.ACTIVE)
    _index_member(membership)
    # The console account is its own non-family person; the steward is who holds it (ADR 0003).
    office_person = Person.objects.create(legal_name="Family affairs manager", date_of_birth=details["date_of_birth"])
    holder = UserAccount.objects.create_user(username=details["admin_username"], password=details["admin_password"],
                                             person=office_person, is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=holder, steward=me)
    TotpAuthenticator.objects.create(account=holder, confirmed_at=timezone.now(),
                                     secret_encrypted=crypto.encrypt(secret, services.TOTP_PURPOSE))
    record_audit(department="D13", action="auth.first_setup", summary=f"{family.name} was set up.", actor=holder,
                 family_group=family, object_type="FamilyGroup", object_id=str(family.id),
                 after={"console_username": holder.username, "member_username": details["member_username"]})
    return family, holder


def finish(*, request, details: dict, secret, otp_code, device_label: str, device_fingerprint: str, proof_key: str):
    """Create everything and sign the console in. Any failure undoes all of it."""
    code = otp_code if isinstance(otp_code, str) else ""
    if not (isinstance(secret, str) and _SECRET.fullmatch(secret) and totp.verify(secret, code)):
        raise _bad("otp_code", "That code isn't right. Wait for the next one in your authenticator app and try again.")
    with transaction.atomic():
        _take_turns()
        if not is_needed():
            raise PermissionDeniedError("This server is already set up. Sign in instead.")
        family, holder = _create(details, secret)
        recovery_codes = services._new_recovery_codes(holder)
        session, token = services.login_with_password(
            request=request, username=holder.username, password=details["admin_password"], otp_code=code,
            device_label=device_label, device_fingerprint=device_fingerprint, surface="console", proof_key=proof_key)
    return family, session, token, recovery_codes
