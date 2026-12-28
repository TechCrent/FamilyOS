import base64
import ipaddress
import json
import os
import socket

import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("USE_SQLITE", "true")
os.environ.setdefault("CELERY_TASK_ALWAYS_EAGER", "true")
os.environ.setdefault("DJANGO_SECRET_KEY", "test-secret-key")

# Tests run with DEBUG off, so platform encryption needs a real key ring: a
# fresh random, test-only one per run (ADR 0002 D6). Set on settings because
# pytest-django imports settings before this file's environment changes apply.
_TEST_PLATFORM_KEYS = json.dumps(
    {"active": "test", "keys": {"test": base64.urlsafe_b64encode(os.urandom(32)).decode()}}
)


# No test reaches outside this machine (FamilyAI stage 0): a connection to anything but a loopback address fails.
# Tests that exercise a provider use a fake connection (see assistant/tests/test_claude_adapter.py).
_real_connect = socket.socket.connect
_real_connect_ex = socket.socket.connect_ex


def _local_only(address):
    host = address[0] if isinstance(address, tuple) else None
    if host is None:  # Unix sockets and the like stay on the machine
        return
    if host == "localhost":
        return
    try:
        if ipaddress.ip_address(host.split("%")[0]).is_loopback:
            return
    except ValueError:
        pass
    raise ConnectionRefusedError(f"Tests may not reach outside this machine (tried {host}).")


def _guarded_connect(self, address):
    _local_only(address)
    return _real_connect(self, address)


def _guarded_connect_ex(self, address):
    _local_only(address)
    return _real_connect_ex(self, address)


socket.socket.connect = _guarded_connect
socket.socket.connect_ex = _guarded_connect_ex

# Pydantic AI refuses real model calls during tests; a test that sends a request through a fake connection turns this
# back on for itself only.
try:
    import pydantic_ai.models

    pydantic_ai.models.ALLOW_MODEL_REQUESTS = False
except ImportError:  # the assistant's AI packages are optional
    pass


@pytest.fixture(scope="session", autouse=True)
def _sign_in_limits_keep_the_real_clock():
    """Loaded before any test: loaded first inside a test that stops the clock, it would keep the stopped clock for good."""
    import rest_framework.throttling  # noqa: F401


@pytest.fixture(autouse=True)
def _platform_keys(settings):
    if not (settings.PLATFORM_KEYS or settings.PLATFORM_KEYS_FILE):
        settings.PLATFORM_KEYS = _TEST_PLATFORM_KEYS


@pytest.fixture(autouse=True)
def _assistant_jobs_in_the_test(settings):
    settings.ASSISTANT_TASKS_INLINE = False  # no threads beside a test's own transaction


@pytest.fixture(autouse=True)
def _celery_jobs_run_in_the_test(settings):
    """Queued jobs run straight away, with no Redis. Set on the Celery app itself: the environment line above
    comes too late wherever no local .env sets it, as on CI (memory tests failed there)."""
    from config.celery import app as celery_app

    settings.CELERY_TASK_ALWAYS_EAGER = True
    celery_app.conf.task_always_eager = True


@pytest.fixture(autouse=True)
def _two_step_rule_off(settings):
    """Required two-step sign-in sends reminders and blocks after a deadline. Off by default
    so unrelated tests aren't affected; authn/tests/test_console_security.py turns it on."""
    settings.TWO_STEP_REQUIRED_FOR_ADULTS = False


@pytest.fixture(autouse=True)
def _session_proof_off(settings):
    """Device-signed requests are off by default so unrelated tests can use a bare bearer token;
    authn/tests/test_session_proof.py turns them on."""
    settings.SESSION_PROOF_REQUIRED = False


@pytest.fixture(autouse=True)
def _phones_already_approved(request, monkeypatch):
    """The console approves every phone, the first included, and tests run that rule. Tests about something else that
    sign a member in beside a console say so with the `phones_already_approved` marker."""
    if request.node.get_closest_marker("phones_already_approved") is not None:
        monkeypatch.setattr("apps.platform.authn.services.console_must_approve", lambda account: False)


@pytest.fixture(autouse=True)
def _private_cache(settings):
    """Each test gets its own empty in-memory cache, so typing and rate limits never carry over."""
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "tests"}}
    from django.core.cache import cache

    cache.clear()


@pytest.fixture(autouse=True)
def _fast_password_hashing(settings):
    # Production PBKDF2 is deliberately slow; tests create many accounts.
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture
def family_group(db):
    from apps.departments.families.models import FamilyGroup

    return FamilyGroup.objects.create(slug="family", name="Sample Family")


@pytest.fixture
def other_family(db):
    from apps.departments.families.models import FamilyGroup

    return FamilyGroup.objects.create(slug="other-family", name="Other Family")


@pytest.fixture
def person(db):
    from apps.platform.identity.models import Person

    import datetime

    return Person.objects.create(
        legal_name="Ada Appiah", preferred_name="Ada", date_of_birth=datetime.date(1990, 4, 12)
    )


@pytest.fixture
def other_person(db):
    from apps.platform.identity.models import Person

    import datetime

    return Person.objects.create(
        legal_name="Other Person", preferred_name="Other", date_of_birth=datetime.date(1988, 9, 3)
    )


@pytest.fixture
def account(db, person):
    from apps.platform.identity.models import UserAccount

    return UserAccount.objects.create_user(
        username="ada", password="CorrectHorseBattery1!", person=person
    )


@pytest.fixture
def other_account(db, other_person):
    from apps.platform.identity.models import UserAccount

    return UserAccount.objects.create_user(
        username="other", password="CorrectHorseBattery1!", person=other_person
    )


@pytest.fixture
def membership(db, family_group, person):
    from apps.departments.families.models import FamilyMembership

    return FamilyMembership.objects.create(
        family_group=family_group,
        person=person,
        status=FamilyMembership.MembershipStatus.ACTIVE,
    )


@pytest.fixture
def permission_view_members(db):
    from apps.platform.authz.models import Permission

    # The catalogue migration (authz.0008) already made it.
    return Permission.objects.get_or_create(code="d02.members.view", defaults={"name": "View family members", "department": "D02"})[0]


@pytest.fixture
def role_member(db, family_group, permission_view_members):
    from apps.platform.authz.models import Role

    role = Role.objects.create(
        family_group=family_group,
        code="member",
        name="Family Member",
        department="D02",
    )
    role.permissions.add(permission_view_members)
    return role


@pytest.fixture
def role_assignment(db, account, family_group, role_member):
    from apps.platform.authz.models import RoleAssignment

    return RoleAssignment.objects.create(
        account=account, family_group=family_group, role=role_member
    )


@pytest.fixture(autouse=True)
def _family_lives_in_ghana(settings):
    """The made-up test family lives in Ghana; the settings themselves have no home country (docs/setup/region.md)."""
    settings.HOME_CURRENCY = "GHS"
    settings.HOME_DIAL_CODE = "233"
