"""The first sign-in opens your own details, prefilled, to check or change before using the app."""

import pytest
from rest_framework.test import APIClient

from apps.departments.families.models import IdentityCorrection
from apps.platform.identity.models import UserAccount, UsernameChange

from .test_recovery_and_delivery import NEW_PASSWORD, PASSWORD, _member

URL = "/api/v1/auth/my-details/"


def _client(account, fg):
    c = APIClient()
    c.force_authenticate(account)
    c.credentials(HTTP_X_FAMILY_GROUP_ID=str(fg.id))
    return c


@pytest.fixture
def kofi(family_group):
    account = _member("kofi", family_group)
    account.person.occupation = "Teacher"
    account.person.save()
    return account


@pytest.mark.django_db
def test_prefilled_then_kept_as_it_is(kofi, family_group):
    c = _client(kofi, family_group)
    d = c.get(URL).json()
    assert d["first_time"] is True and d["username"] == "kofi" and d["legal_name"] == "Kofi" and d["occupation"] == "Teacher"
    assert d["date_of_birth"] == "1980-01-01" and "password" not in d
    assert c.get("/api/v1/auth/session/").json()["first_time"] is True
    assert c.post(URL, d, format="json").status_code == 200  # nothing changed: no password needed
    assert c.get("/api/v1/auth/session/").json()["first_time"] is False
    assert not IdentityCorrection.objects.exists() and not UsernameChange.objects.exists()


@pytest.mark.django_db
def test_everything_can_be_changed_at_once(kofi, family_group):
    c = _client(kofi, family_group)
    r = c.post(URL, {"username": "kofi.b", "password": PASSWORD, "new_password": NEW_PASSWORD, "occupation": "Nurse", "gender": "male",
                     "legal_name": "Kofi Boateng", "date_of_birth": "1980-01-01", "email": "kofi@example.org"}, format="json")
    assert r.status_code == 200, r.content
    out = r.json()
    assert out["username"] == "kofi.b" and out["former_usernames"] == ["kofi"] and out["occupation"] == "Nurse"
    assert out["username_change_from"] is None  # the first choice doesn't use the month's change
    assert out["sent_to_check"] == ["legal_name"] and out["waiting"] == {"legal_name": "Kofi Boateng"} and out["legal_name"] == "Kofi"
    assert out["email"] == "kofi@example.org" and "code" in out["email_note"]
    kofi = UserAccount.objects.get(id=kofi.id)
    assert kofi.check_password(NEW_PASSWORD) and kofi.details_confirmed_at
    # Sending the same screen again doesn't send the name twice; a username change now counts.
    c = _client(kofi, family_group)
    assert c.post(URL, {"legal_name": "Kofi Boateng"}, format="json").json()["sent_to_check"] == []
    assert c.post(URL, {"username": "kofi.c", "password": NEW_PASSWORD}, format="json").status_code == 200
    kofi.refresh_from_db()  # as a real request would load them
    assert c.post(URL, {"username": "kofi.d", "password": NEW_PASSWORD}, format="json").status_code == 400


@pytest.mark.django_db
def test_all_or_nothing_and_the_password_is_needed(kofi, family_group):
    _member("ama", family_group)
    c = _client(kofi, family_group)
    assert c.post(URL, {"username": "kofi.b", "occupation": "Nurse"}, format="json").status_code in (400, 401, 403)
    assert c.post(URL, {"new_password": NEW_PASSWORD, "password": "wrong"}, format="json").status_code in (400, 401, 403)
    assert c.post(URL, {"username": "ama", "password": PASSWORD, "occupation": "Nurse"}, format="json").status_code == 400
    assert c.post(URL, {"new_password": "short", "password": PASSWORD, "occupation": "Nurse"}, format="json").status_code == 400
    kofi.refresh_from_db()
    kofi.person.refresh_from_db()
    assert kofi.username == "kofi" and kofi.person.occupation == "Teacher" and kofi.details_confirmed_at is None


@pytest.mark.django_db
def test_a_circle_account_keeps_what_the_console_wrote(family_group):
    from .test_phone_recovery import _circle

    yaw = _circle(family_group)
    c = _client(yaw, family_group)
    d = c.get(URL).json()
    assert d["first_time"] is True and "occupation" not in d and "date_of_birth" not in d
    r = c.post(URL, {"legal_name": "Somebody Else", "phone": "+233 20 000 0000"}, format="json")
    assert r.status_code == 200, r.content
    yaw.person.refresh_from_db()
    assert r.json()["phone"] == "+233 20 000 0000" and yaw.person.legal_name != "Somebody Else"


@pytest.mark.django_db
def test_the_email_the_console_filled_in_gets_its_code_on_the_first_sign_in(kofi, family_group):
    from django.core import mail

    from apps.platform.notifications.contacts import add_email

    add_email(account=kofi, address="kofi@example.org", send=False)
    assert not mail.outbox
    c = _client(kofi, family_group)
    d = c.get(URL).json()
    assert d["email"] == "kofi@example.org" and d["email_confirmed"] is False
    assert "code" in c.post(URL, d, format="json").json()["email_note"] and len(mail.outbox) == 1
    assert c.post(URL, d, format="json").json()["email_note"] == "" and len(mail.outbox) == 1
