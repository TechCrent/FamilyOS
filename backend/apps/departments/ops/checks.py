"""D20 §10 health checks. Each returns technical facts only: status, timing,
versions, counts of technical things. Never credentials, never family data.
Every check has a short timeout so a dead dependency can't hang the caller."""

from __future__ import annotations

import os
import platform
import shutil
import sys
import tempfile

import django
from django.conf import settings

from .check_base import TIMEOUT_SECONDS, CheckResult, environment_name, safe_location
from .check_base import timed as _timed
from .environment import configuration_problems
from .models import InfrastructureComponent, Status
from .service_checks import SERVICE_CHECKS

Kind = InfrastructureComponent.Kind


def check_application() -> CheckResult:
    problems = configuration_problems(
        environment=environment_name(),
        debug=bool(settings.DEBUG),
        secret_key=settings.SECRET_KEY,
        allowed_hosts=list(settings.ALLOWED_HOSTS),
        platform_keys_configured=bool(settings.PLATFORM_KEYS or settings.PLATFORM_KEYS_FILE),
        cors_allow_all=bool(getattr(settings, "CORS_ALLOW_ALL_ORIGINS", False)),
        shared_cache="RedisCache" in settings.CACHES["default"]["BACKEND"],
    )
    return CheckResult(
        key="application",
        name="Backend application",
        kind=Kind.APPLICATION,
        status=Status.DEGRADED if problems else Status.OK,
        version=f"Django {django.get_version()} / Python {platform.python_version()}",
        detail={"environment": environment_name(), "debug": bool(settings.DEBUG), "configuration_warnings": problems},
    )


def check_database() -> CheckResult:
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    result = CheckResult(key="database", name="Database", kind=Kind.DATABASE, status=Status.DOWN)
    db = settings.DATABASES["default"]
    result.location = (
        f"{db.get('HOST') or 'localhost'}:{db.get('PORT') or ''}/{db.get('NAME')}"
        if connection.vendor != "sqlite"
        else "sqlite (local file)"
    )
    try:
        def probe():
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                if connection.vendor == "postgresql":
                    cursor.execute("SHOW server_version")
                    return f"PostgreSQL {cursor.fetchone()[0]}"
                if connection.vendor == "sqlite":
                    cursor.execute("select sqlite_version()")
                    return f"SQLite {cursor.fetchone()[0]}"
                return connection.vendor

        result.version, result.latency_ms = _timed(probe)
        executor = MigrationExecutor(connection)
        pending = executor.migration_plan(executor.loader.graph.leaf_nodes())
        result.detail = {"vendor": connection.vendor, "pending_migrations": len(pending)}
        result.status = Status.DEGRADED if pending else Status.OK
    except Exception as exc:  # report, don't raise: this is a health check
        result.detail = {"error": type(exc).__name__}
    return result


def check_redis() -> CheckResult:
    url = getattr(settings, "REDIS_URL", "") or getattr(settings, "CELERY_BROKER_URL", "")
    result = CheckResult(
        key="redis", name="Redis (cache and task broker)", kind=Kind.CACHE, status=Status.DOWN,
        location=safe_location(url),
    )
    if getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False):
        result.status = Status.SKIPPED
        result.detail = {"reason": "Tasks run inline (CELERY_TASK_ALWAYS_EAGER); Redis not in use."}
        return result
    try:
        import redis

        client = redis.Redis.from_url(url, socket_connect_timeout=TIMEOUT_SECONDS, socket_timeout=TIMEOUT_SECONDS)
        _, result.latency_ms = _timed(client.ping)
        info = client.info(section="server")
        result.version = f"Redis {info.get('redis_version', '?')}"
        result.status = Status.OK
    except Exception as exc:
        result.detail = {"error": type(exc).__name__}
    return result


def check_workers() -> CheckResult:
    result = CheckResult(key="celery-workers", name="Background workers (Celery)", kind=Kind.WORKER, status=Status.DOWN)
    if getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False):
        result.status = Status.SKIPPED
        result.detail = {"reason": "Tasks run inline (CELERY_TASK_ALWAYS_EAGER)."}
        return result
    try:
        from config.celery import app

        replies, result.latency_ms = _timed(lambda: app.control.inspect(timeout=TIMEOUT_SECONDS).ping() or {})
        result.detail = {"workers": len(replies)}
        result.status = Status.OK if replies else Status.DOWN
        import celery

        result.version = f"Celery {celery.__version__}"
    except Exception as exc:
        result.detail = {"error": type(exc).__name__}
    return result


def check_storage() -> CheckResult:
    root = str(settings.MEDIA_ROOT)
    result = CheckResult(key="file-storage", name="File storage", kind=Kind.STORAGE, status=Status.DOWN, location=root)
    try:
        os.makedirs(root, exist_ok=True)

        def probe():
            with tempfile.NamedTemporaryFile(dir=root, prefix=".ops-check-", delete=True) as handle:
                handle.write(b"ok")
                handle.flush()

        _, result.latency_ms = _timed(probe)
        usage = shutil.disk_usage(root)
        free_pct = round(usage.free / usage.total * 100, 1)
        result.detail = {"free_mb": round(usage.free / 1024**2), "total_mb": round(usage.total / 1024**2),
                         "free_percent": free_pct}
        result.status = Status.DEGRADED if free_pct < 10 else Status.OK
    except Exception as exc:
        result.detail = {"error": type(exc).__name__}
    return result


def check_platform_keys() -> CheckResult:
    """Whether the platform key ring loads, and its key ids. Never key material."""
    from apps.platform.common import crypto

    result = CheckResult(key="platform-keys", name="Platform encryption keys", kind=Kind.APPLICATION, status=Status.DOWN)
    try:
        ring = crypto.keyring()
        result.detail = {"active_key": ring.active, "key_ids": sorted(ring.keys), "development_key": ring.is_dev_fallback}
        result.status = Status.DEGRADED if ring.is_dev_fallback else Status.OK
    except Exception as exc:
        result.detail = {"error": type(exc).__name__}
    return result


def check_runtime() -> CheckResult:
    return CheckResult(
        key="runtime",
        name="Python runtime",
        kind=Kind.APPLICATION,
        status=Status.OK,
        version=f"Python {platform.python_version()}",
        location=platform.platform(),
        detail={"executable_in_venv": sys.prefix != sys.base_prefix},
    )


CHECKS = {
    "application": check_application,
    "database": check_database,
    "redis": check_redis,
    "celery-workers": check_workers,
    "file-storage": check_storage,
    "platform-keys": check_platform_keys,
    "runtime": check_runtime,
    **SERVICE_CHECKS,
}
# Only the web server can answer these: its own settings, and the disk that holds the uploads. The background worker
# has another disk, so its figures would be wrong.
WEB_SERVER_CHECKS = ("application", "file-storage")


def run(keys) -> list[CheckResult]:
    return [CHECKS[key]() for key in keys]


def run_all() -> list[CheckResult]:
    return run(CHECKS)


def overall(results: list[CheckResult]) -> str:
    statuses = {r.status for r in results}
    if Status.DOWN in statuses:
        return Status.DOWN
    if Status.DEGRADED in statuses:
        return Status.DEGRADED
    return Status.OK
