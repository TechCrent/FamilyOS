"""R1: the console locks after 15 minutes idle, risky console actions
need a fresh password-and-code check, and the console exports the family's log for a date range."""
import datetime

import pytest
from django.utils import timezone

from apps.platform.audit.models import AuditRecord
from apps.platform.audit.services import record_audit
from apps.platform.authn.models import AuthSession
from apps.platform.authn.tests.test_console_security import PASSWORD, _client, _login, setup  # noqa: F401


def _age(session_or_token_session, minutes):
    AuthSession.objects.filter(id=session_or_token_session.id).update(
        last_activity_at=timezone.now() - datetime.timedelta(minutes=minutes))


def _console_session(holder):
    return AuthSession.objects.filter(account=holder, is_active=True).latest("created_at")


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_the_console_and_the_phone_both_lock_after_15_minutes_without_use(setup, family_group, settings):
    settings.CONSOLE_IDLE_TIMEOUT_SECONDS = settings.SESSION_IDLE_TIMEOUT_SECONDS = 900  # whatever this computer uses
    holder, ada, kofi, akua, console = setup
    console_session = _console_session(holder)
    assert console_session.surface == "console"
    phone_session, phone_token = _login("kofi", "kofi-phone")
    phone = _client(phone_token, family_group)

    _age(console_session, 16)
    _age(phone_session, 14)
    r = console.get("/api/v1/auth/console/sessions/")
    assert r.status_code == 401 and r.json()["error"]["code"] == "session_idle_locked"
    assert phone.get("/api/v1/auth/sessions/").status_code == 200  # still in use a moment ago
    _age(phone_session, 16)
    r = phone.get("/api/v1/auth/sessions/")
    assert r.status_code == 401 and r.json()["error"]["code"] == "session_idle_locked"


@pytest.mark.django_db
def test_a_risky_console_action_needs_a_fresh_check(setup, family_group):
    holder, ada, kofi, akua, console = setup
    body = {"username": "newcomer", "legal_name": "New Comer", "date_of_birth": "1995-03-01",
            "family_group_id": str(family_group.id)}
    r = console.post("/api/v1/auth/console/accounts/", body, format="json")
    assert r.status_code == 403 and r.json()["error"]["code"] == "step_up_required"

    bad = console.post("/api/v1/auth/step-up/", {"password": "wrong"}, format="json")
    assert bad.status_code in (400, 403)
    ok = console.post("/api/v1/auth/step-up/", {"password": PASSWORD}, format="json")
    assert ok.status_code == 200 and ok.json()["valid_for_seconds"] == 300
    assert console.post("/api/v1/auth/console/accounts/", body, format="json").status_code in (200, 201)

    # The check lasts 5 minutes.
    AuthSession.objects.filter(id=_console_session(holder).id).update(
        step_up_at=timezone.now() - datetime.timedelta(minutes=6))
    body["username"] = "another"
    r = console.post("/api/v1/auth/console/accounts/", body, format="json")
    assert r.json()["error"]["code"] == "step_up_required"


@pytest.mark.django_db
def test_exporting_every_approval_and_the_assistant_switch_need_the_check(setup, family_group):
    holder, ada, kofi, akua, console = setup
    console.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    r = console.get("/api/v1/approvals/export/?scope=all&file=csv")
    assert r.json()["error"]["code"] == "step_up_required"
    r = console.put("/api/v1/assistant/settings/", {"enabled": False}, format="json")
    assert r.json()["error"]["code"] == "step_up_required"
    console.post("/api/v1/auth/step-up/", {"password": PASSWORD}, format="json")
    assert console.get("/api/v1/approvals/export/?scope=all&file=csv").status_code == 200


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_the_phone_apps_are_not_asked_for_the_console_check(setup, family_group):
    holder, ada, kofi, akua, console = setup
    _, token = _login("kofi", "kofi-phone")
    phone = _client(token, family_group)
    r = phone.get("/api/v1/approvals/export/?scope=mine&file=csv")
    assert r.status_code == 200


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_the_console_exports_the_log_for_a_date_range(setup, family_group):
    holder, ada, kofi, akua, console = setup
    console.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    record_audit(department="D02", action="member.updated", summary="Console changed a member's phone", actor=holder,
                 family_group=family_group, object_type="", object_id="")
    # A member's entry about a record the console can't open stays out, as on the log page.
    record_audit(department="D09", action="task.created", summary="Task created: Book the hall", actor=ada,
                 family_group=family_group, object_type="Task", object_id="1")
    today = timezone.localdate()
    url = f"/api/v1/audit/export/?from={today:%Y-%m-%d}&to={today:%Y-%m-%d}&file=csv"

    assert console.get(url).json()["error"]["code"] == "step_up_required"
    console.post("/api/v1/auth/step-up/", {"password": PASSWORD}, format="json")
    assert console.get("/api/v1/audit/export/?file=csv").status_code == 400  # dates are required
    r = console.get(url)
    assert r.status_code == 200
    import base64

    text = base64.b64decode(r.json()["base64"]).decode("utf-8-sig")
    assert "Console changed a member's phone" in text and r.json()["filename"].startswith("family-log-")
    assert "Book the hall" not in text
    assert AuditRecord.objects.filter(action="audit.exported", family_group=family_group).exists()

    # A family member can't use it.
    _, token = _login("kofi", "kofi-phone")
    phone = _client(token, family_group)
    assert phone.get(url).status_code == 403


@pytest.mark.django_db
def test_guessing_the_step_up_ends_the_session_after_five_tries(setup, family_group):
    holder, ada, kofi, akua, console = setup
    for _ in range(4):
        assert console.post("/api/v1/auth/step-up/", {"password": "not-it"}, format="json").status_code == 403
    r = console.post("/api/v1/auth/step-up/", {"password": "not-it"}, format="json")
    assert r.status_code == 403 and "signed out" in r.json()["error"]["message"]
    assert not _console_session_or_none(holder)
    from apps.platform.notifications.models import Notification

    assert Notification.objects.filter(recipient=holder, title="Signed out after wrong passwords").exists()


def _console_session_or_none(holder):
    return AuthSession.objects.filter(account=holder, is_active=True, surface="console").first()


@pytest.mark.django_db
def test_inviting_to_the_circle_needs_the_fresh_check_too(setup, family_group):
    holder, ada, kofi, akua, console = setup
    r = console.post("/api/v1/circle/invite/", {"username": "outsider1", "legal_name": "Out Sider",
                                                "date_of_birth": "1990-01-01"}, format="json")
    assert r.status_code == 403 and r.json()["error"]["code"] == "step_up_required"


@pytest.mark.django_db
def test_the_console_can_be_recovered_from_the_server_only_with_its_name_and_a_reason(setup, family_group):
    import io

    from django.core.management import CommandError, call_command

    from apps.platform.authn.models import AuthenticationEvent

    holder, ada, kofi, akua, console = setup
    with pytest.raises(CommandError):
        call_command("recover_console_holder", "--confirm", "someone-else", "--reason", "Lost the password")
    out = io.StringIO()
    call_command("recover_console_holder", "--confirm", holder.username, "--reason", "Lost the password",
                 "--reset-authenticator", stdout=out)
    holder.refresh_from_db()
    assert "shown once" in out.getvalue() and holder.must_change_password
    assert not AuthSession.objects.filter(account=holder, is_active=True).exists()
    assert AuthenticationEvent.objects.filter(account=holder, event_type="console_break_glass").exists()
    assert AuditRecord.objects.filter(action="console.break_glass", family_group=family_group).exists()


@pytest.mark.django_db
def test_console_security_alerts_also_go_by_email(setup, family_group):
    from apps.platform.notifications.models import NotificationDelivery
    from apps.platform.notifications.services import create_notification

    holder, ada, kofi, akua, console = setup
    n = create_notification(recipient=holder, department="D13", tag="security", title="Test alert", body="x")
    assert "email" in n.channels
    assert NotificationDelivery.objects.filter(notification=n, channel="email").exists()
    # Security notices email everyone, not only the console, whatever their settings.
    plain = create_notification(recipient=kofi, department="D13", tag="security", title="Test alert", body="x")
    assert "email" in plain.channels
    other = create_notification(recipient=kofi, department="D02", tag="family", title="Not security", body="x")
    assert "email" not in other.channels


@pytest.mark.django_db
def test_security_notices_email_even_with_email_switched_off(setup, family_group):
    """A confirmed email gets security notices whatever the person's settings."""
    from apps.platform.notifications.contacts import queue_external
    from apps.platform.notifications.services import create_notification, get_or_create_preferences

    holder, ada, kofi, akua, console = setup
    prefs = get_or_create_preferences(account=kofi)
    prefs.channels_enabled = {"in_app": True, "email": False}
    prefs.save()
    n = create_notification(recipient=kofi, department="D13", tag="security", title="New sign-in", body="x")
    assert queue_external(n, "email", prefs).status != "skipped_preference"
    plain = create_notification(recipient=kofi, department="D02", tag="family", title="Not security", body="x", channels=["in_app", "email"])
    assert queue_external(plain, "email", prefs).status == "skipped_preference"
