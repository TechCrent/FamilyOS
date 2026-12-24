"""The family app and Family Circle never run on the same phone. The apps block it themselves;
the server refuses it too. Both apps send the same phone id (Android gives apps signed with one key the same id), and
the server keeps only its hash."""

import pytest
from django.test import RequestFactory

from apps.platform.authn.models import RegisteredDevice, hash_token
from apps.platform.authn.services import login_with_password
from apps.platform.common.exceptions import PermissionDeniedError
from apps.platform.identity.models import Person, UserAccount

PASSWORD = "CorrectHorseBattery1!"


def _request(phone=""):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "test"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    if phone:
        request.META["HTTP_X_PHONE_ID"] = phone
    return request


@pytest.fixture
def circle_person(db):
    person = Person.objects.create(legal_name="Yaw Boateng", date_of_birth="1990-01-01")
    return UserAccount.objects.create_user(username="yaw.b", password=PASSWORD, person=person, realm="outside")


def _sign_in(username, fingerprint, phone):
    return login_with_password(request=_request(phone), username=username, password=PASSWORD,
                               device_fingerprint=fingerprint, device_label="Android app")


@pytest.mark.django_db
def test_the_phone_id_is_kept_only_as_a_hash(account, membership, family_group):
    session, _ = _sign_in("ada", "family-install", "phone-1")
    assert session.device.metadata["phone"] == hash_token("phone-1")
    assert "phone-1" not in str(session.device.metadata)


@pytest.mark.django_db
def test_circle_is_refused_on_a_phone_the_family_app_uses(account, membership, family_group, circle_person):
    _sign_in("ada", "family-install", "phone-1")
    with pytest.raises(PermissionDeniedError):
        _sign_in("yaw.b", "circle-install", "phone-1")
    assert not RegisteredDevice.objects.filter(account=circle_person).exists()


@pytest.mark.django_db
def test_the_family_app_is_refused_on_a_phone_circle_uses(account, membership, family_group, circle_person):
    _sign_in("yaw.b", "circle-install", "phone-1")
    with pytest.raises(PermissionDeniedError):
        _sign_in("ada", "family-install", "phone-1")


@pytest.mark.django_db
def test_another_phone_or_a_removed_one_is_fine(account, membership, family_group, circle_person):
    first, _ = _sign_in("ada", "family-install", "phone-1")
    _sign_in("yaw.b", "circle-install", "phone-2")
    first.device.status = RegisteredDevice.Status.REVOKED
    first.device.save()
    person = Person.objects.create(legal_name="Esi Owusu", date_of_birth="1991-01-01")
    UserAccount.objects.create_user(username="esi.o", password=PASSWORD, person=person, realm="outside")
    _sign_in("esi.o", "circle-install-2", "phone-1")


@pytest.mark.django_db
def test_two_family_accounts_may_share_a_phone(account, membership, family_group):
    person = Person.objects.create(legal_name="Kwame Appiah", date_of_birth="1980-01-01")
    UserAccount.objects.create_user(username="kwame", password=PASSWORD, person=person)
    _sign_in("ada", "install-a", "phone-1")
    _sign_in("kwame", "install-b", "phone-1")
