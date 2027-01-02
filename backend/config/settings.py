"""Django settings for FamilyOS."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import dj_database_url
from celery.schedules import crontab
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

from config import mail

BASE_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BASE_DIR.parent

load_dotenv(ROOT_DIR / ".env")
load_dotenv(BASE_DIR / ".env")


def env(key: str, default: str | None = None) -> str | None:
    return os.environ.get(key, default)


def env_bool(key: str, default: bool = False) -> bool:
    value = os.environ.get(key)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


SECRET_KEY = env("DJANGO_SECRET_KEY", "insecure-local-dev-only-change-me")
# Off unless a development .env turns it on: a server missing the setting never runs in debug.
DEBUG = env_bool("DJANGO_DEBUG", False)
ALLOWED_HOSTS = [
    host.strip()
    for host in env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,backend,testserver").split(",")
    if host.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third party
    "corsheaders",
    "django_filters",
    "rest_framework",
    "drf_spectacular",
    # Platform foundation
    "apps.platform.common",
    "apps.platform.identity",
    "apps.departments.families",
    "apps.platform.authn",
    "apps.platform.family_web",
    "apps.platform.authz",
    "apps.platform.audit",
    "apps.platform.activity",
    "apps.platform.notifications",
    "apps.platform.search",
    "apps.platform.navigation",
    "apps.platform.commands",
    "apps.platform.approvals",
    "apps.departments.dashboards",
    "apps.platform.files",
    "apps.platform.updates",
    "apps.departments.contacts",
    "apps.departments.social",
    "apps.departments.properties",
    "apps.departments.businesses",
    "apps.departments.deals",
    "apps.departments.places",
    "apps.departments.finance",
    "apps.platform.workflows",
    "apps.platform.assistant",
    "apps.departments.documents",
    "apps.departments.calendars",
    "apps.departments.tasks",
    "apps.departments.messaging",
    "apps.departments.vault",
    "apps.departments.ops",
    "apps.departments.governance",
    "apps.departments.welfare",
    "apps.departments.education",
    "apps.departments.households",
    "apps.departments.directory",
    "apps.departments.analytics",
    "apps.departments.circle",
]

MIDDLEWARE = [
    # First: one request id for logs, audit records and the response (D20 §11).
    "apps.departments.ops.middleware.RequestContextMiddleware",
    # Permission answers remembered for one request, forgotten on any write.
    "apps.platform.common.request_cache.RequestCacheMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    # Emergency shutdown: while paused, everything but the allowlist gets 503 (after CORS so browsers can read it).
    "apps.departments.ops.middleware.PauseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.platform.authn.middleware.IdleLockMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.platform.audit.middleware.AuditRequestMiddleware",
    # Every action by everyone goes in the log.
    "apps.platform.audit.recorder.ActionRecorderMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

POSTGRES_DB = env("POSTGRES_DB", "familyos")
POSTGRES_USER = env("POSTGRES_USER", "fos")
POSTGRES_PASSWORD = env("POSTGRES_PASSWORD", "fos_dev_password")
POSTGRES_HOST = env("POSTGRES_HOST", "localhost")
POSTGRES_PORT = env("POSTGRES_PORT", "5432")
USE_SQLITE = env_bool("USE_SQLITE", False)

if USE_SQLITE:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            # SQLITE_PATH points a run at another file (e.g. a throwaway
            # test database) without touching the local dev one.
            "NAME": env("SQLITE_PATH", "") or BASE_DIR / "db.sqlite3",
            # Dev/test only (production is PostgreSQL). Transactions take the
            # write lock up front and wait for it, instead of failing with
            # "database is locked" when two requests overlap.
            "OPTIONS": {"timeout": 20, "transaction_mode": "IMMEDIATE"},
        }
    }
elif env("DATABASE_URL", ""):
    # One address holding everything, as most hosting platforms give it: postgres://user:password@host:5432/name
    DATABASES = {"default": dj_database_url.parse(env("DATABASE_URL"))}
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": POSTGRES_DB,
            "USER": POSTGRES_USER,
            "PASSWORD": POSTGRES_PASSWORD,
            "HOST": POSTGRES_HOST,
            "PORT": POSTGRES_PORT,
        }
    }

AUTH_USER_MODEL = "identity.UserAccount"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-gb"
TIME_ZONE = "UTC"

# Where the family lives (docs/setup/region.md). The currency new records start with, and the country code put in
# front of local phone numbers. Each record can still use another currency.
HOME_CURRENCY = (env("HOME_CURRENCY", "") or "USD").strip().upper()


def home_time_zone(name: str) -> str:
    """The family's time zone, for example Africa/Nairobi. A wrong name stops the start, so no job runs at a wrong hour."""
    name = (name or "").strip() or "UTC"
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise ImproperlyConfigured(f"HOME_TIME_ZONE is not a time zone: {name!r}. Use a name such as Africa/Nairobi.") from None
    return name


# When the daily background jobs run. Records keep UTC times, and each person sees their own.
HOME_TIME_ZONE = home_time_zone(env("HOME_TIME_ZONE", ""))
def time_of_day(value: str) -> tuple[int, int]:
    """"02:30" as (2, 30). A wrong one stops the start."""
    try:
        at = datetime.strptime((value or "").strip() or "02:30", "%H:%M")
    except ValueError:
        raise ImproperlyConfigured(f"BACKUP_TIME is not a time of day: {value!r}. Use a time such as 02:30.") from None
    return at.hour, at.minute


# The server's own nightly backup, to any storage with an S3 address (docs/backup-recovery.md). Off until the address,
# bucket, both keys and the passphrase are set. Every file is encrypted with the passphrase before it leaves the server.
BACKUP_S3_ENDPOINT = env("BACKUP_S3_ENDPOINT", "") or ""
BACKUP_S3_REGION = env("BACKUP_S3_REGION", "") or "auto"
BACKUP_S3_BUCKET = env("BACKUP_S3_BUCKET", "") or ""
BACKUP_S3_KEY_ID = env("BACKUP_S3_KEY_ID", "") or ""
BACKUP_S3_SECRET = env("BACKUP_S3_SECRET", "") or ""
BACKUP_PASSPHRASE = env("BACKUP_PASSPHRASE", "") or ""
BACKUP_KEEP_DAYS = max(7, int(env("BACKUP_KEEP_DAYS", "30") or "30"))
BACKUP_TIME = time_of_day(env("BACKUP_TIME", ""))
# Off where the worker can't see the uploaded files: then the web part must run "offsite_backup --if-due" itself.
BACKUP_BY_WORKER = env_bool("BACKUP_BY_WORKER", True)

HOME_DIAL_CODE = (env("HOME_DIAL_CODE", "") or "").strip().lstrip("+")
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
# Uploaded files live under MEDIA_ROOT but are never served directly: every
# download goes through an endpoint that checks access (D11 §22.1).
# Largest single document upload, in MB (D11 §22.3). Engineering default.
DOCUMENT_MAX_UPLOAD_MB = int(env("DOCUMENT_MAX_UPLOAD_MB", "25") or "25")
# Vault files: per file, per vault, and per person across their vaults.
VAULT_MAX_FILE_MB = int(env("VAULT_MAX_FILE_MB", "50") or "50")
VAULT_MAX_VAULT_MB = int(env("VAULT_MAX_VAULT_MB", "1024") or "1024")
VAULT_MAX_PERSON_MB = int(env("VAULT_MAX_PERSON_MB", "10240") or "10240")

# ADR 0003: the console is for the console account only, family members use the
# family app, outsiders the outsider app. Set SURFACE_LOCK_ENABLED=false only to debug locally.
SURFACE_LOCK_ENABLED = env_bool("SURFACE_LOCK_ENABLED", True)

# Two-step sign-in is required for every adult member.
TWO_STEP_REQUIRED_FOR_ADULTS = env_bool("TWO_STEP_REQUIRED_FOR_ADULTS", True)
TWO_STEP_GRACE_DAYS = 14

PRIVATE_ACCESS_VOTE_SETTINGS = {
    "eligible": "active_adult_family_members_with_family_accounts",
    "exclude_subject": True,
    "exclude_console_steward": True,
    "min_approvals": 2,
    "majority": 0.5,
    "window_hours": 72,
    "emergency_window_hours": 12,
    # How long the member has to answer before the console may put it to a vote. A refusal can go to a vote straight away.
    "answer_hours": 72,
    "emergency_answer_hours": 12,
    "grant_hours": 12,
    "grant_level": "view",
    "objection_is_veto": False,
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in env(
        "CORS_ALLOWED_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000",
    ).split(",")
    if origin.strip()
]
CORS_ALLOW_CREDENTIALS = True
# The web app sends the active family on every request, and may send a
# request id; browsers refuse cross-origin requests with headers that aren't
# listed here.
from corsheaders.defaults import default_headers  # noqa: E402

CORS_ALLOW_HEADERS = (*default_headers, "x-family-group-id", "x-request-id", "x-device-platform", "x-session-proof", "x-csrf-token")

# Safer sign-in: every session is tied to a
# key on its device, and the console keeps its session in a cookie its page can't read.
SESSION_PROOF_REQUIRED = env_bool("SESSION_PROOF_REQUIRED", True)
CONSOLE_SESSION_COOKIE = env_bool("CONSOLE_SESSION_COOKIE", True)
CONSOLE_COOKIE_SECURE = env_bool("CONSOLE_COOKIE_SECURE", True)
# The family app on the web (ADR 0007). Passkeys belong to this address: changing it means new passkeys for everyone.
FAMILY_WEB_ORIGIN = (env("FAMILY_WEB_ORIGIN", "") or "http://localhost:8082").rstrip("/")
# The key for notices in a browser (manage.py generate_web_push_key). Unset: they can't be switched on.
WEB_PUSH_KEY = env("WEB_PUSH_KEY", "") or ""
FAMILY_WEB_NAME = env("FAMILY_WEB_NAME", "") or "FamilyOS"
CORS_EXPOSE_HEADERS = ("x-request-id",)

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.platform.authn.authentication.SessionTokenAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "apps.platform.authn.permissions.IsAuthenticatedAndUnlocked",
    ],
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
    "EXCEPTION_HANDLER": "apps.platform.common.exceptions.api_exception_handler",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "FamilyOS API",
    "DESCRIPTION": "Private multi-family management platform API.",
    "VERSION": "0.1.1",
    "SERVE_INCLUDE_SCHEMA": False,
}

REDIS_URL = env("REDIS_URL", "redis://localhost:6379/0")

# One cache shared by every server process: "typing…" in chats and rate limits must be seen by all of
# them, which a per-process memory cache isn't. Production uses Redis (CACHE_USE_REDIS=1); development
# uses files on this computer, shared by its processes without Redis running.
CACHES = {
    "default": (
        {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": REDIS_URL}
        if str(env("CACHE_USE_REDIS", "")).lower() in {"1", "true", "yes"}
        else {"BACKEND": "apps.platform.common.cache.LockTolerantFileCache", "LOCATION": str(BASE_DIR / ".cache" / "django")}
    )
}
CELERY_BROKER_URL = env("CELERY_BROKER_URL", "redis://localhost:6379/1")
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", "redis://localhost:6379/2")
CELERY_TASK_ALWAYS_EAGER = env_bool("CELERY_TASK_ALWAYS_EAGER", False)
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = HOME_TIME_ZONE
# Delivers notifications whose scheduled time has arrived, including ones held
# back by quiet hours. Requires a running `celery beat` process.
# Jobs that run less than hourly have set times, in HOME_TIME_ZONE. A plain wait starts again whenever the worker
# restarts, so with frequent updates a daily job might never run.
CELERY_BEAT_SCHEDULE = {
    # Asked every hour at the backup's minute; it copies only when nothing good was made since the last BACKUP_TIME.
    "nightly-backup": {
        "task": "apps.departments.ops.tasks.nightly_backup_task",
        "schedule": crontab(minute=BACKUP_TIME[1]),
    },
    # The optional two-way Google Calendar link: every few minutes, a small batch of people who are due.
    "sync-google-calendars": {
        "task": "apps.departments.calendars.tasks.sync_google_calendars_task",
        "schedule": 180.0,
    },
    # FamilyAI multi-step tasks: move on those whose cards expired, worker stopped or time ran out (stage 4).
    "sweep-assistant-tasks": {
        "task": "apps.platform.assistant.tasks.sweep_assistant_tasks_task",
        "schedule": 60.0,
    },
    # FamilyAI stage 5: quiet conversations are read for things to remember (only with memory on).
    "sweep-assistant-briefings": {
        "task": "apps.platform.assistant.tasks.sweep_briefings_task",
        "schedule": 900.0,
    },
    "sweep-assistant-memories": {
        "task": "apps.platform.assistant.tasks.sweep_memories_task",
        "schedule": 300.0,
    },
    # The assistant keeps conversations 30 days after the last question (D01 Batch 11).
    "purge-assistant-conversations": {
        "task": "apps.platform.assistant.tasks.purge_assistant_conversations_task",
        "schedule": crontab(hour=2, minute=0),
    },
    # Vault succession: waiting periods, offers and ownership.
    "advance-vault-succession": {
        "task": "apps.departments.vault.tasks.advance_vault_succession_task",
        "schedule": 60.0 * 15,
    },
    # Adults without two-step sign-in get a deadline and a reminder a day. Hourly, so a restart of the worker (which
    # starts these waits again) doesn't skip a day, and the last one comes soon after the deadline.
    "assign-two-step-deadlines": {
        "task": "apps.platform.authn.tasks.assign_two_step_deadlines_task",
        "schedule": 60.0 * 60,
    },
    # Dispute and full-log votes lapse at their deadline.
    "expire-oversight-votes": {
        "task": "apps.platform.audit.tasks.expire_oversight_votes_task",
        "schedule": 60.0 * 15,
    },
    # Private-access votes lapse at their deadline too.
    "expire-private-access-votes": {
        "task": "apps.platform.authz.tasks.expire_private_access_votes_task",
        "schedule": 60.0 * 15,
    },
    "deliver-due-notifications": {
        "task": "apps.platform.notifications.tasks.deliver_due_notifications",
        "schedule": 60.0,
    },
    # Coming of age: guardian delegations end at 18.
    "end-guardianship-at-coming-of-age": {
        "task": "apps.platform.authz.tasks.end_guardianship_at_coming_of_age_task",
        "schedule": 60.0 * 60,
    },
    # D20 §10: record every component's health every 5 minutes.
    "record-health-snapshot": {
        "task": "apps.departments.ops.tasks.record_health_snapshot_task",
        "schedule": 60.0 * 5,
    },
    # D14: end expired terms (and their delegations); bring approved
    # instrument versions into force on their effective date.
    "welfare-emergencies": {
        "task": "apps.departments.welfare.tasks.welfare_emergencies_task",
        "schedule": 60.0 * 2,
    },
    "property-daily": {
        "task": "apps.departments.properties.tasks.property_daily_task",
        "schedule": crontab(hour="1,7,13,19", minute=15),
    },
    "places-daily": {
        "task": "apps.departments.places.tasks.places_daily_task",
        "schedule": crontab(hour=3, minute=40),
    },
    "deals-daily": {
        "task": "apps.departments.deals.tasks.deals_daily_task",
        "schedule": crontab(hour=8, minute=10),
    },
    "business-daily": {
        "task": "apps.departments.businesses.tasks.business_daily_task",
        "schedule": crontab(hour="7,19", minute=30),
    },
    "household-routines": {
        "task": "apps.departments.households.tasks.households_daily_task",
        "schedule": crontab(hour="*/3", minute=45),
    },
    "social-daily": {
        "task": "apps.departments.social.tasks.social_daily_task",
        "schedule": crontab(hour="1,7,13,19", minute=20),
    },
    "contacts-daily": {
        "task": "apps.departments.contacts.tasks.contacts_daily_task",
        "schedule": crontab(hour="7,19", minute=35),
    },
    "education-daily": {
        "task": "apps.departments.education.tasks.education_daily_task",
        "schedule": crontab(hour="7,19", minute=40),
    },
    "governance-daily": {
        "task": "apps.departments.governance.tasks.governance_daily_task",
        "schedule": 60.0 * 60,
    },
    # D07 §10.4: create upcoming contribution dues and remind contributors.
    # Hourly; each due is reminded at most once a week.
    "finance-daily": {
        "task": "apps.departments.finance.tasks.finance_daily_task",
        "schedule": 60.0 * 60,
    },
    # Batch 9: approvals waiting 48 h / 72 h, and notices older than 90 days archived.
    "escalate-waiting-approvals": {
        "task": "apps.platform.approvals.tasks.escalate_waiting_approvals_task",
        "schedule": 60.0 * 60,
    },
    # A9: deadlines expire (never approve), the decision chains are checked, emergency reviews chased.
    "expire-overdue-approvals": {
        "task": "apps.platform.approvals.tasks.expire_overdue_approvals_task",
        "schedule": 60.0 * 60,
    },
    "send-monthly-report-summaries": {
        "task": "apps.departments.analytics.tasks.send_monthly_summaries_task",
        "schedule": crontab(hour=7, minute=0),
    },
    "check-decision-chains": {
        "task": "apps.platform.approvals.tasks.check_decision_chains_task",
        "schedule": crontab(hour=2, minute=10),
    },
    "overdue-emergency-reviews": {
        "task": "apps.platform.approvals.tasks.overdue_emergency_reviews_task",
        "schedule": crontab(hour=7, minute=5),
    },
    "archive-old-notifications": {
        "task": "apps.platform.notifications.tasks.archive_old_notifications",
        "schedule": crontab(hour=2, minute=20),
    },
    # Round 1: send external (email/push) deliveries left queued.
    "retry-queued-deliveries": {
        "task": "apps.platform.notifications.tasks.retry_queued_deliveries",
        "schedule": 60.0 * 5,
    },
    # D09 §7.2, §14: next occurrences of repeating tasks; reminders and escalation.
    "tasks-daily": {
        "task": "apps.departments.tasks.tasks.tasks_daily_task",
        "schedule": 60.0 * 60,
    },
    # Tasks with a due time: checked every minute, so "10 minutes before" means it.
    "task-time-reminders": {
        "task": "apps.departments.tasks.tasks.task_time_reminders_task",
        "schedule": 60.0,
    },
    # D08 §14.1: event reminders, checked every minute.
    "event-reminders": {
        "task": "apps.departments.calendars.tasks.event_reminders_task",
        "schedule": 60.0,
    },
    # D10 §8.2: scheduled announcements.
    "publish-scheduled-announcements": {
        "task": "apps.departments.messaging.tasks.publish_scheduled_announcements",
        "schedule": 60.0,
    },
    # D11 §15: flag documents past their retention date (never deletes).
    "documents-daily": {
        "task": "apps.departments.documents.tasks.documents_daily_task",
        "schedule": crontab(hour="1,7,13,19", minute=25),
    },
    # D13 §4.2: unused assisted-recovery codes expire.
    "expire-recovery-codes": {
        "task": "apps.platform.authn.tasks.expire_recovery_codes_task",
        "schedule": 60.0 * 60,
    },
    # D18: renewal and trial reminders. The notice is not proof of payment.
    "directory-daily": {
        "task": "apps.departments.directory.tasks.directory_daily_task",
        "schedule": crontab(hour=7, minute=10),
    },
}

# Longest single emergency (break-glass) access grant, in hours. Engineering
# default; the spec requires a time limit but does not set one.
EMERGENCY_ACCESS_MAX_HOURS = int(env("EMERGENCY_ACCESS_MAX_HOURS", "24") or "24")

# Security / session policy
SESSION_IDLE_TIMEOUT_SECONDS = int(env("SESSION_IDLE_TIMEOUT_SECONDS", "900") or "900")
# The console is the most powerful account, so it locks sooner, and its
# risky actions need the password and authenticator code again if the last check is older than this.
CONSOLE_IDLE_TIMEOUT_SECONDS = int(env("CONSOLE_IDLE_TIMEOUT_SECONDS", "900") or "900")
CONSOLE_STEP_UP_SECONDS = int(env("CONSOLE_STEP_UP_SECONDS", "300") or "300")

# Opens the first-run page on a brand-new server (authn/first_setup.py). At least 12 characters; unused afterwards.
SETUP_CODE = env("SETUP_CODE", "") or ""

# D13 §4.2 failed-login protection: this many failures on a username within
# the window locks further attempts until the window passes.
LOGIN_MAX_FAILURES = int(env("LOGIN_MAX_FAILURES", "5") or "5")
LOGIN_LOCKOUT_MINUTES = int(env("LOGIN_LOCKOUT_MINUTES", "15") or "15")

# Platform key-encryption keys (ADR 0002 D6; apps.platform.common.crypto). They protect
# secrets the server itself must use, such as authenticator seeds, and are
# never stored in the database. JSON: {"active": "k1", "keys": {"k1": "<key>"}}
# given inline (PLATFORM_KEYS) or as a file path (PLATFORM_KEYS_FILE; preferred).
# Generate a key with `manage.py generate_platform_key`. Keep retired keys in
# the ring until `manage.py rotate_platform_keys` has run.
PLATFORM_KEYS = env("PLATFORM_KEYS", "") or ""
PLATFORM_KEYS_FILE = env("PLATFORM_KEYS_FILE", "") or ""
if not DEBUG and not (PLATFORM_KEYS or PLATFORM_KEYS_FILE):
    raise ImproperlyConfigured(
        "PLATFORM_KEYS_FILE (or PLATFORM_KEYS) must be set when DJANGO_DEBUG is off. "
        "See docs/adr/0002-d12-vault-encryption-and-recovery.md."
    )

# D20 §3: which environment this is. Staging and production refuse to start
# with unsafe settings (debug on, placeholder secret key, '*' hosts, no keys).
APP_ENVIRONMENT = (env("APP_ENVIRONMENT", "development") or "development").strip().lower()
from apps.departments.ops.environment import ENVIRONMENTS, STRICT, configuration_problems  # noqa: E402

if APP_ENVIRONMENT not in ENVIRONMENTS:
    raise ImproperlyConfigured(f"APP_ENVIRONMENT must be one of: {', '.join(ENVIRONMENTS)}.")
if APP_ENVIRONMENT in STRICT:
    _problems = configuration_problems(
        environment=APP_ENVIRONMENT,
        debug=DEBUG,
        secret_key=SECRET_KEY,
        allowed_hosts=ALLOWED_HOSTS,
        platform_keys_configured=bool(PLATFORM_KEYS or PLATFORM_KEYS_FILE),
        shared_cache="RedisCache" in CACHES["default"]["BACKEND"],
    )
    if _problems:
        raise ImproperlyConfigured(f"Unsafe {APP_ENVIRONMENT} configuration: " + " ".join(_problems))
# What the Operations overview says about this server (docs/setup/operations.md). All optional.
HOSTING_NAME = (env("HOSTING_NAME", "") or "").strip()
HOSTING_REGION = (env("HOSTING_REGION", "") or "").strip()
RELEASE = (env("RELEASE", "") or "").strip()
MONTHLY_COSTS = env("MONTHLY_COSTS", "") or ""
LOCAL_CURRENCY_RATE = env("LOCAL_CURRENCY_RATE", "") or ""

# Days of health-check history to keep (D20 §10).
HEALTH_HISTORY_DAYS = int(env("HEALTH_HISTORY_DAYS", "7") or "7")

# Outbound delivery. Email goes through the service the family chooses (config/mail.py): a provider's web API, any
# SMTP server, or the log in development. Push: Expo, only when PUSH_PROVIDER=expo. External messages never carry
# notification contents.
WEB_APP_URL = env("WEB_APP_URL", "http://localhost:3000") or "http://localhost:3000"
EMAIL_HOST = env("EMAIL_HOST", "") or ""
_chosen_email_backend, ANYMAIL = mail.choose(lambda key: env(key, "") or "")
EMAIL_BACKEND = env("EMAIL_BACKEND", "") or _chosen_email_backend
EMAIL_PROVIDER = (env("EMAIL_PROVIDER", "") or "").strip().lower()
EMAIL_PORT = int(env("EMAIL_PORT", "587") or "587")
EMAIL_HOST_USER = env("EMAIL_HOST_USER", "") or ""
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", "") or ""
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
EMAIL_TIMEOUT = 15
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "FamilyOS <no-reply@localhost>")
PUSH_PROVIDER = (env("PUSH_PROVIDER", "") or "").lower()
EXPO_ACCESS_TOKEN = env("EXPO_ACCESS_TOKEN", "") or ""
# D11 §6.2 virus scanning: "clamav" sends uploads to clamd (fails closed if
# unreachable); empty means content checks only, and documents say "not scanned".
DOCUMENT_SCANNER = (env("DOCUMENT_SCANNER", "") or "").lower()
CLAMAV_HOST = env("CLAMAV_HOST", "localhost") or "localhost"
CLAMAV_PORT = int(env("CLAMAV_PORT", "3310") or "3310")
# D13 §4.2 password reset: link lifetime, and request limits per username / IP per hour.
PASSWORD_RESET_MINUTES = int(env("PASSWORD_RESET_MINUTES", "30") or "30")
PASSWORD_RESET_PER_USER_HOUR = 3
PASSWORD_RESET_PER_IP_HOUR = 10
ASSISTED_RECOVERY_HOURS = 24
# D12 vault (ADR 0002). Seconds a step-up re-authentication stays valid for
# high-risk reveals; and whether the independent review (D7) has signed off.
# Until it has, the vault is for test data only and says so.
VAULT_STEP_UP_SECONDS = int(env("VAULT_STEP_UP_SECONDS", "300") or "300")
VAULT_REVIEW_SIGNED_OFF = env_bool("VAULT_REVIEW_SIGNED_OFF", False)
# Old format only: still read so existing authenticators work until
# `rotate_platform_keys` re-encrypts them. Never used for new values.
FIELD_ENCRYPTION_KEY = env("FIELD_ENCRYPTION_KEY", "") or ""
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"

# R6 hosting. How many proxies in front of this server we run ourselves (Caddy in production = 1). Only
# their X-Forwarded-For entries are believed (apps.platform.common.net.client_ip); 0 ignores the header.
TRUSTED_PROXY_COUNT = int(env("TRUSTED_PROXY_COUNT", "0") or "0")
# Origins allowed to send cookies with unsafe requests, e.g. "https://family.example.com".
CSRF_TRUSTED_ORIGINS = [o.strip() for o in (env("CSRF_TRUSTED_ORIGINS", "") or "").split(",") if o.strip()]
if not DEBUG:
    # Behind the HTTPS proxy: it tells us the original request was HTTPS.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", True)
    # The container's own health checks call over plain HTTP from inside; don't redirect those.
    SECURE_REDIRECT_EXEMPT = [r"^api/v1/health/"]
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(env("SECURE_HSTS_SECONDS", "31536000") or "31536000")
    SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool("SECURE_HSTS_INCLUDE_SUBDOMAINS", False)
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = "same-origin"
    # JSON only: no browsable API pages on a real server.
    REST_FRAMEWORK["DEFAULT_RENDERER_CLASSES"] = ["rest_framework.renderers.JSONRenderer"]

# Local filesystem storage initially; S3-compatible later.
DEFAULT_FILE_STORAGE = "django.core.files.storage.FileSystemStorage"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {
            "format": "%(asctime)s %(levelname)s [%(name)s] %(message)s",
        },
        "structured": {
            "format": (
                "%(asctime)s %(levelname)s [%(name)s] "
                "request_id=%(request_id)s %(message)s"
            ),
        },
        # LOG_FORMAT=json: one JSON object per line, for log collection (D20 §11).
        "json": {
            "()": "apps.departments.ops.logging.JsonFormatter",
            "environment": APP_ENVIRONMENT,
        },
    },
    "filters": {
        "request_id": {"()": "apps.departments.ops.logging.RequestIdFilter"},
        # Scrubs passwords, tokens and keys from log text (D20 rule 9).
        "redact": {"()": "apps.departments.ops.logging.RedactSecretsFilter"},
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "json" if (env("LOG_FORMAT", "") or "").lower() == "json" else "structured",
            "filters": ["request_id", "redact"],
        },
    },
    "root": {
        "handlers": ["console"],
        "level": env("LOG_LEVEL", "INFO"),
    },
    "loggers": {
        "apps": {"level": env("LOG_LEVEL", "INFO"), "propagate": True},
        "django.request": {"level": "WARNING", "propagate": True},
        "celery": {"level": env("CELERY_LOG_LEVEL", "INFO"), "propagate": True},
        # One line per request; set REQUEST_LOG_LEVEL=WARNING to keep only errors.
        "apps.departments.ops.requests": {"level": env("REQUEST_LOG_LEVEL", "INFO"), "propagate": True},
    },
}

# D15: shown wherever an emergency is reported (§10.4). Set it for your country.
EMERGENCY_SERVICES_TEXT = env("EMERGENCY_SERVICES_TEXT", default="") or (
    "In danger? Call 112 first (police 191, fire 192, ambulance 193). "
    "Reporting here doesn't alert them or guarantee a response."
)


# --- The assistant (D01 Batch 11). Shows as "Coming soon" until a provider and its key are set here. ---
# ASSISTANT_PROVIDER: local, anthropic, openai, google, mistral, groq, xai, openrouter, deepseek, custom or test; empty means not set up. Keys live only on the server.
ASSISTANT_PROVIDER = env("ASSISTANT_PROVIDER", "") or ""
ASSISTANT_API_KEY = env("ASSISTANT_API_KEY", "") or ""
# Stage 8: one key per extra provider; each is unusable until its key is here and the console trusts it with a job.
ASSISTANT_KEY_OPENAI = env("ASSISTANT_KEY_OPENAI", "") or ""
ASSISTANT_KEY_GOOGLE = env("ASSISTANT_KEY_GOOGLE", "") or ""
ASSISTANT_KEY_MISTRAL = env("ASSISTANT_KEY_MISTRAL", "") or ""
ASSISTANT_KEY_GROQ = env("ASSISTANT_KEY_GROQ", "") or ""
ASSISTANT_KEY_DEEPSEEK = env("ASSISTANT_KEY_DEEPSEEK", "") or ""
ASSISTANT_KEY_XAI = env("ASSISTANT_KEY_XAI", "") or ""
ASSISTANT_KEY_OPENROUTER = env("ASSISTANT_KEY_OPENROUTER", "") or ""
# Any other OpenAI-compatible service: its address and (if it needs one) its key.
ASSISTANT_CUSTOM_URL = env("ASSISTANT_CUSTOM_URL", "") or ""
ASSISTANT_KEY_CUSTOM = env("ASSISTANT_KEY_CUSTOM", "") or ""
# The family's own model, if there ever is one: the address of its OpenAI-compatible server.
ASSISTANT_LOCAL_URL = env("ASSISTANT_LOCAL_URL", "") or ""
ASSISTANT_MODEL = env("ASSISTANT_MODEL", "") or ""
ASSISTANT_PRICE_IN_PER_MILLION = env("ASSISTANT_PRICE_IN_PER_MILLION", "") or None
ASSISTANT_PRICE_OUT_PER_MILLION = env("ASSISTANT_PRICE_OUT_PER_MILLION", "") or None
# FamilyAI working in another app: a cheaper model of the same provider for its easy steps. Off unless both are set.
ASSISTANT_SCREEN_CHEAP = env_bool("ASSISTANT_SCREEN_CHEAP", False)
ASSISTANT_SCREEN_CHEAP_MODEL = env("ASSISTANT_SCREEN_CHEAP_MODEL", "") or ""
# The most one multi-step task may spend, in US dollars, inside the family's monthly cap (FamilyAI stage 4).
ASSISTANT_TASK_LIMIT_USD = env("ASSISTANT_TASK_LIMIT_USD", "0.50") or "0.50"
# The most one question in the background may cost (stage 9), inside the person's own share.
ASSISTANT_JOB_LIMIT_USD = env("ASSISTANT_JOB_LIMIT_USD", "0.50") or "0.50"
# Local development without a Celery worker: run task steps in a background thread of the web process instead. On by
# itself when tasks run eagerly: otherwise the request that starts one wouldn't be answered until it had finished.
ASSISTANT_TASKS_INLINE = env_bool("ASSISTANT_TASKS_INLINE", CELERY_TASK_ALWAYS_EAGER)

# Circle invites by QR: the address other phones reach this server at, and the Circle
# app file the download page serves. Without the address, the one the family app's request came in on.
CIRCLE_INVITE_BASE_URL = env("CIRCLE_INVITE_BASE_URL", "") or ""
CIRCLE_APP_FILE = env("CIRCLE_APP_FILE", "") or ""

# The optional Google Calendar link (calendars/google_connect.py). Blank client id or secret: the whole thing is off and no
# app shows it. The redirect base is the public https address of this server (else CIRCLE_INVITE_BASE_URL, else the
# address the request came in on); Google must be told the exact address: <base>/api/v1/calendar/google/callback/
GOOGLE_CALENDAR_CLIENT_ID = env("GOOGLE_CALENDAR_CLIENT_ID", "") or ""
GOOGLE_CALENDAR_CLIENT_SECRET = env("GOOGLE_CALENDAR_CLIENT_SECRET", "") or ""
GOOGLE_CALENDAR_REDIRECT_BASE_URL = env("GOOGLE_CALENDAR_REDIRECT_BASE_URL", "") or ""
CIRCLE_APP_NAME = "Family Circle"
CIRCLE_APP_SCHEME = "familyos-outsider"  # apps/outsider/app.json "scheme"
CIRCLE_APP_COLOUR = "#50B888"

# Emergency shutdown (apps/departments/ops/pause.py): waiting emails and pushes older than this when the service comes back are dropped.
PAUSE_STALE_DELIVERY_HOURS = int(env("PAUSE_STALE_DELIVERY_HOURS", "6") or 6)
