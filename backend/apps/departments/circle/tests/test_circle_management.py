"""Circle management in the family app (an adult member
invites by QR code, sees their own Circle people and asks for removals; the console holder decides each one)."""

import datetime
from urllib.parse import parse_qs, urlparse

import pytest
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import APIClient

from apps.departments.circle import requests as circle_requests
from apps.departments.circle.models import CircleProfile, CircleRequest
from apps.platform.authn.models import AuthSession
from apps.platform.authn.services import login_with_password, reveal_enrolment
from apps.platform.identity.models import Person, UserAccount
from apps.platform.notifications.models import Notification

from .test_circle import PASSWORD, _client, _member, setup  # noqa: F401


def _family_client(account, family_group):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(request=request, username=account.username, password=PASSWORD,
                                   device_fingerprint=f"{account.username}-phone")
    c = APIClient(SERVER_NAME="localhost")
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


def _code(link):
    return parse_qs(urlparse(link).query)["code"][0]


def _invite(client, name="Kofi Mensah", **extra):
    types = [t["id"] for t in client.get("/api/v1/circle/mine/").json()["types"]][:1]
    r = client.post("/api/v1/circle/mine/invites/", {"legal_name": name, "date_of_birth": "1988-04-02", "types": types, **extra},
                    format="json")
    assert r.status_code == 201, r.content
    return r.json()


def _join(code, phone="kofi-phone"):
    return APIClient().post("/api/v1/circle/join/", {"code": code, "device_fingerprint": phone, "device_label": "Android app"},
                            format="json")


def _approve(console_client, request_id, username="kofi.mensah"):
    return console_client.post(f"/api/v1/circle/requests/{request_id}/decide/", {"approve": True, "username": username},
                               format="json")


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_an_adult_member_invites_by_qr_and_the_console_sees_it(setup, family_group):
    console, ama = setup
    body = _invite(_family_client(ama, family_group), note="My business partner")
    assert body["link"].startswith("http://localhost/api/v1/circle/get/?code=")
    r = CircleRequest.objects.get(id=body["id"])
    assert r.code_hash and _code(body["link"]) not in r.code_hash  # only the hash is kept
    waiting = _client(console, family_group).get("/api/v1/circle/requests/").json()
    assert [(w["name"], w["requested_by"], w["note"]) for w in waiting] == [("Kofi Mensah", "Ama Appiah", "My business partner")]
    assert Notification.objects.filter(recipient=console, title__contains="Kofi Mensah").exists()


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_a_child_cannot_manage_the_circle(setup, family_group):
    child = _member(family_group, "kojo", "Kojo Mensah")
    child.person.date_of_birth = timezone.localdate() - datetime.timedelta(days=365 * 12)
    child.person.save()
    c = _family_client(child, family_group)
    assert c.get("/api/v1/circle/mine/").status_code == 403
    assert c.post("/api/v1/circle/mine/invites/", {"legal_name": "X"}, format="json").status_code == 403


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_the_invite_works_on_the_first_phone_only_and_signs_it_in_once_approved(setup, family_group):
    console, ama = setup
    body = _invite(_family_client(ama, family_group))
    code = _code(body["link"])
    assert _join(code).json() == {"status": "waiting", "name": "Kofi Mensah"}
    assert _join(code, phone="someone-else").status_code == 403
    r = _approve(_client(console, family_group), body["id"]); assert r.status_code == 200, r.content
    kofi = UserAccount.objects.get(username="kofi.mensah")
    profile = CircleProfile.objects.get(account=kofi)
    assert list(profile.connected_through.all()) == [ama.person] and profile.invited_by == ama
    got = _join(code).json()
    assert got["status"] == "approved" and got["username"] == "kofi.mensah"
    assert reveal_enrolment(username="kofi.mensah", handoff_code=got["handoff_code"])  # the usual sign-in code
    assert _join(code).status_code == 403  # handed once; the code is spent
    assert not CircleRequest.objects.get(id=body["id"]).handoff_encrypted


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_a_refused_invite_tells_the_waiting_phone(setup, family_group):
    console, ama = setup
    body = _invite(_family_client(ama, family_group))
    _join(_code(body["link"]))
    r = _client(console, family_group).post(f"/api/v1/circle/requests/{body['id']}/decide/", {"approve": False}, format="json")
    assert r.status_code == 200
    assert not UserAccount.objects.filter(username="kofi.mensah").exists()
    assert Notification.objects.filter(recipient=ama, title__contains="refused").exists()


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_an_expired_invite_does_nothing(setup, family_group):
    console, ama = setup
    body = _invite(_family_client(ama, family_group))
    CircleRequest.objects.filter(id=body["id"]).update(expires_at=timezone.now() - datetime.timedelta(minutes=1))
    assert _join(_code(body["link"])).status_code == 403
    assert _approve(_client(console, family_group), body["id"]).status_code == 400


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_a_new_qr_code_replaces_the_old_one(setup, family_group):
    _console, ama = setup
    c = _family_client(ama, family_group)
    body = _invite(c)
    fresh = c.post(f"/api/v1/circle/mine/invites/{body['id']}/code/").json()["link"]
    assert _join(_code(body["link"])).status_code == 403
    assert _join(_code(fresh)).json()["status"] == "waiting"


def _circle_person(console, family_group, connected, username):
    from apps.departments.circle import services

    account, _ = services.invite(actor=console, family_group=family_group, username=username, legal_name=username.title(),
                                 date_of_birth="1980-01-01", type_ids=[str(services.member_types(family_group)[0].id)],
                                 connected_ids=[str(connected.person_id)])
    return account


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_members_see_only_their_own_circle_people(setup, family_group):
    console, ama = setup
    kwame = _member(family_group, "kwame", "Kwame Mensah")
    mine = _circle_person(console, family_group, ama, "yaw")
    theirs = _circle_person(console, family_group, kwame, "esi")
    c = _family_client(ama, family_group)
    assert [p["account_id"] for p in c.get("/api/v1/circle/mine/").json()["people"]] == [str(mine.id)]
    detail = c.get(f"/api/v1/circle/mine/{mine.id}/").json()
    assert detail["shared"] == [] and detail["messages"] is False and "activity" in detail
    assert c.get(f"/api/v1/circle/mine/{theirs.id}/").status_code == 403


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_a_removal_is_asked_for_and_the_console_decides(setup, family_group):
    console, ama = setup
    yaw = _circle_person(console, family_group, ama, "yaw")
    AuthSession.objects.create(account=yaw, surface="outsider", token_hash="x" * 64, is_active=True)
    c = _family_client(ama, family_group)
    r = c.post(f"/api/v1/circle/mine/{yaw.id}/remove/", {"reason": "No longer works with us"}, format="json")
    assert r.status_code == 201
    assert c.post(f"/api/v1/circle/mine/{yaw.id}/remove/", {"reason": "Again"}, format="json").status_code == 400
    assert c.get("/api/v1/circle/mine/").json()["people"][0]["removal_waiting"] is True
    assert _client(console, family_group).post(f"/api/v1/circle/requests/{r.json()['id']}/decide/", {"approve": True},
                                               format="json").status_code == 200
    yaw.refresh_from_db()
    assert yaw.is_active is False
    assert not AuthSession.objects.filter(account=yaw, is_active=True).exists()
    assert c.get("/api/v1/circle/mine/").json()["people"] == []


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_only_the_console_decides_and_only_members_use_mine(setup, family_group):
    console, ama = setup
    body = _invite(_family_client(ama, family_group))
    c = _family_client(ama, family_group)
    assert c.get("/api/v1/circle/requests/").status_code == 403
    assert c.post(f"/api/v1/circle/requests/{body['id']}/decide/", {"approve": True, "username": "x"}, format="json").status_code == 403
    assert _client(console, family_group).get("/api/v1/circle/mine/").status_code == 403


@pytest.mark.django_db
def test_the_download_page_opens_the_app_with_the_invite(setup, family_group, settings):
    settings.CIRCLE_APP_FILE = ""
    page = APIClient().get("/api/v1/circle/get/?code=abc_123")
    assert page.status_code == 200 and b"familyos-outsider://join?code=abc_123" in page.content
    assert APIClient().get("/api/v1/circle/get/app.apk").status_code == 404


@pytest.mark.django_db
def test_the_download_button_serves_the_app_file(settings, tmp_path):
    app = tmp_path / "circle.apk"
    app.write_bytes(b"PK-the-app")
    settings.CIRCLE_APP_FILE = str(app)
    r = APIClient().get("/api/v1/circle/get/app.apk")
    assert r.status_code == 200 and b"".join(r.streaming_content) == b"PK-the-app"
    assert r["Content-Type"] == "application/vnd.android.package-archive" and r["Content-Length"] == "10"
    assert "circle.apk" in r["Content-Disposition"]


@pytest.mark.django_db
def test_a_dropped_download_carries_on_where_it_stopped(settings, tmp_path):
    app = tmp_path / "circle.apk"
    app.write_bytes(b"0123456789")
    settings.CIRCLE_APP_FILE = str(app)

    def get(**headers):
        r = APIClient().get("/api/v1/circle/get/app.apk", headers=headers)
        return r.status_code, b"".join(r.streaming_content) if r.streaming else r.content, r

    status, body, first = get()
    assert status == 200 and body == b"0123456789" and first["Accept-Ranges"] == "bytes"
    status, body, r = get(**{"Range": "bytes=4-", "If-Range": first["ETag"]})
    assert status == 206 and body == b"456789"
    assert r["Content-Range"] == "bytes 4-9/10" and r["Content-Length"] == "6" and r["ETag"] == first["ETag"]
    assert get(Range="bytes=2-3")[:2] == (206, b"23")
    assert get(Range="bytes=2-99")[:2] == (206, b"23456789")
    assert get(Range="bytes=-3")[:2] == (206, b"789")
    # Nothing left to send.
    status, _body, r = get(Range="bytes=10-")
    assert status == 416 and r["Content-Range"] == "bytes */10"
    assert get(Range="bytes=-0")[0] == 416
    # Anything odd, or several ranges: the whole file.
    for odd in ("bytes=5-2", "bytes=-", "bytes=0-1,3-4", "lines=1-2", "bytes=" + "9" * 5000 + "-"):
        assert get(Range=odd)[:2] == (200, b"0123456789")
    # A newer build since the download began: start again, never join two builds.
    app.write_bytes(b"a newer build")
    assert get(**{"Range": "bytes=4-", "If-Range": first["ETag"]})[:2] == (200, b"a newer build")


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_the_invite_link_uses_the_servers_own_address_when_set(setup, family_group, settings):
    settings.CIRCLE_INVITE_BASE_URL = "http://192.168.1.20:8000/"
    _console, ama = setup
    assert _invite(_family_client(ama, family_group))["link"].startswith("http://192.168.1.20:8000/api/v1/circle/get/?code=")


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_waiting_invites_are_limited(setup, family_group):
    _console, ama = setup
    c = _family_client(ama, family_group)
    for i in range(circle_requests.MAX_WAITING_INVITES):
        _invite(c, name=f"Person {i}")
    assert c.post("/api/v1/circle/mine/invites/", {"legal_name": "One more"}, format="json").status_code == 400


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_the_app_is_told_whether_the_member_is_an_adult(setup, family_group):
    _console, ama = setup
    child = _member(family_group, "kojo", "Kojo")
    child.person.date_of_birth = timezone.localdate() - datetime.timedelta(days=365 * 12)
    child.person.save()
    assert _family_client(ama, family_group).get("/api/v1/authz/me/").json()["adult"] is True
    assert _family_client(child, family_group).get("/api/v1/authz/me/").json()["adult"] is False


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_circle_home_counts_the_waiting_requests(setup, family_group):
    console, ama = setup
    _invite(_family_client(ama, family_group))
    assert _client(console, family_group).get("/api/v1/circle/").json()["requests_waiting"] == 1
