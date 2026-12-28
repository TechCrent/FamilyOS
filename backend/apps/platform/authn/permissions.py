from rest_framework.permissions import BasePermission

from apps.platform.common.exceptions import IdleLockedError, TwoStepRequiredError


class IsAuthenticatedAndUnlocked(BasePermission):
    """Require authentication and an unlocked session."""

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        locked = getattr(request, "session_idle_locked", False) or (
            getattr(request, "auth_session", None) is not None
            and request.auth_session.is_locked
        )
        if locked:
            raise IdleLockedError(
                "Session locked after inactivity. Reauthentication is required."
            )
        if not getattr(view, "allowed_before_two_step", False):
            from .two_step import must_set_up_now

            # A passkey is already two steps, so the web version has nothing more to set up (ADR 0007).
            on_web = getattr(getattr(request, "auth_session", None), "surface", "") == "family_web"
            if not on_web and must_set_up_now(request.user):
                raise TwoStepRequiredError(
                    "Turn on two-step sign-in to carry on. It's required for every adult in the family."
                )
        return True


class AllowLockedSession(BasePermission):
    """Allow authenticated users even when the session is idle-locked."""

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)
