from __future__ import annotations

from rest_framework import status
from rest_framework.response import Response


class PlatformError(Exception):
    """Base platform exception."""

    code = "platform_error"
    status_code = status.HTTP_400_BAD_REQUEST

    def __init__(self, message: str, *, details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class PermissionDeniedError(PlatformError):
    code = "permission_denied"
    status_code = status.HTTP_403_FORBIDDEN


class IdleLockedError(PlatformError):
    code = "session_idle_locked"
    status_code = status.HTTP_401_UNAUTHORIZED


class StepUpRequiredError(PlatformError):
    """A risky console action: the password and authenticator code are needed again first."""

    code = "step_up_required"
    status_code = status.HTTP_403_FORBIDDEN


class TwoStepRequiredError(PlatformError):
    """The deadline to turn on two-step sign-in has passed; only setting it up is allowed."""

    code = "two_step_required"
    status_code = status.HTTP_403_FORBIDDEN


class MfaRequiredError(PlatformError):
    """Sign-in needs a second factor (authenticator code or recovery code)."""

    code = "mfa_required"
    status_code = status.HTTP_401_UNAUTHORIZED


class DevicePendingError(PlatformError):
    """This device is registered but not yet authorised."""

    code = "device_pending"
    status_code = status.HTTP_403_FORBIDDEN


class TooManyAttemptsError(PlatformError):
    code = "too_many_attempts"
    status_code = status.HTTP_429_TOO_MANY_REQUESTS


class FamilyAICheckNeededError(PlatformError):
    """The FamilyAI app hasn't shown lately that the family app is still on the phone (ADR 0005)."""

    code = "familyai_check_needed"
    status_code = status.HTTP_403_FORBIDDEN


class FamilyAILockedError(PlatformError):
    """What was started in the FamilyAI app may read private things, and the family app is locked (ADR 0005 C91): the app
    asks for the phone's lock and tries again."""

    code = "familyai_locked"
    status_code = status.HTTP_403_FORBIDDEN


class PasskeyNeededError(PlatformError):
    """On the web, this one action has to be signed with the passkey (ADR 0007). `details` holds what to sign."""

    code = "passkey_needed"
    status_code = status.HTTP_403_FORBIDDEN


class WebTimeUpError(PlatformError):
    """Today's time on the web is used up, for someone who also has the Android app (ADR 0007)."""

    code = "web_time_up"
    status_code = status.HTTP_403_FORBIDDEN


class ValidationPlatformError(PlatformError):
    code = "validation_error"
    status_code = status.HTTP_400_BAD_REQUEST


def api_exception_handler(exc, context):
    # Lazy import avoids circular import with DRF settings loading.
    from django.core.exceptions import ValidationError as DjangoValidationError
    from rest_framework.views import exception_handler

    if isinstance(exc, PlatformError):
        return Response(
            {
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                }
            },
            status=exc.status_code,
        )
    if isinstance(exc, DjangoValidationError):  # e.g. an id that isn't one
        return Response({"error": {"code": "validation_error", "message": "Something in the request isn't valid.", "details": {}}}, status=400)
    response = exception_handler(exc, context)
    if response is not None:
        # Keep DRF's specific code (not_authenticated, authentication_failed,
        # not_found, throttled...) so clients can react: e.g. the web app sends
        # someone whose session was ended back to sign-in.
        code = getattr(exc, "default_code", "") or "api_error"
        detail = getattr(exc, "detail", None)
        message = str(detail) if isinstance(detail, str) else "Request could not be completed."
        response.data = {"error": {"code": code, "message": message, "details": response.data}}
    return response
