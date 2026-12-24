"""How a session carries its surface (ADR 0003, surfaces.md section 3)."""

from __future__ import annotations

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

SURFACES = ("console", "family", "outsider")
SURFACE_REFUSED = "This account can't sign in here."


def resolve_surface(*, account, requested: str | None) -> str:
    """The surface a new session is for (ADR 0003, surfaces.md §3).

    Only the console account gets a console session. Outsiders get outsider
    sessions; everyone else family sessions. With SURFACE_LOCK_ENABLED, asking
    for a surface the account may not use is refused with one message for
    every case, so the answer reveals nothing about the account.
    """
    from django.conf import settings

    if requested not in (None, "", *SURFACES):
        raise ValidationPlatformError("Unknown surface.")
    if account.is_console_holder:
        natural = "console"
    elif getattr(account, "realm", "family") == "outside":
        natural = "outsider"
    else:
        natural = "family"
    if not requested:
        return natural
    if requested == natural:
        return requested
    if getattr(settings, "SURFACE_LOCK_ENABLED", False):
        raise PermissionDeniedError(SURFACE_REFUSED)
    # Lock off: family accounts keep using the web, stamped as family sessions.
    return natural if natural != "console" else requested
