from __future__ import annotations

from django.http import JsonResponse
from django.utils import timezone


class IdleLockMiddleware:
    """Lock after a while without use (policy.idle_timeout) for API session tokens.

    Refresh/navigation cannot bypass lock: the session remains locked until
    explicit reauthentication.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        session = getattr(request, "auth_session", None)
        if session and session.is_active and not session.is_locked:
            idle_seconds = (timezone.now() - session.last_activity_at).total_seconds()
            from .policy import idle_timeout

            timeout = idle_timeout(session)
            if idle_seconds >= timeout:
                session.lock()
                request.session_idle_locked = True

        if getattr(request, "session_idle_locked", False):
            path = request.path
            allow = (
                path.endswith("/api/v1/auth/reauthenticate/")
                or path.endswith("/api/v1/auth/logout/")
                or path.endswith("/api/v1/auth/session/")
                or path.endswith("/api/v1/health/")
                # ADR 0005: the family app's auto-lock doesn't stop linking (C8); FamilyAI unlocks with C7.
                or path.endswith("/api/v1/auth/familyai/link-code/")
                or path.endswith("/api/v1/auth/familyai/link-secret/")
                or path.endswith("/api/v1/auth/familyai/challenge/")
                or path.endswith("/api/v1/auth/familyai/unlock/")
                or path.endswith("/api/v1/auth/familyai/check/")
            )
            if not allow and path.startswith("/api/"):
                return JsonResponse(
                    {
                        "error": {
                            "code": "session_idle_locked",
                            "message": (
                                "Session locked after inactivity. "
                                "Reauthentication is required."
                            ),
                            "details": {},
                        }
                    },
                    status=401,
                )

        return self.get_response(request)
