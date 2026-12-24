"""Family Circle, the app: a Circle person signs in with
their sign-in code, waits for a second phone, manages their own profile (logged from what to what), photo,
sessions, devices, two-step and notification preferences."""

import datetime
import io

import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.departments.circle import services
from apps.departments.circle.models import CircleProfileChange
from apps.departments.families.models import FamilyMembership
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

PASSWORD = "CorrectHorseBattery1!"
# A 1x1 PNG.
PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")


def _login(username, password, fingerprint, surface="outsider"):
    from apps.platform.authn.services import login_with_password

    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    return login_with_password(request=request, username=username, password=password, device_fingerprint=fingerprint, surface=surface)


@pytest.fixture
def invited(membership, family_group):
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1975, 1, 1))
    console = UserAccount.objects.create_user(username="admin", password=PASSWORD, person=person, is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=console, steward=membership.person)
    ama_p = Person.objects.create(legal_name="Ama Appiah", date_of_birth=datetime.date(1990, 1, 1))
    UserAccount.objects.create_user(username="ama", password=PASSWORD, person=ama_p)
    FamilyMembership.objects.create(family_group=family_group, person=ama_p, status=FamilyMembership.MembershipStatus.ACTIVE)
    types = [t.id for t in services.member_types(family_group) if t.name == "Friend of the family"]
    account, code = services.invite(actor=console, family_group=family_group, username="kofi.m", legal_name="Kofi Mensah",
                                    date_of_birth="1988-04-02", type_ids=types, connected_ids=[ama_p.id], phone="+233 20 000 0000")
    return account, code, console


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_a_circle_person_gets_in_and_looks_after_their_own_profile(invited, family_group):
    account, code, console = invited
    c = APIClient(SERVER_NAME="localhost")
    # The sign-in code gives the password once.
    revealed = c.post("/api/v1/auth/enrol/reveal/", {"username": "kofi.m", "handoff_code": code}, format="json")
    assert revealed.status_code == 200, revealed.content
    password = revealed.json()["password"]
    assert c.post("/api/v1/auth/device-sync/", {"device_fingerprint": "kofi-phone"}, format="json").status_code == 200
    session, token = _login("kofi.m", password, "kofi-phone")
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    for path in ("/api/v1/auth/session/", "/api/v1/auth/sessions/", "/api/v1/auth/outside/devices/", "/api/v1/auth/mfa/",
                 "/api/v1/notifications/preferences/", "/api/v1/circle/me/"):
        r = c.get(path)
        assert r.status_code == 200, (path, r.content)
    me = c.get("/api/v1/circle/me/").json()
    assert me["name"] == "Kofi Mensah"
    # The app isn't told its member types, connections or the change log: those are the console's.
    assert not {"types", "connected_through", "changes", "family"} & set(me)
    # Their own phone and email: each change is logged from what to what.
    r = c.patch("/api/v1/circle/me/", {"phone": "+233 24 111 2222", "email": "kofi@example.com"}, format="json")
    assert r.status_code == 200, r.content
    logged = {(x.field, x.old_value, x.new_value) for x in CircleProfileChange.objects.all()}
    assert logged == {("phone", "+233 20 000 0000", "+233 24 111 2222"), ("email", "", "kofi@example.com")}
    assert c.patch("/api/v1/circle/me/", {"email": "not-an-email"}, format="json").status_code == 400
    # A photo: checked, stored, logged, and seen by the console.
    from django.core.files.uploadedfile import SimpleUploadedFile

    r = c.post("/api/v1/circle/me/photo/", {"photo": SimpleUploadedFile("me.png", PNG, content_type="image/png")}, format="multipart")
    assert r.status_code == 201, r.content
    assert r.json()["has_photo"] is True
    assert c.get("/api/v1/circle/me/photo/").status_code == 200
    bad = c.post("/api/v1/circle/me/photo/", {"photo": SimpleUploadedFile("me.png", b"not a png", content_type="image/png")}, format="multipart")
    assert bad.status_code == 400
    # The console sees the change log.
    _, ctoken = _login("admin", PASSWORD, "console-laptop", surface="console")
    cc = APIClient(SERVER_NAME="localhost")
    cc.credentials(HTTP_AUTHORIZATION=f"Bearer {ctoken}", HTTP_X_FAMILY_GROUP_ID=str(family_group.id))
    detail = cc.get(f"/api/v1/circle/people/{account.id}/").json()
    assert {(x["field"], x["by_self"]) for x in detail["changes"]} >= {("phone", True), ("email", True), ("photo", True)}
    assert cc.get(f"/api/v1/circle/people/{account.id}/photo/").status_code == 200
    # The family app and the console can't use a Circle person's own endpoints, and vice versa.
    assert cc.get("/api/v1/circle/me/").status_code == 403
    assert c.get("/api/v1/circle/people/").status_code == 403
    # Two-step setup, password change and quiet hours work for them.
    assert c.post("/api/v1/auth/mfa/totp/setup/", {"password": password}, format="json").status_code in (200, 201)
    r = c.patch("/api/v1/notifications/preferences/", {"quiet_hours_enabled": True, "quiet_hours_start": "22:00", "quiet_hours_end": "07:00"}, format="json")
    assert r.status_code in (200, 201), r.content
    r = c.post("/api/v1/auth/password/change/", {"current_password": password, "new_password": "A-Much-Better-Passphrase-2026"}, format="json")
    assert r.status_code in (200, 204), r.content


@pytest.mark.django_db
def test_every_phone_waits_for_the_console(invited):
    from apps.platform.common.exceptions import PlatformError

    account, code, _ = invited
    account.set_password(PASSWORD)
    account.save()
    with pytest.raises(PlatformError) as caught:  # their very first phone
        _login("kofi.m", PASSWORD, "phone-one")
    assert getattr(caught.value, "code", "") == "device_pending"
    c = APIClient(SERVER_NAME="localhost")
    sync = c.post("/api/v1/auth/device-sync/", {"device_fingerprint": "phone-one"}, format="json").json()
    assert sync["state"] == "waiting" and sync["device_id"]
    status = c.post("/api/v1/auth/device-status/", {"device_id": sync["device_id"], "device_fingerprint": "phone-one"}, format="json")
    assert status.json()["status"] == "waiting"
