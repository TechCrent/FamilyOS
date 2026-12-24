"""Audit batch P6: recovery and sign-in on the phones."""
import datetime

import pytest

from apps.departments.circle.models import CircleProfile
from apps.departments.families.models import FamilyMembership
from apps.departments.properties.tests.test_admin_view import _console
from apps.platform.authn import recovery, services
from apps.platform.authn.models import RegisteredDevice
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import Person, UserAccount
from apps.platform.notifications.models import ContactMethod

from .test_recovery_and_delivery import NEW_PASSWORD, PASSWORD, _member, _officer, _request, _send_security_email_now  # noqa: F401

NOTES = "Met them at the family house and checked their Ghana card."


def _circle(family_group, username="yaw.b"):
    person = Person.objects.create(legal_name="Yaw Boateng", date_of_birth=datetime.date(1970, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person, realm="outside")
    CircleProfile.objects.create(family_group=family_group, account=account)
    return account


@pytest.mark.django_db
def test_the_console_recovers_a_circle_person_and_approves_their_phone(membership, family_group):
    console = _console(membership.person)
    kofi = _member("kofi", family_group)
    _officer(kofi, family_group)
    yaw = _circle(family_group)
    with pytest.raises(PermissionDeniedError):  # The console, not an officer
        recovery.start_assisted(actor=kofi, family_group=family_group, username="yaw.b", verification_method="in_person",
                                verification_notes=NOTES)
    rec = recovery.start_assisted(actor=console, family_group=family_group, username="yaw.b", verification_method="in_person",
                                  verification_notes=NOTES)
    code = recovery.approve_assisted(actor=console, recovery=rec)
    recovery.complete_assisted(request=_request(), username="yaw.b", code=code, new_password=NEW_PASSWORD,
                               device_fingerprint="yaw-phone", device_label="Yaw's phone")
    assert RegisteredDevice.objects.get(account=yaw, device_label="Yaw's phone").status == RegisteredDevice.Status.PENDING
    # Someone neither in the family nor its Circle still isn't found.
    with pytest.raises(ValidationPlatformError):
        recovery.start_assisted(actor=console, family_group=family_group, username="nobody", verification_method="in_person",
                                verification_notes=NOTES)


@pytest.mark.django_db
def test_a_short_password_is_answered_as_a_short_password(account):
    with pytest.raises(ValidationPlatformError) as err:
        recovery.complete_assisted(request=_request(), username="anyone", code="0000-0000-0000-0000", new_password="short")
    assert "isn't valid" not in str(err.value)


@pytest.mark.django_db
def test_two_step_says_whether_it_is_required(membership, family_group, settings):
    adult = _member("kwame", family_group)
    child = Person.objects.create(legal_name="Kid", date_of_birth=datetime.date.today() - datetime.timedelta(days=365 * 14))
    kid = UserAccount.objects.create_user(username="kid", password=PASSWORD, person=child)
    FamilyMembership.objects.create(family_group=family_group, person=child, status="active")
    yaw = _circle(family_group)
    settings.TWO_STEP_REQUIRED_FOR_ADULTS = True
    assert services.mfa_status(account=adult)["required"] is True
    assert services.mfa_status(account=kid)["required"] is False
    assert services.mfa_status(account=yaw)["required"] is False


@pytest.mark.django_db
def test_the_console_can_add_an_email_with_a_new_account(account):
    from .test_console_office import _client, _holder, _login

    _holder()
    _, token = _login("holder", device="holder-laptop")
    c = _client(token)
    body = {"username": "new.one", "legal_name": "New One", "date_of_birth": "1990-01-01", "realm": "family", "email": "not-an-email"}
    assert c.post("/api/v1/auth/console/accounts/", body, format="json").status_code == 400
    assert not UserAccount.objects.filter(username="new.one").exists()  # nothing half-made
    body["email"] = "new.one@example.org"
    r = c.post("/api/v1/auth/console/accounts/", body, format="json")
    assert r.status_code == 201, r.content
    contact = ContactMethod.objects.get(account__username="new.one", kind="email")
    assert contact.address == "new.one@example.org" and contact.verified_at is None
