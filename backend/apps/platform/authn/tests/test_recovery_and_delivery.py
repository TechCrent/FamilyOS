"""Round 1: real email/push delivery, self-service password reset, and
assisted recovery (D13 §4.2: reset must not bypass ownership verification)."""

import datetime
import re

import pytest
from django.core import mail
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import APIClient

from apps.platform.authn import recovery, services, totp
from apps.platform.authn.models import AssistedRecovery, AuthSession, PasswordReset, RegisteredDevice, TotpAuthenticator
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications import channels, contacts
from apps.platform.notifications.models import ContactMethod, NotificationDelivery
from apps.platform.notifications.services import create_notification, get_or_create_preferences

PASSWORD = "CorrectHorseBattery1!"
NEW_PASSWORD = "A-brand-new-passphrase-2026"


def _request(ip="127.0.0.1"):
    r = RequestFactory().post("/api/v1/auth/")
    r.request_id = "t"
    r.META["REMOTE_ADDR"] = ip
    return r


def _login(username="ada", device="laptop", password=PASSWORD, otp=""):
    return services.login_with_password(request=_request(), username=username, password=password,
                                        device_fingerprint=device, device_label=device, otp_code=otp)


def _verified_email(account, address="ada@example.org"):
    contact = contacts.add_email(account=account, address=address)
    code = re.search(r"code is (\d{6})", mail.outbox[-1].body).group(1)
    contacts.verify_email(account=account, contact_id=contact.id, code=code)
    return contact


@pytest.fixture(autouse=True)
def _send_security_email_now(monkeypatch):
    """Security emails normally go out after commit via the worker; tests
    run inside a rolled-back transaction, so send them straight away."""
    monkeypatch.setattr(recovery, "_send_later", lambda address, subject, text, mail=None: channels.send_security_email(address, subject, text, mail=mail))


def _member(username, family_group):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1980, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _officer(account, family_group):
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    role, _ = Role.objects.get_or_create(family_group=family_group, code="security-officer",
                                         defaults={"name": "Security officer", "department": "D13"})
    role.permissions.add(Permission.objects.get_or_create(code=recovery.PERM_ASSIST, defaults={"name": "x", "department": "D13"})[0])
    RoleAssignment.objects.get_or_create(account=account, family_group=family_group, role=role)


# --- contact methods and external delivery ------------------------------------------------


@pytest.mark.django_db
def test_email_is_verified_by_code_with_limited_tries(account):
    contact = contacts.add_email(account=account, address="Ada@Example.org")
    assert contact.address == "ada@example.org" and contact.verified_at is None
    assert "code is" in mail.outbox[-1].body
    for _ in range(contacts.MAX_CODE_ATTEMPTS):
        with pytest.raises(ValidationPlatformError):
            contacts.verify_email(account=account, contact_id=contact.id, code="000000")
    real = re.search(r"code is (\d{6})", mail.outbox[-1].body).group(1)
    with pytest.raises(ValidationPlatformError):  # locked out after 5 wrong tries, even with the right code
        contacts.verify_email(account=account, contact_id=contact.id, code=real)


@pytest.mark.django_db
def test_external_messages_carry_only_the_locked_preview(account):
    _verified_email(account)
    prefs = get_or_create_preferences(account=account)
    prefs.channels_enabled = contacts.clean_channels({"email": True})
    prefs.save()
    mail.outbox.clear()
    n = create_notification(recipient=account, department="D07", title="Loan to approve: GHS 500 to Kofi",
                            body="Kofi's medical bills", channels=contacts.EXTERNAL, locked_preview="Finance update")
    email = NotificationDelivery.objects.get(notification=n, channel="email")
    assert email.status == "queued"
    contacts.send_delivery(email)  # what the worker does
    email.refresh_from_db()
    assert email.status == "sent"
    sent = mail.outbox[-1]
    assert "Finance update" in sent.subject and "Kofi" not in sent.subject + sent.body and "500" not in sent.body
    assert NotificationDelivery.objects.get(notification=n, channel="push").status == "skipped_preference"


@pytest.mark.django_db
def test_external_channels_are_off_until_chosen_and_need_a_verified_contact(account):
    n = create_notification(recipient=account, department="D09", title="x", channels=contacts.EXTERNAL)
    assert NotificationDelivery.objects.get(notification=n, channel="email").status == "skipped_preference"
    prefs = get_or_create_preferences(account=account)
    prefs.channels_enabled = {"in_app": True, "email": True}
    prefs.save()
    contacts.add_email(account=account, address="unverified@example.org")
    n = create_notification(recipient=account, department="D09", title="x", channels=contacts.EXTERNAL)
    assert NotificationDelivery.objects.get(notification=n, channel="email").status == "skipped_no_contact"


@pytest.mark.django_db
def test_channel_preferences_are_validated(account):
    with pytest.raises(ValidationPlatformError):
        contacts.clean_channels({"email": "yes"})
    with pytest.raises(ValidationPlatformError):
        contacts.clean_channels({"carrier_pigeon": True})
    assert contacts.clean_channels({"in_app": False, "push": True}) == {"in_app": True, "push": True}


@pytest.mark.django_db
def test_push_tokens_send_through_expo_and_uninstalled_apps_are_dropped(account, settings, monkeypatch):
    with pytest.raises(ValidationPlatformError):
        contacts.register_push(account=account, token="not-a-token")
    token = "ExponentPushToken[abcdefghijklmnop]"
    contact = contacts.register_push(account=account, token=token, label="Ama's phone")
    prefs = get_or_create_preferences(account=account)
    prefs.channels_enabled = {"in_app": True, "push": True}
    prefs.save()
    n = create_notification(recipient=account, department="D07", title="secret", channels=contacts.EXTERNAL, locked_preview="Finance update")
    delivery = NotificationDelivery.objects.get(notification=n, channel="push")
    contacts.send_delivery(delivery)  # push not configured: permanent failure, nothing leaves
    delivery.refresh_from_db()
    assert delivery.status == "failed"

    settings.PUSH_PROVIDER = "expo"
    sent_bodies = []

    class _Resp:
        def __init__(self, payload):
            self.payload = payload

        def read(self):
            return self.payload

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(request, timeout):
        sent_bodies.append(request.data.decode())
        return _Resp(b'{"data": {"status": "ok", "id": "ticket-1"}}')

    monkeypatch.setattr(channels.urllib.request, "urlopen", fake_urlopen)
    delivery.status = "queued"
    delivery.save()
    contacts.send_delivery(delivery)
    delivery.refresh_from_db()
    # Lock-screen details are off by default (Batch 12.4): only "New notification" leaves the server.
    assert delivery.status == "sent" and "New notification" in sent_bodies[0] and "secret" not in sent_bodies[0]
    assert "Finance update" not in sent_bodies[0]
    assert '"channelId": "default"' in sent_bodies[0]  # without it Android never pops the notice up

    monkeypatch.setattr(channels.urllib.request, "urlopen",
                        lambda request, timeout: _Resp(b'{"data": {"status": "error", "details": {"error": "DeviceNotRegistered"}}}'))
    delivery.status = "queued"
    delivery.save()
    contacts.send_delivery(delivery)
    contact.refresh_from_db()
    assert not contact.is_active and contact.disabled_reason == "App removed from device"


@pytest.mark.django_db
def test_contact_api(account, membership):
    session, token = _login()
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    added = c.post("/api/v1/notifications/contacts/", {"address": "ada@example.org"}, format="json")
    assert added.status_code == 201 and added.json()["verified"] is False
    code = re.search(r"code is (\d{6})", mail.outbox[-1].body).group(1)
    ok = c.post(f"/api/v1/notifications/contacts/{added.json()['id']}/", {"action": "verify", "code": code}, format="json")
    assert ok.json()["verified"] is True
    assert c.patch("/api/v1/notifications/preferences/", {"channels_enabled": {"email": "on"}}, format="json").status_code == 400
    assert c.patch("/api/v1/notifications/preferences/", {"channels_enabled": {"email": True}}, format="json").status_code == 200
    assert c.get("/api/v1/notifications/contacts/").json()["channels_enabled"]["email"] is True


# --- self-service reset -----------------------------------------------------------------------


@pytest.mark.django_db
def test_reset_never_reveals_whether_an_account_exists(account):
    a = recovery.request_reset(request=_request(), username="nobody-here")
    b = recovery.request_reset(request=_request(), username="ada")  # exists, but no verified email
    assert a == b and len(mail.outbox) == 0 and not PasswordReset.objects.exists()


@pytest.mark.django_db
def test_reset_by_email_link_changes_the_password_and_ends_sessions(account, membership):
    _verified_email(account)
    _login()
    mail.outbox.clear()
    recovery.request_reset(request=_request(), username="ada")
    token = re.search(r"token=([A-Za-z0-9_-]+)", mail.outbox[-1].body).group(1)
    assert PasswordReset.objects.get().token_hash != token  # only the hash is kept
    assert recovery.check_reset_token(token) == {"valid": True, "username": "ada", "needs_code": False}
    recovery.complete_reset(request=_request(), token=token, new_password=NEW_PASSWORD)
    account.refresh_from_db()
    assert account.check_password(NEW_PASSWORD)
    assert not AuthSession.objects.filter(account=account, is_active=True).exists()
    assert "password was changed" in mail.outbox[-1].subject
    with pytest.raises(ValidationPlatformError):  # single use
        recovery.complete_reset(request=_request(), token=token, new_password="Another-one-2026!")


@pytest.mark.django_db
def test_reset_needs_the_authenticator_too_when_one_is_set_up(account, membership):
    _verified_email(account)
    _, token = _login()
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    secret = c.post("/api/v1/auth/mfa/totp/setup/", {"password": PASSWORD}, format="json").json()["secret"]
    c.post("/api/v1/auth/mfa/totp/confirm/", {"code": totp.code_at_step(secret, totp.current_step())}, format="json")
    recovery.request_reset(request=_request(), username="ada")
    link = re.search(r"token=([A-Za-z0-9_-]+)", mail.outbox[-1].body).group(1)
    assert recovery.check_reset_token(link)["needs_code"] is True
    with pytest.raises(ValidationPlatformError):  # owning the mailbox isn't enough
        recovery.complete_reset(request=_request(), token=link, new_password=NEW_PASSWORD, code="")
    last = TotpAuthenticator.objects.get(account=account).last_used_step
    recovery.complete_reset(request=_request(), token=link, new_password=NEW_PASSWORD,
                            code=totp.code_at_step(secret, max(totp.current_step(), last + 1)))
    account.refresh_from_db()
    assert account.check_password(NEW_PASSWORD)


@pytest.mark.django_db
def test_reset_links_expire_and_requests_are_limited(account):
    _verified_email(account)
    mail.outbox.clear()
    for _ in range(5):
        recovery.request_reset(request=_request(), username="ada")
    assert len(mail.outbox) == 3  # three per hour per username; the answer never changes
    token = re.search(r"token=([A-Za-z0-9_-]+)", mail.outbox[-1].body).group(1)
    PasswordReset.objects.update(expires_at=timezone.now() - datetime.timedelta(seconds=1))
    with pytest.raises(ValidationPlatformError):
        recovery.complete_reset(request=_request(), token=token, new_password=NEW_PASSWORD)


@pytest.mark.django_db
def test_reset_api_is_usable_signed_out(account):
    _verified_email(account)
    mail.outbox.clear()
    c = APIClient()
    r = c.post("/api/v1/auth/password/reset/", {"username": "ada"}, format="json")
    assert r.status_code == 200 and "reset link" in r.json()["detail"]
    token = re.search(r"token=([A-Za-z0-9_-]+)", mail.outbox[-1].body).group(1)
    assert c.post("/api/v1/auth/password/reset/complete/", {"token": token, "check": True}, format="json").json()["needs_code"] is False
    weak = c.post("/api/v1/auth/password/reset/complete/", {"token": token, "new_password": "123"}, format="json")
    assert weak.status_code == 400
    done = c.post("/api/v1/auth/password/reset/complete/", {"token": token, "new_password": NEW_PASSWORD}, format="json")
    assert done.status_code == 200


# --- assisted recovery ----------------------------------------------------------------------------


@pytest.mark.django_db
def test_assisted_recovery_needs_two_officers_and_trusts_the_new_device(account, membership, family_group):
    kofi, esi, ama = (_member(n, family_group) for n in ("kofi", "esi", "ama"))
    _officer(kofi, family_group)
    _officer(esi, family_group)
    _login(username="ama", device="old-phone")  # her only trusted device - now lost
    with pytest.raises(PermissionDeniedError):
        recovery.start_assisted(actor=account, family_group=family_group, username="ama", verification_method="in_person",
                                verification_notes="Met her at the family house and checked her Ghana card.")
    with pytest.raises(ValidationPlatformError):
        recovery.start_assisted(actor=kofi, family_group=family_group, username="ama", verification_method="in_person",
                                verification_notes="ok")
    rec = recovery.start_assisted(actor=kofi, family_group=family_group, username="ama", verification_method="in_person",
                                  verification_notes="Met her at the family house and checked her Ghana card.")
    with pytest.raises(PermissionDeniedError):  # an officer in the family needs someone else to issue it
        recovery.approve_assisted(actor=kofi, recovery=rec)
    code = recovery.approve_assisted(actor=esi, recovery=rec)
    assert re.fullmatch(r"[0-9A-F]{4}(-[0-9A-F]{4}){3}", code)
    with pytest.raises(ValidationPlatformError):
        recovery.complete_assisted(request=_request(), username="ama", code="0000-0000-0000-0000", new_password=NEW_PASSWORD)
    recovery.complete_assisted(request=_request(), username="ama", code=code.lower(), new_password=NEW_PASSWORD,
                               device_fingerprint="new-phone", device_label="New phone")
    rec.refresh_from_db()
    assert rec.status == "used" and rec.code_hash == ""
    # The new phone signs in straight away; any other new device still needs approval.
    services.login_with_password(request=_request(), username="ama", password=NEW_PASSWORD, device_fingerprint="new-phone",
                                 device_label="New phone")
    assert RegisteredDevice.objects.get(account=ama, device_label="New phone").verification_method == "assisted_recovery"


@pytest.mark.django_db
def test_nobody_recovers_their_own_account(account, membership, family_group):
    kofi, esi = _member("kofi", family_group), _member("esi", family_group)
    _officer(kofi, family_group)
    _officer(esi, family_group)
    with pytest.raises(PermissionDeniedError):
        recovery.start_assisted(actor=kofi, family_group=family_group, username="kofi", verification_method="in_person",
                                verification_notes="I am definitely myself, honestly.")
    rec = recovery.start_assisted(actor=kofi, family_group=family_group, username="esi", verification_method="video_call",
                                  verification_notes="Video call; she answered three family questions correctly.")
    with pytest.raises(PermissionDeniedError):
        recovery.approve_assisted(actor=esi, recovery=rec)  # the account owner can't approve


@pytest.mark.django_db
def test_recovery_codes_lock_after_five_wrong_tries_and_can_remove_the_authenticator(account, membership, family_group):
    kofi, esi, ama = (_member(n, family_group) for n in ("kofi", "esi", "ama"))
    _officer(kofi, family_group)
    _officer(esi, family_group)
    TotpAuthenticator.objects.create(account=ama, secret_encrypted="x", confirmed_at=timezone.now())
    rec = recovery.start_assisted(actor=kofi, family_group=family_group, username="ama", verification_method="in_person",
                                  verification_notes="In person at the reunion, with her national ID.", reset_authenticator=True)
    code = recovery.approve_assisted(actor=esi, recovery=rec)
    for _ in range(5):
        with pytest.raises(ValidationPlatformError):
            recovery.complete_assisted(request=_request(), username="ama", code="WRONG", new_password=NEW_PASSWORD)
    with pytest.raises(ValidationPlatformError):
        recovery.complete_assisted(request=_request(), username="ama", code=code, new_password=NEW_PASSWORD)
    rec.refresh_from_db()
    assert rec.status == "cancelled"
    rec2 = recovery.start_assisted(actor=kofi, family_group=family_group, username="ama", verification_method="in_person",
                                   verification_notes="Second attempt, in person, ID checked again.", reset_authenticator=True)
    code = recovery.approve_assisted(actor=esi, recovery=rec2)
    recovery.complete_assisted(request=_request(), username="ama", code=code, new_password=NEW_PASSWORD)
    assert not TotpAuthenticator.objects.filter(account=ama).exists()


@pytest.mark.django_db
def test_unused_recovery_codes_expire(account, membership, family_group):
    kofi, esi, ama = (_member(n, family_group) for n in ("kofi", "esi", "ama"))
    _officer(kofi, family_group)
    _officer(esi, family_group)
    rec = recovery.start_assisted(actor=kofi, family_group=family_group, username="ama", verification_method="in_person",
                                  verification_notes="Checked in person with her passport.")
    code = recovery.approve_assisted(actor=esi, recovery=rec)
    AssistedRecovery.objects.filter(id=rec.id).update(expires_at=timezone.now() - datetime.timedelta(minutes=1))
    assert recovery.expire_recoveries() == 1
    with pytest.raises(ValidationPlatformError):
        recovery.complete_assisted(request=_request(), username="ama", code=code, new_password=NEW_PASSWORD)


@pytest.mark.django_db
def test_assisted_recovery_api(account, membership, family_group):
    kofi, esi, _ = (_member(n, family_group) for n in ("kofi", "esi", "ama"))
    _officer(kofi, family_group)
    _officer(esi, family_group)

    def client(username):
        _, token = services.login_with_password(request=_request(), username=username, password=PASSWORD,
                                                device_fingerprint=f"{username}-d", family_group_id=str(family_group.id))
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
        return c

    assert client("ada").get("/api/v1/auth/recovery/").status_code == 403
    started = client("kofi").post("/api/v1/auth/recovery/", {"username": "ama", "verification_method": "in_person",
                                                             "verification_notes": "Met in person and checked her ID card."}, format="json")
    assert started.status_code == 201 and started.json()["can_approve"] is False  # an officer can't issue their own
    row = next(r for r in client("esi").get("/api/v1/auth/recovery/").json() if r["id"] == started.json()["id"])
    assert row["can_approve"] is True
    approved = client("esi").post(f"/api/v1/auth/recovery/{started.json()['id']}/", {"action": "approve"}, format="json").json()
    done = APIClient().post("/api/v1/auth/recovery/complete/", {"username": "ama", "code": approved["code"], "new_password": NEW_PASSWORD,
                                                                "device_fingerprint": "ama-new", "device_label": "New"}, format="json")
    assert done.status_code == 200



@pytest.mark.django_db(transaction=True)
def test_reset_email_goes_out_only_after_commit_and_survives_a_missing_broker(account, monkeypatch):
    """Review finding: sending inline made real accounts slower to answer."""
    from apps.platform.notifications import tasks

    _verified_email(account)
    mail.outbox.clear()

    def no_broker(*args, **kwargs):
        raise ConnectionError("broker down")

    monkeypatch.setattr(tasks.send_security_email_task, "apply_async", no_broker)
    monkeypatch.undo()  # restore the real _send_later (the autouse fixture patched it)
    monkeypatch.setattr(tasks.send_security_email_task, "apply_async", no_broker)
    recovery.request_reset(request=_request(), username="ada")
    assert "#token=" in mail.outbox[-1].body  # sent inline after commit, link uses a fragment


@pytest.mark.django_db
def test_the_console_alone_may_issue_a_code_it_started(family_group, account, membership):
    """The console alone is enough."""
    import datetime

    from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1975, 1, 1))
    holder = UserAccount.objects.create_user(username="admin", password=PASSWORD, person=person, is_staff=True,
                                             is_console_holder=True)
    ConsoleOffice.objects.create(holder=holder, steward=membership.person)
    ama_person = Person.objects.create(legal_name="Ama Lost", date_of_birth=datetime.date(1990, 1, 1))
    ama = UserAccount.objects.create_user(username="ama2", password=PASSWORD, person=ama_person)
    from apps.departments.families.models import FamilyMembership

    FamilyMembership.objects.create(family_group=family_group, person=ama_person, status="active")
    rec = recovery.start_assisted(actor=holder, family_group=family_group, username="ama2", verification_method="in_person",
                                  verification_notes="Met her at the family house and checked her Ghana card.")
    assert recovery.may_issue(holder, rec)
    assert recovery.approve_assisted(actor=holder, recovery=rec)


@pytest.mark.django_db
def test_a_code_that_was_not_sent_leaves_nothing_to_wait_for(account, monkeypatch):
    """PH-004: a failed send doesn't start the one-minute wait or claim that a code was emailed."""
    def refuse(*_args, **_kwargs):
        raise channels.ChannelError("AnymailRequestsAPIError")

    with monkeypatch.context() as m:
        m.setattr(channels, "send_security_email", refuse)
        with pytest.raises(ValidationPlatformError, match="couldn't be sent"):
            contacts.add_email(account=account, address="ada@example.org")
    contact = ContactMethod.objects.get(account=account, address="ada@example.org")
    assert contacts.contact_dict(contact)["code_waiting"] is False
    contacts.send_code(contact)  # straight away, no wait
    assert contacts.contact_dict(contact)["code_waiting"] is True
    with pytest.raises(ValidationPlatformError, match="just sent"):
        contacts.send_code(contact)
