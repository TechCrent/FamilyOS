"""Session policy that depends on which app a session belongs to."""

from __future__ import annotations

from django.conf import settings

from apps.platform.common.exceptions import StepUpRequiredError


def is_console(session) -> bool:
    """A console session, or any session of the console account (should the surface lock ever be off)."""
    if getattr(session, "surface", "") == "console":
        return True
    account = getattr(session, "account", None)
    return bool(account is not None and getattr(account, "is_console_holder", False))


NO_IDLE_LOCK = 10 * 365 * 24 * 3600  # ten years: in effect, never


def idle_timeout(session) -> int:
    """Seconds of inactivity before a session locks: shorter for the console."""
    if is_console(session):
        return int(getattr(settings, "CONSOLE_IDLE_TIMEOUT_SECONDS", 900))
    if getattr(session, "surface", "") == "familyai":
        # FamilyAI (ADR 0005 C38) never locks for lack of use. It still ends whenever its
        # family-app session ends, and Sensitive cards still need the phone's lock to confirm.
        return NO_IDLE_LOCK
    if getattr(session, "surface", "") == "family_web":
        from apps.platform.family_web.gate import lock_seconds

        return lock_seconds(session)
    return int(getattr(settings, "SESSION_IDLE_TIMEOUT_SECONDS", 900))


def step_up_seconds() -> int:
    return int(getattr(settings, "CONSOLE_STEP_UP_SECONDS", 300))


def require_console_step_up(request, what: str) -> None:
    """Risky console actions need a fresh password-and-code check. Sessions of the phone apps are
    unaffected: this applies only to a console session."""
    session = getattr(request, "auth_session", None)
    if session is None or not is_console(session):
        return
    if not session.has_recent_step_up(step_up_seconds()):
        raise StepUpRequiredError(f"Enter your password and authenticator code to {what}.",
                                  details={"valid_for_seconds": step_up_seconds()})
