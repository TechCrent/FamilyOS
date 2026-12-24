"""Emergency shutdown: who may, what stays open, what stops, and how it ends."""
import datetime
from io import StringIO

import pytest
from celery import shared_task
from django.core.cache import cache
from django.core.management import call_command
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import APIClient

from apps.departments.ops import pause
from apps.departments.ops.middleware import PauseMiddleware
from apps.departments.ops.models import HealthSnapshot, ServicePause
from apps.platform.audit.models import AuditRecord
from apps.platform.authn import totp
from apps.platform.authn.models import AuthenticationEvent, AuthSession, TotpAuthenticator
from apps.platform.authn.services import login_with_password
from apps.platform.common import crypto
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

PASSWORD = "CorrectHorseBattery1!"
SECRET = totp.new_secret()
SHUT = {"word": "SHUT DOWN", "reason": "Someone has my phone"}
LIFT = {"username": "admin", "word": "TURN ON"}


def _request():
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    return request


def _client(token=None):
    c = APIClient()
    if token:
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return c


def fresh_code(offset=0):
    """A code that is valid now and not yet used (the account's last used step is wound back first)."""
    step = totp.current_step() + offset
    TotpAuthenticator.objects.filter(account__is_console_holder=True).update(last_used_step=step - 3)
    return totp.code_at_step(SECRET, step)


@pytest.fixture
def office(account, membership, family_group):
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1975, 1, 1))
    holder = UserAccount.objects.create_user(username="admin", password=PASSWORD, person=person, is_staff=True,
                                             is_console_holder=True)
    ConsoleOffice.objects.create(holder=holder, steward=membership.person)
    session, token = login_with_password(request=_request(), username="admin", password=PASSWORD,
                                         device_fingerprint="console-laptop", device_label="Console laptop")
    TotpAuthenticator.objects.create(account=holder, secret_encrypted=crypto.encrypt(SECRET, "authn.totp_seed"),
                                     confirmed_at=timezone.now())
    return holder, session, _client(token)


def body(code=None, **over):
    return {"password": PASSWORD, "code": code or fresh_code(), **SHUT, **over}


def lift_body(code=None, **over):
    return {**LIFT, "password": PASSWORD, "code": code or fresh_code(), **over}


# ---- the public answer ------------------------------------------------------------------------


@pytest.mark.django_db
def test_paused_answer_is_public_and_says_only_yes_or_no():
    c = _client()
    r = c.get("/api/v1/ops/paused/")
    assert r.status_code == 200 and r.json() == {"paused": False}
    pause.start(reason="test")
    r = c.get("/api/v1/ops/paused/")
    assert r.status_code == 200 and r.json() == {"paused": True}
    assert r["Cache-Control"] == "no-store"


# ---- who may shut down --------------------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_only_the_console_manager_on_the_console_may_ask(office, account, membership):
    holder, session, console = office
    assert console.get("/api/v1/ops/shutdown/").json() == {"paused": False, "last": None}
    assert _client().get("/api/v1/ops/shutdown/").status_code in (401, 403)
    assert _client().post("/api/v1/ops/shutdown/", body(), format="json").status_code in (401, 403)
    # An ordinary family sign-in (here: the console holder's own account is the only one with a console surface).
    member = UserAccount.objects.create_user(username="kofi", password=PASSWORD,
                                             person=Person.objects.create(legal_name="Kofi", date_of_birth=datetime.date(1990, 1, 1)))
    _, token = login_with_password(request=_request(), username="kofi", password=PASSWORD, device_fingerprint="kofi-phone")
    phone = _client(token)
    assert phone.get("/api/v1/ops/shutdown/").status_code == 403
    r = phone.post("/api/v1/ops/shutdown/", body(), format="json")
    assert r.status_code == 403
    assert not ServicePause.objects.exists()
    assert member.id  # (created, only to sign in)


@pytest.mark.django_db
def test_wrong_password_code_or_word_is_refused_with_one_message(office):
    holder, session, console = office
    wrong_password = console.post("/api/v1/ops/shutdown/", body(password="nope"), format="json")
    wrong_code = console.post("/api/v1/ops/shutdown/", body(code="000000"), format="json")
    wrong_word = console.post("/api/v1/ops/shutdown/", body(word="shut it"), format="json")
    missing_code = console.post("/api/v1/ops/shutdown/", {"password": PASSWORD, **SHUT}, format="json")
    assert {r.status_code for r in (wrong_password, wrong_code, wrong_word, missing_code)} == {403}
    messages = {r.json()["error"]["message"] for r in (wrong_password, wrong_code, wrong_word, missing_code)}
    assert len(messages) == 1
    assert not ServicePause.objects.exists() and not pause.is_paused()


@pytest.mark.django_db
def test_a_reason_is_needed_and_the_sign_out_choice_must_be_a_yes_or_no(office):
    holder, session, console = office
    assert console.post("/api/v1/ops/shutdown/", body(reason="  "), format="json").status_code == 400
    assert console.post("/api/v1/ops/shutdown/", body(sign_out_everyone="yes"), format="json").status_code == 400
    assert not ServicePause.objects.exists()


@pytest.mark.django_db
def test_a_recent_step_up_does_not_stand_in_for_the_password_and_code(office):
    holder, session, console = office
    session.step_up_at = timezone.now()
    session.save(update_fields=["step_up_at"])
    r = console.post("/api/v1/ops/shutdown/", body(code="000000"), format="json")
    assert r.status_code == 403 and not pause.is_paused()


@pytest.mark.django_db
def test_a_wrong_password_does_not_use_up_the_code(office):
    holder, session, console = office
    code = fresh_code()
    assert console.post("/api/v1/ops/shutdown/", body(code=code, password="nope"), format="json").status_code == 403
    assert console.post("/api/v1/ops/shutdown/", body(code=code), format="json").status_code == 200


@pytest.mark.django_db
def test_repeated_wrong_tries_end_the_session_like_any_other_step_up(office, settings):
    holder, session, console = office
    settings.STEP_UP_MAX_FAILURES = 3
    for _ in range(3):
        console.post("/api/v1/ops/shutdown/", body(code="000000"), format="json")
    session.refresh_from_db()
    assert not session.is_active
    assert console.get("/api/v1/ops/shutdown/").status_code in (401, 403)


# ---- shutting down -----------------------------------------------------------------------------


@pytest.mark.django_db
def test_shutdown_pauses_and_is_audited_with_who_and_why(office, family_group):
    holder, session, console = office
    r = console.post("/api/v1/ops/shutdown/", body(), format="json")
    assert r.status_code == 200 and r.json() == {"paused": True}
    assert pause.is_paused()
    row = ServicePause.objects.get()
    assert row.active and row.started_by == holder and row.reason == SHUT["reason"]
    assert "Family affairs manager" in row.started_by_label
    audit = AuditRecord.objects.get(action="ops.service_paused", family_group=family_group)
    assert SHUT["reason"] in audit.summary
    # Paused: even the console's own question is answered with 503 now (but the public answer works).
    assert console.get("/api/v1/ops/shutdown/").status_code == 503
    assert _client().get("/api/v1/ops/paused/").json() == {"paused": True}


@pytest.mark.django_db
def test_shutdown_twice_is_one_episode(office):
    holder, session, console = office
    first, started = pause.start(account=holder, reason="a")
    again, started_again = pause.start(account=holder, reason="b")
    assert started and not started_again and first.id == again.id
    assert ServicePause.objects.count() == 1


@pytest.mark.django_db
def test_nobody_is_signed_out_unless_asked(office, account):
    holder, session, console = office
    other, _ = AuthSession.issue(account=account)
    assert console.post("/api/v1/ops/shutdown/", body(), format="json").status_code == 200
    other.refresh_from_db(), session.refresh_from_db()
    assert other.is_active and session.is_active
    assert ServicePause.objects.get().sessions_ended == 0


@pytest.mark.django_db
def test_sign_out_everyone_ends_every_session_of_every_app_and_the_console(office, account):
    holder, session, console = office
    phone, _ = AuthSession.issue(account=account, surface="family")
    circle, _ = AuthSession.issue(account=account, surface="circle")
    child = AuthSession.objects.create(account=account, parent=phone, token_hash="x" * 64, surface="familyai",
                                       last_activity_at=timezone.now())
    r = console.post("/api/v1/ops/shutdown/", body(sign_out_everyone=True), format="json")
    assert r.status_code == 200
    for s in (session, phone, circle, child):
        s.refresh_from_db()
        assert not s.is_active and s.revoked_at is not None
    assert ServicePause.objects.get().sessions_ended >= 4
    assert not AuthSession.objects.filter(is_active=True).exists()


# ---- what stays open ----------------------------------------------------------------------------


@pytest.mark.parametrize("method,path,expected", [
    ("GET", "/api/v1/health/", True),
    ("HEAD", "/api/v1/health/", True),
    ("GET", "/api/v1/health/ready/", True),
    ("HEAD", "/api/v1/health/ready/", True),
    ("GET", "/api/v1/health/ready", True),
    ("GET", "/api/v1/ops/paused/", True),
    ("HEAD", "/api/v1/ops/paused/", True),
    ("POST", "/api/v1/ops/shutdown/lift/", True),
    ("POST", "/api/v1/ops/shutdown/lift", True),
    # the right paths, the wrong method
    ("POST", "/api/v1/health/ready/", False),
    ("DELETE", "/api/v1/ops/paused/", False),
    ("GET", "/api/v1/ops/shutdown/lift/", False),
    ("POST", "/api/v1/ops/paused/", False),
    # everything else
    ("GET", "/api/v1/auth/me/", False),
    ("GET", "/api/v1/ops/shutdown/", False),
    ("POST", "/api/v1/ops/shutdown/", False),
    ("GET", "/api/v1/ops/status/", False),
    ("GET", "/", False),
    ("GET", "", False),
    # bypass attempts: case, doubled slashes, dots, encoded characters, suffixes, other spellings
    ("GET", "/API/V1/HEALTH/", False),
    ("GET", "/api/v1/Health/ready/", False),
    ("GET", "//api/v1/health/", False),
    ("GET", "/api/v1//health/ready/", False),
    ("GET", "/api/v1/health//", False),
    ("GET", "/api/v1/ops/paused//", False),
    ("GET", "/api/v1/health/../auth/me/", False),
    ("GET", "/api/v1/health/./", False),
    ("GET", "/api/v1/health/%2e%2e/auth/me/", False),
    ("GET", "/api/v1/health%2F..%2Fauth/me/", False),
    ("GET", "/api/v1/health/ready/extra/", False),
    ("GET", "/api/v1/health/ready/\n", False),
    ("GET", "/api/v1/health/ready/;x", False),
    ("GET", "/api/v1/health/ready/?", False),
    ("GET", "/api/v1/health\\ready/", False),
    ("GET", "/api/v1/ops/paused/x", False),
    ("GET", "/api/v1/ops/paused/\u200b", False),
    ("GET", "/api/v1/ops/shutdown/lift/../", False),
    ("GET", "api/v1/health/", False),
    ("OPTIONS", "/api/v1/auth/me/", False),
])
def test_what_the_allowlist_lets_through(method, path, expected):
    assert pause.allowed(method, path) is expected


def test_a_preflight_is_let_through_but_only_as_a_preflight():
    assert pause.allowed("OPTIONS", "/api/v1/auth/login/", preflight=True)
    assert not pause.allowed("POST", "/api/v1/auth/login/", preflight=True)
    assert not pause.allowed("OPTIONS", "/api/v1/auth/login/", preflight=False)


@pytest.mark.django_db
def test_while_paused_everything_else_gets_the_agreed_503(office):
    holder, session, console = office
    pause.start(reason="test")
    token_client = console
    for method, path in [("get", "/api/v1/auth/me/"), ("post", "/api/v1/auth/login/"), ("head", "/api/v1/files/"),
                         ("get", "/api/v1/ops/status/"), ("get", "/api/v1/health/../auth/me/"),
                         ("get", "/API/V1/AUTH/ME/"), ("get", "/api/v1//auth/me/"), ("get", "/nowhere/"),
                         ("options", "/api/v1/auth/me/")]:
        r = getattr(token_client, method)(path)
        assert r.status_code == 503, (method, path)
        assert r["Retry-After"] == "60"
        assert r["X-Request-ID"]
        if method != "head":
            assert r.json() == {"error": {"code": "service_paused", "message": "Paused.", "details": None}}


@pytest.mark.django_db
def test_the_health_check_and_the_public_answer_keep_working_while_paused():
    pause.start(reason="test")
    c = _client()
    assert c.get("/api/v1/health/ready/").status_code == 200
    assert c.head("/api/v1/health/ready/").status_code == 200
    assert c.get("/api/v1/health/").status_code == 200
    assert c.get("/api/v1/ops/paused/").json() == {"paused": True}


def test_a_preflight_passes_the_middleware_while_paused(db):
    pause.start(reason="test")
    reached = []
    middleware = PauseMiddleware(lambda request: reached.append(request) or "through")
    factory = RequestFactory()
    preflight = factory.options("/api/v1/auth/login/", HTTP_ORIGIN="http://x", HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST")
    assert middleware(preflight) == "through"
    plain = factory.options("/api/v1/auth/login/")
    assert middleware(plain).status_code == 503


def test_not_paused_means_the_middleware_changes_nothing(db):
    middleware = PauseMiddleware(lambda request: "through")
    assert middleware(RequestFactory().get("/api/v1/auth/me/")) == "through"


# ---- if the state can't be read ---------------------------------------------------------------


@pytest.mark.django_db
def test_an_unreadable_state_behaves_as_not_paused_and_says_so(monkeypatch, caplog):
    pause.start(reason="test")
    cache.clear()

    def broken(*a, **k):
        raise RuntimeError("database gone")

    monkeypatch.setattr(ServicePause.objects, "filter", broken)
    with caplog.at_level("ERROR", logger="apps.departments.ops.pause"):
        assert pause.is_paused() is False
    assert "unreadable" in caplog.text


@pytest.mark.django_db
def test_a_broken_cache_falls_back_to_the_database(monkeypatch):
    pause.start(reason="test")

    def broken(*a, **k):
        raise RuntimeError("redis gone")

    monkeypatch.setattr(pause.cache, "get", broken)
    monkeypatch.setattr(pause.cache, "set", broken)
    assert pause.is_paused() is True


@pytest.mark.django_db
def test_the_state_is_cached_briefly_and_dropped_on_change(django_assert_num_queries):
    assert pause.is_paused() is False
    with django_assert_num_queries(0):
        assert pause.is_paused() is False
    pause.start(reason="test")
    assert pause.is_paused() is True
    pause.end(how="command")
    assert pause.is_paused() is False


# ---- background work -----------------------------------------------------------------------------

RAN = []


@shared_task
def _probe(tag="x"):
    RAN.append(tag)
    return tag


@pytest.mark.django_db
def test_no_task_does_work_while_paused_and_they_carry_on_after():
    RAN.clear()
    assert _probe.apply(args=["a"]).result == "a"
    pause.start(reason="test")
    assert _probe.apply(args=["b"]).result is None
    assert _probe.apply_async(args=["c"]).result is None
    assert RAN == ["a"]
    assert _probe("direct") == "direct"  # a plain call in code isn't a started task
    pause.end(how="command")
    assert _probe.apply(args=["d"]).result == "d"
    assert RAN == ["a", "direct", "d"]


@pytest.mark.django_db
def test_the_scheduled_health_snapshot_is_skipped_then_resumes():
    from apps.departments.ops.tasks import record_health_snapshot_task

    pause.start(reason="test")
    record_health_snapshot_task.apply()
    assert not HealthSnapshot.objects.exists()
    pause.end(how="command")
    record_health_snapshot_task.apply()
    assert HealthSnapshot.objects.exists()


def test_every_task_in_the_system_runs_through_the_gate():
    from config.celery import app

    app.loader.import_default_modules()
    from apps.departments.ops.celery_gate import PausableTask

    ours = [t for name, t in app.tasks.items() if name.startswith("apps.")]
    assert ours and all(isinstance(t, PausableTask) for t in ours)


# ---- email and push ----------------------------------------------------------------------------


@pytest.mark.django_db
def test_no_email_or_push_leaves_while_paused(settings, mailoutbox):
    from apps.platform.notifications import channels

    settings.PUSH_PROVIDER = "expo"
    pause.start(reason="test")
    with pytest.raises(channels.ChannelError, match="paused"):
        channels.send_email("a@example.com", "Hello", "text")
    with pytest.raises(channels.ChannelError, match="paused"):
        channels.send_push("ExponentPushToken[abcdefghij]", "t", "b")
    with pytest.raises(channels.ChannelError, match="paused"):
        channels.send_security_email("a@example.com", "Hello", "text")
    assert mailoutbox == []
    pause.end(how="command")
    channels.send_email("a@example.com", "Hello", "text")
    assert len(mailoutbox) == 1


def _queued(account, created_ago):
    from apps.platform.notifications.models import Notification, NotificationDelivery

    n = Notification.objects.create(recipient=account, department="D13", title="t", body="b")
    d = NotificationDelivery.objects.create(notification=n, channel="email", status="queued")
    NotificationDelivery.objects.filter(id=d.id).update(created_at=timezone.now() - created_ago)
    return d


@pytest.mark.django_db
def test_waiting_deliveries_stay_waiting_then_go_once_unless_stale(account, settings):
    from apps.platform.notifications.tasks import retry_queued_deliveries, send_external_delivery

    settings.PAUSE_STALE_DELIVERY_HOURS = 6
    row, _ = pause.start(reason="test")
    ServicePause.objects.filter(id=row.id).update(started_at=timezone.now() - datetime.timedelta(hours=12))
    fresh = _queued(account, datetime.timedelta(minutes=30))
    stale = _queued(account, datetime.timedelta(hours=8))
    retry_queued_deliveries.apply()
    send_external_delivery.apply(args=[str(fresh.id)])
    fresh.refresh_from_db(), stale.refresh_from_db()
    assert fresh.status == "queued" and stale.status == "queued"  # nothing was touched, nothing deleted
    pause.end(how="command")
    fresh.refresh_from_db(), stale.refresh_from_db()
    assert fresh.status == "queued"  # the ordinary sweep sends it, once
    assert stale.status == "skipped_paused"


# ---- the assistant ---------------------------------------------------------------------------------


@pytest.mark.django_db
def test_the_assistant_is_not_asked_while_paused():
    from apps.platform.assistant.providers import ask
    from apps.platform.assistant.providers.base import ProviderUnavailable

    pause.start(reason="test")
    with pytest.raises(ProviderUnavailable):
        ask("chat")


@pytest.mark.django_db
def test_a_question_under_way_stops_at_its_next_step(monkeypatch):
    from pydantic_ai.messages import ModelResponse, ToolCallPart
    from pydantic_ai.models.function import AgentInfo, FunctionModel

    from apps.platform.assistant import agent

    calls = []

    def lookup(ctx) -> str:
        """Look something up."""
        calls.append(1)
        cache.set(pause.CACHE_KEY, 1, 60)  # the shutdown arrives (from another process) while the question is worked on
        return "found"

    async def model(messages, info: AgentInfo):
        return ModelResponse(parts=[ToolCallPart(tool_name="lookup", args={})])

    async def stream(messages, info: AgentInfo):
        from pydantic_ai.models.function import DeltaToolCall

        yield {0: DeltaToolCall(name="lookup", json_args="{}")}

    class Deps:
        progress = None

    assert pause.is_paused() is False  # (and now remembered)

    reply = agent.run(model=FunctionModel(model, stream_function=stream), settings={}, instructions="x", prompt="q",
                      history=[], tools=[lookup], deps=Deps())
    assert calls == [1]  # the second step never ran its tool
    assert reply.output is None


# ---- lifting ------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_lifting_works_with_no_session_and_creates_none(office):
    holder, session, console = office
    pause.start(account=holder, reason="test")
    sessions_before = AuthSession.objects.count()
    r = _client().post("/api/v1/ops/shutdown/lift/", lift_body(), format="json")
    assert r.status_code == 200 and r.json() == {"paused": False}
    assert not pause.is_paused()
    assert AuthSession.objects.count() == sessions_before
    assert "Authorization" not in r and not r.cookies
    row = ServicePause.objects.get()
    assert not row.active and row.ended_how == "lift" and row.ended_by == holder and row.ended_at
    assert AuditRecord.objects.filter(action="ops.service_resumed").exists()
    assert _client().get("/api/v1/ops/paused/").json() == {"paused": False}


@pytest.mark.django_db
def test_lifting_after_everyone_was_signed_out(office):
    holder, session, console = office
    assert console.post("/api/v1/ops/shutdown/", body(sign_out_everyone=True), format="json").status_code == 200
    assert _client().post("/api/v1/ops/shutdown/lift/", lift_body(), format="json").status_code == 200
    assert not pause.is_paused()


@pytest.mark.django_db
def test_every_wrong_detail_on_lifting_gives_the_same_answer(office, account):
    holder, session, console = office
    pause.start(account=holder, reason="test")
    c = _client()
    attempts = [
        lift_body(password="nope"),
        lift_body(code="000000"),
        lift_body(word="turn it on"),
        lift_body(username="nobody-by-this-name"),
        lift_body(username=account.username, password=PASSWORD),  # a real account, but not the console's
        {**lift_body(), "code": ""},
        {"word": "TURN ON"},
    ]
    answers = []
    for a in attempts:
        cache.delete_many([k for k in ("throttle_service_lift_minute_127.0.0.1", "throttle_service_lift_hour_127.0.0.1")])
        answers.append(c.post("/api/v1/ops/shutdown/lift/", a, format="json"))
    assert {r.status_code for r in answers} == {403}
    assert len({r.content for r in answers}) == 1
    assert pause.is_paused()


@pytest.mark.django_db
def test_a_code_cannot_be_used_twice(office):
    holder, session, console = office
    pause.start(account=holder, reason="test")
    code = fresh_code()
    c = _client()
    assert c.post("/api/v1/ops/shutdown/lift/", lift_body(code=code, password="nope"), format="json").status_code == 403
    assert c.post("/api/v1/ops/shutdown/lift/", lift_body(code=code), format="json").status_code == 200
    pause.start(account=holder, reason="again")
    replay = c.post("/api/v1/ops/shutdown/lift/", {**lift_body(code=code)}, format="json")
    assert replay.status_code == 403 and pause.is_paused()


@pytest.mark.django_db
def test_lifting_is_rate_limited_per_address(office):
    holder, session, console = office
    pause.start(account=holder, reason="test")
    c = _client()
    codes = [c.post("/api/v1/ops/shutdown/lift/", lift_body(code="000000"), format="json").status_code for _ in range(7)]
    assert codes[:5] == [403] * 5
    assert 429 in codes[5:]
    assert pause.is_paused()


@pytest.mark.django_db
def test_lifting_shares_the_sign_in_lockout(office, settings):
    holder, session, console = office
    settings.LOGIN_MAX_FAILURES = 3
    pause.start(account=holder, reason="test")
    c = _client()
    for _ in range(3):
        assert c.post("/api/v1/ops/shutdown/lift/", lift_body(password="nope"), format="json").status_code == 403
    assert AuthenticationEvent.objects.filter(event_type="login_failed", details__username="admin").count() == 3
    # Locked out: even the right details are refused, with the same answer, until the window passes.
    assert c.post("/api/v1/ops/shutdown/lift/", lift_body(), format="json").status_code == 403
    assert pause.is_paused()


@pytest.mark.django_db
def test_a_strangers_wrong_tries_dont_stop_the_manager_lifting(office, settings):
    holder, session, console = office
    settings.LOGIN_MAX_FAILURES = 3
    pause.start(account=holder, reason="test")
    c = _client()
    for _ in range(4):
        c.post("/api/v1/ops/shutdown/lift/", lift_body(password="nope"), format="json", REMOTE_ADDR="203.0.113.9")
    assert c.post("/api/v1/ops/shutdown/lift/", lift_body(), format="json", REMOTE_ADDR="203.0.113.9").status_code == 403
    assert c.post("/api/v1/ops/shutdown/lift/", lift_body(), format="json", REMOTE_ADDR="198.51.100.4").status_code == 200
    assert not pause.is_paused()


@pytest.mark.django_db
def test_wrong_tries_from_everywhere_still_lock_the_lift_form(office, settings):
    from apps.departments.ops.pause_access import LIFT_EVERYWHERE_TIMES

    holder, session, console = office
    settings.LOGIN_MAX_FAILURES = 1
    pause.start(account=holder, reason="test")
    for i in range(LIFT_EVERYWHERE_TIMES):
        AuthenticationEvent.objects.create(event_type="login_failed", success=False, ip_address=f"203.0.113.{i + 1}",
                                           details={"username": "admin"})
    r = _client().post("/api/v1/ops/shutdown/lift/", lift_body(), format="json", REMOTE_ADDR="198.51.100.4")
    assert r.status_code == 403 and pause.is_paused()


@pytest.mark.django_db
def test_lifting_when_not_paused_changes_nothing(office):
    holder, session, console = office
    r = _client().post("/api/v1/ops/shutdown/lift/", lift_body(), format="json")
    assert r.status_code == 200 and r.json() == {"paused": False}
    assert not ServicePause.objects.exists()


# ---- the server's own commands ----------------------------------------------------------------------


@pytest.mark.django_db
def test_the_server_commands_pause_and_resume(office, account):
    holder, session, console = office
    out = StringIO()
    call_command("pause_services", reason="Server was reached by a stranger", sign_out_everyone=True, stdout=out)
    assert out.getvalue().strip() == "Paused."
    assert pause.is_paused()
    session.refresh_from_db()
    assert not session.is_active
    row = ServicePause.objects.get()
    assert row.started_by is None and "Server operator" in row.started_by_label and row.sign_out_everyone
    out = StringIO()
    call_command("pause_services", reason="again", stdout=out)
    assert "already paused" in out.getvalue()
    out = StringIO()
    call_command("resume_services", stdout=out)
    assert out.getvalue().strip() == "Resumed."
    assert not pause.is_paused()
    row.refresh_from_db()
    assert row.ended_how == "command" and not row.active
    out = StringIO()
    call_command("resume_services", stdout=out)
    assert "not paused" in out.getvalue()
    actions = set(AuditRecord.objects.values_list("action", flat=True))
    assert {"ops.service_paused", "ops.service_resumed"} <= actions


@pytest.mark.django_db
def test_the_pause_command_needs_a_reason():
    from django.core.management.base import CommandError

    with pytest.raises(CommandError):
        call_command("pause_services", reason="  ")
    assert not ServicePause.objects.exists()
