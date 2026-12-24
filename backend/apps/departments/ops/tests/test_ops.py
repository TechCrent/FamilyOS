"""D20 Phase 1: environments, health, inventory, logging, operator access."""

import datetime
import io
import json
import logging
import os
import subprocess
import sys
from pathlib import Path

import pytest
from django.core.management import call_command
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.audit.models import AuditRecord
from apps.platform.authn.services import login_with_password
from apps.departments.ops import checks, services
from apps.departments.ops.environment import configuration_problems
from apps.departments.ops.logging import JsonFormatter, RedactSecretsFilter, redact
from apps.departments.ops.models import HealthSnapshot, InfrastructureComponent

PASSWORD = "CorrectHorseBattery1!"
BACKEND = Path(__file__).resolve().parents[4]
GOOD_KEY = "k" * 50


def _account(username, family_group, staff=False, holder=None):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    if holder is None:
        holder = staff
    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1990, 1, 1))
    account = UserAccount.objects.create_user(
        username=username, password=PASSWORD, person=person, is_staff=staff, is_console_holder=holder,
    )
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _client(username, family_group):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(
        request=request, username=username, password=PASSWORD,
        device_fingerprint=f"{username}-device", family_group_id=str(family_group.id),
    )
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


# ---- environments ------------------------------------------------------------------


def test_production_rules():
    ok = dict(environment="production", debug=False, secret_key=GOOD_KEY, allowed_hosts=["family.example"], platform_keys_configured=True)
    assert configuration_problems(**ok) == []
    assert any("DEBUG" in p for p in configuration_problems(**{**ok, "debug": True}))
    assert any("SECRET_KEY" in p for p in configuration_problems(**{**ok, "secret_key": "change-me-in-local-development"}))
    assert any("ALLOWED_HOSTS" in p for p in configuration_problems(**{**ok, "allowed_hosts": ["*"]}))
    assert any("PLATFORM_KEYS" in p for p in configuration_problems(**{**ok, "platform_keys_configured": False}))
    assert any("CACHE_USE_REDIS" in p for p in configuration_problems(**{**ok, "shared_cache": False}))
    assert configuration_problems(**{**ok, "environment": "nowhere"})[0].startswith("APP_ENVIRONMENT")
    # Development only warns.
    dev = configuration_problems(environment="development", debug=True, secret_key="change-me-in-local-development",
                                 allowed_hosts=["*"], platform_keys_configured=False)
    assert dev and all("DEBUG" not in p for p in dev)


def _import_settings(extra_env):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("APP_ENVIRONMENT", "DJANGO_", "PLATFORM_KEYS"))}
    env.update(extra_env)
    return subprocess.run([sys.executable, "-c", "import config.settings"], cwd=BACKEND, env=env, capture_output=True, text=True)


def test_production_refuses_to_start_with_unsafe_settings():
    keys = json.dumps({"active": "k1", "keys": {"k1": "A" * 43}})
    unsafe = _import_settings({"APP_ENVIRONMENT": "production", "DJANGO_DEBUG": "false", "DJANGO_SECRET_KEY": "short",
                               "PLATFORM_KEYS": keys, "DJANGO_ALLOWED_HOSTS": "*"})
    assert unsafe.returncode != 0 and "Unsafe production configuration" in unsafe.stderr
    safe_env = {"APP_ENVIRONMENT": "production", "DJANGO_DEBUG": "false", "DJANGO_SECRET_KEY": GOOD_KEY,
                "PLATFORM_KEYS": keys, "DJANGO_ALLOWED_HOSTS": "family.example", "CACHE_USE_REDIS": "true"}
    safe = _import_settings(safe_env)
    assert safe.returncode == 0, safe.stderr[-500:]
    # Without the shared cache, request-signature nonces could be replayed between server processes (R7).
    no_cache = _import_settings({**safe_env, "CACHE_USE_REDIS": "false"})
    assert no_cache.returncode != 0 and "CACHE_USE_REDIS" in no_cache.stderr
    # With keys given, so the name check is what refuses it (not the earlier missing-keys check, as on CI).
    bad_name = _import_settings({"APP_ENVIRONMENT": "prod", "PLATFORM_KEYS": keys})
    assert bad_name.returncode != 0 and "APP_ENVIRONMENT" in bad_name.stderr


# ---- health ------------------------------------------------------------------------


@pytest.mark.django_db
def test_checks_report_technical_facts_and_record_history(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.CELERY_TASK_ALWAYS_EAGER = True
    results = services.run_and_record()
    by_key = {r.key: r for r in results}
    assert by_key["database"].status == "ok" and by_key["database"].detail["pending_migrations"] == 0
    assert by_key["redis"].status == "skipped" and by_key["celery-workers"].status == "skipped"
    assert by_key["file-storage"].status in {"ok", "degraded"}
    assert by_key["platform-keys"].detail["active_key"] == "test"
    assert HealthSnapshot.objects.count() == len(results)
    assert InfrastructureComponent.objects.filter(key="database", discovered=True, last_status="ok").exists()
    # No key material anywhere in what's stored.
    stored = json.dumps([s.detail for s in HealthSnapshot.objects.all()])
    from apps.platform.common import crypto
    for key in crypto.keyring().keys.values():
        assert crypto._b64e(key) not in stored


def test_locations_never_include_credentials():
    assert checks.safe_location("redis://:s3cret@cache.local:6379/1") == "redis://cache.local:6379/1"
    assert "pw" not in checks.safe_location("postgresql://user:pw@db:5432/fos")


@pytest.mark.django_db
def test_old_snapshots_are_pruned(settings):
    from django.utils import timezone

    old = HealthSnapshot.objects.create(component_key="database", status="ok", environment="testing")
    HealthSnapshot.objects.filter(id=old.id).update(created_at=timezone.now() - datetime.timedelta(days=30))
    settings.CELERY_TASK_ALWAYS_EAGER = True
    services.run_and_record()
    assert not HealthSnapshot.objects.filter(id=old.id).exists()


@pytest.mark.django_db
def test_readiness_is_public_and_minimal(client):
    r = client.get("/api/v1/health/ready/")
    assert r.status_code == 200 and r.json() == {"ready": True, "reasons": []}
    assert client.get("/api/v1/health/").status_code == 200


@pytest.mark.django_db
def test_ops_check_command(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.CELERY_TASK_ALWAYS_EAGER = True
    out = io.StringIO()
    call_command("ops_check", "--record", stdout=out)
    text = out.getvalue()
    assert "Environment:" in text and "Database" in text and "Overall:" in text
    assert HealthSnapshot.objects.exists()


# ---- operator access ----------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_only_technical_operators_reach_ops_and_it_is_audited(family_group, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.CELERY_TASK_ALWAYS_EAGER = True
    _account("ada", family_group)
    _account("tech", family_group, staff=True)
    _account("clerk", family_group, staff=True, holder=False)
    member = _client("ada", family_group)
    for url in ("/api/v1/ops/status/", "/api/v1/ops/inventory/", "/api/v1/ops/health-history/"):
        assert member.get(url).status_code == 403
    assert member.get("/api/v1/auth/session/").json()["is_technical_operator"] is False
    clerk = _client("clerk", family_group)
    assert clerk.get("/api/v1/auth/session/").json()["is_technical_operator"] is False
    assert clerk.get("/api/v1/ops/status/").status_code == 403
    plain = _account("plain", family_group, staff=False, holder=True)
    assert plain.is_staff is False
    plain_client = _client("plain", family_group)
    assert plain_client.get("/api/v1/auth/session/").json()["is_technical_operator"] is True
    assert plain_client.get("/api/v1/ops/status/").status_code == 200
    tech = _client("tech", family_group)
    assert tech.get("/api/v1/auth/session/").json()["is_technical_operator"] is True
    r = tech.get("/api/v1/ops/status/")
    assert r.status_code == 200 and {c["key"] for c in r.json()["components"]} >= {"database", "file-storage"}
    assert AuditRecord.objects.filter(department="D20", action="ops.status.viewed").exists()


@pytest.mark.django_db
def test_technical_operators_get_no_family_data(family_group):
    """D20 rules 2, 4, 17: being staff opens the operations pages, nothing else."""
    from apps.departments.documents.models import Document  # noqa: F401  (D11 exists)
    from apps.departments.tasks import services as tasks

    ada = _account("ada", family_group)
    _account("tech", family_group, staff=True)
    tasks.create_task(account=ada, family_group=family_group, title="Ada's private errand")
    tech = _client("tech", family_group)
    assert tech.get("/api/v1/tasks/").json() == []
    assert tech.get("/api/v1/vault/vaults/").json() == []
    assert tech.get("/api/v1/messages/conversations/").json() == []
    status_text = json.dumps(tech.get("/api/v1/ops/status/").json())
    assert "errand" not in status_text and "Ada" not in status_text


@pytest.mark.django_db
def test_inventory(family_group):
    _account("tech", family_group, staff=True)
    tech = _client("tech", family_group)
    r = tech.post("/api/v1/ops/inventory/", {"key": "home-router", "name": "Home router", "kind": "network",
                                             "location": "192.168.1.1", "responsible": "Kofi"}, format="json")
    assert r.status_code == 201, r.content
    cid = r.json()["id"]
    bad = tech.post("/api/v1/ops/inventory/", {"key": "nas", "name": "NAS", "kind": "storage",
                                               "location": "admin:pw@nas.local"}, format="json")
    assert bad.status_code == 400
    assert tech.patch(f"/api/v1/ops/inventory/{cid}/", {"notes": "In the hallway cupboard"}, format="json").status_code == 200
    services.run_and_record()
    db = InfrastructureComponent.objects.get(key="database")
    # Discovered components can't be hand-edited, except who's responsible and notes.
    assert tech.patch(f"/api/v1/ops/inventory/{db.id}/", {"version": "fake"}, format="json").status_code == 400
    assert tech.patch(f"/api/v1/ops/inventory/{db.id}/", {"responsible": "Kofi"}, format="json").status_code == 200
    assert AuditRecord.objects.filter(action="ops.inventory.added").exists()


# ---- logging ---------------------------------------------------------------------------


def test_secrets_are_scrubbed_from_logs():
    text = (
        'login password=hunter2 token: abc123 Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig '
        '{"passphrase": "correct horse"} key=' + "A" * 60
    )
    out = redact(text)
    for leaked in ("hunter2", "abc123", "eyJhbGciOiJIUzI1NiJ9", "correct", "A" * 60):
        assert leaked not in out
    assert "550e8400-e29b-41d4-a716-446655440000" in redact("id 550e8400-e29b-41d4-a716-446655440000")
    # Request paths stay readable, even long ones full of ids.
    path = "/api/v1/education/institutions/550e8400-e29b-41d4-a716-446655440000/programmes/"
    assert redact(f"POST {path} 201") == f"POST {path} 201"
    record = logging.LogRecord("apps", logging.INFO, __file__, 1, "user %s set password=%s", ("ada", "hunter2"), None)
    RedactSecretsFilter().filter(record)
    assert "hunter2" not in record.getMessage() and "ada" in record.getMessage()


def test_json_log_lines():
    record = logging.LogRecord("apps.departments.ops.requests", logging.INFO, __file__, 1, "GET /x 200", None, None)
    record.request_id, record.status = "req-123", 200
    data = json.loads(JsonFormatter(environment="testing").format(record))
    assert data["request_id"] == "req-123" and data["status"] == 200 and data["environment"] == "testing"


@pytest.mark.django_db
def test_one_request_id_for_response_logs_and_audit(client, caplog):
    caplog.set_level(logging.INFO, logger="apps.departments.ops.requests")
    r = client.get("/api/v1/health/", HTTP_X_REQUEST_ID="trace-abc-123")
    assert r["X-Request-ID"] == "trace-abc-123"
    line = next(rec for rec in caplog.records if rec.name == "apps.departments.ops.requests")
    assert line.status == 200 and line.path == "/api/v1/health/"
    # An unsafe incoming id (log injection) is replaced.
    r = client.get("/api/v1/health/", HTTP_X_REQUEST_ID="bad id\nINJECTED")
    assert "INJECTED" not in r["X-Request-ID"]
    # The query string is never logged.
    client.get("/api/v1/health/?token=supersecret")
    assert all("supersecret" not in rec.getMessage() for rec in caplog.records)
