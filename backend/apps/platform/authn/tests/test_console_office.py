"""Console office, password handoff, phone approval, sync, realm, and succession."""

import datetime
import io

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.audit.models import AuditRecord
from apps.platform.authn.models import AuthSession, EnrolmentReveal, RegisteredDevice
from apps.platform.authn.services import login_with_password
from apps.platform.common.exceptions import DevicePendingError
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

PASSWORD = "CorrectHorseBattery1!"


def _request(ip="127.0.0.1"):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = ip
    return request


def _login(username, password=PASSWORD, device="laptop"):
    return login_with_password(
        request=_request(),
        username=username,
        password=password,
        device_fingerprint=device,
        device_label=device,
    )


def _client(token, password=PASSWORD):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    # Risky console actions need a fresh password check (R1); do it once up front.
    r = client.post("/api/v1/auth/step-up/", {"password": password}, format="json")
    assert r.status_code in (200, 401, 403), r.content  # 401/403: a signed-out or refused client, tested as such
    return client


def _join(family_group, *people):
    from apps.departments.families.models import FamilyMembership

    for p in people:
        FamilyMembership.objects.create(family_group=family_group, person=p, status=FamilyMembership.MembershipStatus.ACTIVE)


def _holder(username="holder"):
    person = Person.objects.create(legal_name="Console Holder", date_of_birth=datetime.date(1975, 1, 1))
    account = UserAccount.objects.create_user(
        username=username,
        password=PASSWORD,
        person=person,
        is_staff=True,
        is_console_holder=True,
    )
    ConsoleOffice.objects.create(holder=account)
    return account


def _staff(username="clerk"):
    person = Person.objects.create(legal_name="Staff Clerk", date_of_birth=datetime.date(1991, 2, 2))
    return UserAccount.objects.create_user(
        username=username, password=PASSWORD, person=person, is_staff=True, is_console_holder=False,
    )


@pytest.mark.django_db
def test_holder_approves_a_new_console_computer_from_a_console_already_signed_in(account, membership):
    """Without this, a new computer could never reach the console
    unless an authenticator app was set up."""
    _holder()
    _, laptop_token = _login("holder", device="holder-laptop")
    with pytest.raises(Exception) as pending:
        _login("holder", device="office-pc")
    pc_id = pending.value.details["device_id"]
    laptop = _client(laptop_token)
    assert laptop.post(f"/api/v1/auth/devices/{pc_id}/authorise/", {"password": "nope"}, format="json").status_code == 403
    approved = laptop.post(f"/api/v1/auth/devices/{pc_id}/authorise/", {"password": PASSWORD}, format="json")
    assert approved.status_code == 200
    assert approved.json()["verification_method"] == "approved_by_own_console"
    assert AuditRecord.objects.filter(action="auth.device_authorised", summary__contains="another signed-in console").exists()
    session, _ = _login("holder", device="office-pc")
    assert session.device.status == RegisteredDevice.Status.AUTHORISED


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_holder_approves_a_later_phone_and_the_member_cannot(account, membership):
    _holder()
    _staff()
    _, member_token = _login("ada", device="laptop")
    with pytest.raises(Exception) as pending:
        _login("ada", device="phone")
    phone_id = pending.value.details["device_id"]
    assert RegisteredDevice.objects.get(id=phone_id).status == RegisteredDevice.Status.PENDING

    member = _client(member_token)
    assert member.post(f"/api/v1/auth/devices/{phone_id}/authorise/", {"password": PASSWORD}, format="json").status_code == 403

    _, clerk_token = _login("clerk", device="clerk-laptop")
    clerk = _client(clerk_token)
    assert clerk.post(f"/api/v1/auth/devices/{phone_id}/authorise/", {"password": PASSWORD}, format="json").status_code == 403
    assert clerk.get("/api/v1/auth/console/devices/").status_code == 403
    assert clerk.post("/api/v1/auth/console/accounts/", {"username": "x", "legal_name": "X", "date_of_birth": "1990-01-01"}, format="json").status_code == 403

    _, holder_token = _login("holder", device="holder-laptop")
    holder = _client(holder_token)
    waiting = holder.get("/api/v1/auth/console/devices/")
    assert waiting.status_code == 200
    ada = next(person for person in waiting.json()["people"] if person["username"] == "ada")
    assert ada["count"] >= 2
    phone = next(device for device in ada["devices"] if device["id"] == phone_id)
    assert phone["status"] == "pending"
    assert phone["platform"] is not None
    approved = holder.post(
        f"/api/v1/auth/devices/{phone_id}/authorise/", {"password": PASSWORD}, format="json"
    )
    assert approved.status_code == 200
    assert approved.json()["verification_method"] == "approved_by_console"
    trace = holder.get("/api/v1/auth/console/audit/")
    assert trace.status_code == 200
    assert any(row["action"] == "auth.device_authorised" for row in trace.json())
    assert member.get("/api/v1/auth/console/audit/").status_code == 403
    assert holder.delete("/api/v1/auth/console/audit/").status_code == 405
    phone_session, _ = _login("ada", device="phone")
    assert phone_session.device.status == RegisteredDevice.Status.AUTHORISED

    holder.post(
        f"/api/v1/auth/devices/{phone_id}/revoke/",
        {"password": PASSWORD, "reason": "lost"},
        format="json",
    )
    with pytest.raises(Exception, match="revoked"):
        _login("ada", device="phone")
    again = holder.post(
        f"/api/v1/auth/devices/{phone_id}/authorise/", {"password": PASSWORD}, format="json"
    )
    assert again.status_code == 200
    _login("ada", device="phone")


@pytest.mark.django_db
def test_password_is_revealed_once_on_the_phone_and_never_to_the_holder(account):
    _holder()
    _, holder_token = _login("holder", device="holder-laptop")
    holder = _client(holder_token)
    created = holder.post(
        "/api/v1/auth/console/accounts/",
        {"username": "kofi", "legal_name": "Kofi Mensah", "date_of_birth": "2001-03-04", "realm": "family"},
        format="json",
    )
    assert created.status_code == 201, created.content
    body = created.json()
    assert set(body) == {"id", "username", "realm", "handoff_code"}
    assert "password" not in body
    sealed = EnrolmentReveal.objects.get(account__username="kofi").password_encrypted
    assert body["handoff_code"] not in sealed

    refused = holder.post(
        "/api/v1/auth/enrol/reveal/",
        {"username": "kofi", "handoff_code": body["handoff_code"]},
        format="json",
    )
    assert refused.status_code == 403

    phone = APIClient()
    revealed = phone.post(
        "/api/v1/auth/enrol/reveal/",
        {"username": "kofi", "handoff_code": body["handoff_code"]},
        format="json",
    )
    assert revealed.status_code == 200
    password = revealed.json()["password"]
    assert password
    assert password not in created.content.decode()
    empty = phone.post(
        "/api/v1/auth/enrol/reveal/",
        {"username": "kofi", "handoff_code": body["handoff_code"]},
        format="json",
    )
    assert empty.status_code == 200
    assert empty.json() == {"password": ""}
    with pytest.raises(DevicePendingError):  # the password is right; the phone waits for the console
        _login("kofi", password=password, device="kofi-phone")


@pytest.mark.django_db
def test_device_sync_names_only_the_known_phone_and_then_refuses(account, membership):
    _login("ada", device="known-phone")
    with pytest.raises(Exception):
        _login("ada", device="waiting-phone")
    client = APIClient()
    unknown = client.post("/api/v1/auth/device-sync/", {"device_fingerprint": "brand-new"}, format="json")
    assert unknown.status_code == 200
    assert unknown.json() == {"state": "unknown"}
    assert "token" not in unknown.json()

    before = AuthSession.objects.count()
    allowed = client.post("/api/v1/auth/device-sync/", {"device_fingerprint": "known-phone"}, format="json")
    assert allowed.json() == {"state": "allowed", "name": "Ada"}
    waiting = client.post("/api/v1/auth/device-sync/", {"device_fingerprint": "waiting-phone"}, format="json")
    # The waiting phone also learns its own id, to watch for its approval.
    waiting_phone = RegisteredDevice.objects.get(account=account, device_label="waiting-phone")
    assert waiting.json() == {"state": "waiting", "name": "Ada", "device_id": str(waiting_phone.id)}
    assert AuthSession.objects.count() == before

    phone = RegisteredDevice.objects.get(account=account, device_label="known-phone")
    phone.revoke(reason="lost")
    revoked = client.post("/api/v1/auth/device-sync/", {"device_fingerprint": "known-phone"}, format="json")
    assert revoked.json() == {"state": "unknown"}

    limited = APIClient()
    for _ in range(5):
        response = limited.post(
            "/api/v1/auth/device-sync/",
            {"device_fingerprint": "again"},
            format="json",
            REMOTE_ADDR="10.9.9.9",
        )
        assert response.status_code == 200
    blocked = limited.post(
        "/api/v1/auth/device-sync/",
        {"device_fingerprint": "again"},
        format="json",
        REMOTE_ADDR="10.9.9.9",
    )
    assert blocked.status_code == 429


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_family_and_outside_device_lists_do_not_cross(account, membership):
    _holder()
    _, holder_token = _login("holder", device="holder-laptop")
    holder = _client(holder_token)
    created = holder.post(
        "/api/v1/auth/console/accounts/",
        {"username": "guest", "legal_name": "Guest Person", "date_of_birth": "1980-05-05", "realm": "outside"},
        format="json",
    )
    phone = APIClient()
    revealed = phone.post(
        "/api/v1/auth/enrol/reveal/",
        {"username": "guest", "handoff_code": created.json()["handoff_code"]},
        format="json",
    )
    _login("guest", password=revealed.json()["password"], device="guest-phone")
    _, guest_token = _login("guest", password=revealed.json()["password"], device="guest-phone")
    _, ada_token = _login("ada", device="ada-laptop")

    family = _client(ada_token)
    outside = _client(guest_token)
    assert family.get("/api/v1/auth/outside/devices/").status_code == 403
    assert outside.get("/api/v1/auth/devices/").status_code == 403
    own = outside.get("/api/v1/auth/outside/devices/")
    assert own.status_code == 200
    assert len(own.json()) == 1
    assert own.json()[0]["device_label"] == "guest-phone"
    assert holder.get("/api/v1/auth/outside/devices/").status_code == 403


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_succession_never_reveals_the_line_and_makes_a_new_console_account(account, membership, family_group):
    from apps.platform.authn.services import NOTHING_TO_TAKE_OVER

    holder = _holder()
    person = Person.objects.create(legal_name="Next Holder", date_of_birth=datetime.date(1992, 6, 6))
    UserAccount.objects.create_user(username="next", password=PASSWORD, person=person)
    later_person = Person.objects.create(legal_name="Later Holder", date_of_birth=datetime.date(1993, 7, 7))
    UserAccount.objects.create_user(username="later", password=PASSWORD, person=later_person)
    _join(family_group, person, later_person)

    _, holder_token = _login("holder", device="holder-laptop")
    saved = _client(holder_token).post(
        "/api/v1/auth/console/succession/",
        {"successors": [str(person.id), str(later_person.id)]},
        format="json",
    )
    assert saved.status_code == 200
    assert [(x["position"], x["name"]) for x in saved.json()["successors"]] == [(1, "Next Holder"), (2, "Later Holder")]

    _, next_token = _login("next", device="next-laptop")
    _, later_token = _login("later", device="later-laptop")
    _, ada_token = _login("ada", device="ada-laptop")
    nxt, later, ada = _client(next_token), _client(later_token), _client(ada_token)

    # While the holder is active, the successor, a later successor and a stranger hear the same thing.
    answers = {c.post("/api/v1/auth/console/transfer/", {"password": PASSWORD}, format="json").json()["error"]["message"] for c in (nxt, later, ada)}
    assert answers == {NOTHING_TO_TAKE_OVER}

    holder.is_active = False
    holder.save(update_fields=["is_active"])
    # After retirement, only the next successor can take over; the others still hear the same thing.
    for other in (later, ada):
        refused = other.post("/api/v1/auth/console/transfer/", {"password": PASSWORD}, format="json")
        assert refused.status_code == 403
        assert refused.json()["error"]["message"] == NOTHING_TO_TAKE_OVER

    moved = nxt.post("/api/v1/auth/console/transfer/", {"password": PASSWORD}, format="json")
    assert moved.status_code == 200, moved.content
    body = moved.json()
    console = UserAccount.objects.get(username=body["console_username"])
    assert console.is_console_holder is True
    assert console.check_password(body["console_password"])
    assert console.person_id != person.id
    family_account = UserAccount.objects.get(username="next")
    assert family_account.is_console_holder is False  # never promoted
    holder.refresh_from_db()
    assert holder.is_console_holder is False
    office = ConsoleOffice.objects.get()
    assert office.holder_id == console.id
    assert office.steward_id == person.id
    assert AuditRecord.objects.filter(action="auth.console_transfer").exists()


@pytest.mark.django_db
def test_create_console_holder_command_runs_once():
    out = io.StringIO()
    call_command(
        "create_console_holder",
        "founder",
        "--legal-name",
        "Founder Family",
        "--date-of-birth",
        "1970-01-01",
        stdout=out,
    )
    text = out.getvalue()
    assert "shown once" in text
    founder = UserAccount.objects.get(username="founder")
    assert founder.is_console_holder is True
    assert founder.is_staff is True
    password = text.rsplit(": ", 1)[-1].strip()
    assert founder.check_password(password)
    with pytest.raises(CommandError, match="already exists"):
        call_command(
            "create_console_holder",
            "second",
            "--legal-name",
            "Second",
            "--date-of-birth",
            "1971-01-01",
        )


@pytest.mark.django_db
def test_retiring_tells_only_the_next_successor(account, membership, family_group):
    from apps.platform.notifications.models import Notification

    holder = _holder()
    person = Person.objects.create(legal_name="Next Holder", date_of_birth=datetime.date(1992, 6, 6))
    nxt = UserAccount.objects.create_user(username="next", password=PASSWORD, person=person)
    later_person = Person.objects.create(legal_name="Later Holder", date_of_birth=datetime.date(1993, 7, 7))
    later = UserAccount.objects.create_user(username="later", password=PASSWORD, person=later_person)
    _join(family_group, person, later_person)
    _, holder_token = _login("holder", device="holder-laptop")
    _client(holder_token).post("/api/v1/auth/console/succession/", {"successors": [str(person.id), str(later_person.id)]}, format="json")
    password_hash = holder.password
    assert not Notification.objects.filter(recipient__in=[nxt, later]).exists()

    call_command("retire_console_holder")
    holder.refresh_from_db()
    assert holder.is_active is False
    assert holder.password == password_hash
    assert AuditRecord.objects.filter(action="auth.console_retired").exists()
    with pytest.raises(CommandError, match="already inactive"):
        call_command("retire_console_holder")
    assert Notification.objects.filter(recipient=nxt, department="D13").count() == 1
    assert not Notification.objects.filter(recipient=later).exists()

    _, next_token = _login("next", device="next-laptop")
    moved = _client(next_token).post("/api/v1/auth/console/transfer/", {"password": PASSWORD}, format="json")
    assert moved.status_code == 200, moved.content
    assert UserAccount.objects.get(username="next").is_console_holder is False


@pytest.mark.django_db
def test_console_actions_name_the_manager_and_the_steward(account, membership):
    from apps.platform.audit.services import record_audit
    from apps.surfaces.console import actor_label, same_human

    holder = _holder()
    office = ConsoleOffice.objects.get(holder=holder)
    office.steward = account.person
    office.save()
    assert actor_label(holder) == f"Family affairs manager ({account.person.display_name})"
    assert actor_label(account) == account.username
    assert same_human(holder, account) is True
    record = record_audit(department="D13", action="test.console", summary="x", actor=holder)
    assert record.metadata["acting_as"] == "family_affairs_manager"
    assert record.metadata["steward_person_id"] == str(account.person_id)


@pytest.mark.django_db
def test_successors_are_chosen_from_members_up_to_three(account, membership, family_group):
    from apps.platform.authn import services
    from apps.platform.common.exceptions import ValidationPlatformError

    holder = _holder()
    people = []
    for i in range(4):
        p = Person.objects.create(legal_name=f"Member {i}", date_of_birth=datetime.date(1990, 1, 1))
        UserAccount.objects.create_user(username=f"m{i}", password=PASSWORD, person=p)
        people.append(p)
    _join(family_group, *people)
    stranger = Person.objects.create(legal_name="Stranger", date_of_birth=datetime.date(1990, 1, 1))
    UserAccount.objects.create_user(username="stranger", password=PASSWORD, person=stranger)
    no_app = Person.objects.create(legal_name="No App", date_of_birth=datetime.date(1990, 1, 1))
    _join(family_group, no_app)

    with pytest.raises(ValidationPlatformError, match="up to 3"):
        services.set_successor_line(holder=holder, person_ids=[str(p.id) for p in people])
    with pytest.raises(ValidationPlatformError, match="members"):
        services.set_successor_line(holder=holder, person_ids=[str(stranger.id)])
    with pytest.raises(ValidationPlatformError, match="no family app account"):
        services.set_successor_line(holder=holder, person_ids=[str(no_app.id)])
    services.set_successor_line(holder=holder, person_ids=[str(p.id) for p in people[:3]])
    assert [x["position"] for x in services.successor_line(holder=holder)] == [1, 2, 3]


@pytest.mark.django_db
def test_a_confirmed_death_of_the_steward_passes_the_office_down_the_line(account, membership, family_group):
    from apps.departments.families import life_status
    from apps.platform.authn import services
    from apps.platform.notifications.models import Notification

    holder = _holder()
    office = ConsoleOffice.objects.get()
    office.steward = membership.person  # Ada
    office.save()
    first = Person.objects.create(legal_name="First In Line", date_of_birth=datetime.date(1990, 1, 1))
    second = Person.objects.create(legal_name="Second In Line", date_of_birth=datetime.date(1991, 1, 1))
    reporter = Person.objects.create(legal_name="Reporter", date_of_birth=datetime.date(1988, 1, 1))
    a1 = UserAccount.objects.create_user(username="first", password=PASSWORD, person=first)
    a2 = UserAccount.objects.create_user(username="second", password=PASSWORD, person=second)
    r = UserAccount.objects.create_user(username="reporter", password=PASSWORD, person=reporter)
    _join(family_group, first, second, reporter)
    services.set_successor_line(holder=holder, person_ids=[str(first.id), str(second.id)])

    row = life_status.report(account=r, family_group=family_group, person=membership.person, kind="deceased",
                             details="Passed away at home", occurred_on=datetime.date(2026, 11, 1))
    holder.refresh_from_db()
    assert holder.is_active  # one person's word changes nothing
    life_status.confirm(account=a2, row=row)
    holder.refresh_from_db()
    assert not holder.is_active
    assert Notification.objects.filter(recipient=a1, source_object_type="ConsoleOffice").count() == 1
    assert not Notification.objects.filter(recipient=a2, source_object_type="ConsoleOffice").exists()

    # The first declines: the second is told, and can take over.
    _, t1 = _login("first", device="first-phone")
    assert _client(t1).post("/api/v1/auth/console/decline/", {"password": PASSWORD}, format="json").status_code == 200
    assert Notification.objects.filter(recipient=a2, source_object_type="ConsoleOffice").count() == 1
    _, t2 = _login("second", device="second-phone")
    moved = _client(t2).post("/api/v1/auth/console/transfer/", {"password": PASSWORD}, format="json")
    assert moved.status_code == 200, moved.content
    assert ConsoleOffice.objects.get().steward_id == second.id
