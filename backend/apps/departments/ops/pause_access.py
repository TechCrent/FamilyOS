"""Who may pause the service, and who may switch it back on (emergency shutdown).

Only the console account (the family affairs manager), from its own console, and each time with the password
AND a fresh authenticator code checked on that very request, whatever step-up happened a minute ago. It uses
the existing building blocks and weakens none of them:
- the console surface and the console office (apps.surfaces.console), and a console device the office trusts;
- authn.services.step_up: password, then the code (used once: a code can't be replayed), and the same
  failure counting that signs a session out after too many wrong tries;
- the sign-in lockout (authn.services.is_locked_out, counted per address for the lift form) and failure alerts as signing in, for the lift form.
Every wrong detail gives the same message, so nothing says which part was wrong or whether a name exists.
"""

from __future__ import annotations

from django.contrib.auth import authenticate

from apps.platform.authn import services as authn
from apps.platform.authn.models import AuthenticationEvent
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.surfaces.console import is_console_office

from .pause import SHUT_DOWN_WORD, TURN_ON_WORD, word_matches

LIFT_EVERYWHERE_TIMES = 10  # wrong tries from every address together, as a multiple of the sign-in limit
GENERIC = "Those details didn't match. Check them and try again."


def is_console_manager(request) -> bool:
    """The console account, on a console session."""
    session = getattr(request, "auth_session", None)
    return bool(session is not None and getattr(session, "surface", "") == "console"
                and is_console_office(getattr(request, "user", None)))


def verify_for_shutdown(request, *, password, code, word) -> None:
    """Raises unless this request proves the manager again, right now. Nothing is changed on failure other
    than the usual failure count."""
    if not is_console_manager(request):
        raise PermissionDeniedError("The console office only.")
    authn._require_authorised_session(request)
    account = request.user
    if not word_matches(word, SHUT_DOWN_WORD):
        raise PermissionDeniedError(GENERIC)
    if not isinstance(password, str) or not isinstance(code, str) or not password or not code.strip():
        raise PermissionDeniedError(GENERIC)
    if authn._confirmed_totp(account) is None:
        raise PermissionDeniedError("Set up your authenticator first. It is needed to do this.")
    try:
        authn.step_up(request=request, password=password, code=code)
    except (PermissionDeniedError, ValidationPlatformError):
        session = request.auth_session
        session.refresh_from_db()
        if not session.is_active:
            raise  # too many wrong tries ended this session; say so
        raise PermissionDeniedError(GENERIC) from None


def _lift_locked(username: str, ip: str | None) -> bool:
    """The sign-in lockout, counted per address: a stranger guessing from elsewhere mustn't keep the manager from
    switching the service back on. A much higher count across all addresses still stops a wider attack."""
    from django.conf import settings

    if ip is None:
        return authn.is_locked_out(username)
    everywhere = getattr(settings, "LOGIN_MAX_FAILURES", 5) * LIFT_EVERYWHERE_TIMES
    return authn.is_locked_out(username, ip=ip) or authn.is_locked_out(username, limit=everywhere)


def verify_for_lift(request, *, username, password, code, word):
    """The console manager proves who they are without a session. Returns the account; raises the one generic
    error for anything wrong. Creates no session and signs nobody in."""
    username = username.strip()[:150] if isinstance(username, str) else ""
    ip, ua = authn._client_meta(request)
    if not word_matches(word, TURN_ON_WORD):
        raise PermissionDeniedError(GENERIC)
    if not (username and isinstance(password, str) and password and isinstance(code, str) and code.strip()):
        raise PermissionDeniedError(GENERIC)
    if _lift_locked(username, ip):
        raise PermissionDeniedError(GENERIC)
    from apps.platform.authn.signin_alerts import after_failure

    def fail(event_type: str):
        AuthenticationEvent.objects.create(account=None, event_type=event_type, success=False, ip_address=ip,
                                           user_agent=ua, details={"username": username, "via": "service_lift"})
        after_failure(username=username)
        raise PermissionDeniedError(GENERIC)

    account = authenticate(request, username=username, password=password)  # also costs time for unknown names
    if account is None or not account.is_active or not account.is_console_holder:
        fail("login_failed")
    authenticator = authn._confirmed_totp(account)
    if authenticator is None or authn._verify_second_factor(account=account, authenticator=authenticator, code=code) is None:
        fail("mfa_failed")
    return account
