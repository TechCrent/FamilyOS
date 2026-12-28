"""What each surface may call (ADR 0003, surfaces.md section 3)."""

from rest_framework.permissions import BasePermission


class ConsoleSurfaceOnly(BasePermission):
    """ADR 0003: console endpoints answer console sessions of the console account only."""

    message = "The console office only."

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        session = getattr(request, "auth_session", None)
        return bool(
            session is not None
            and session.surface == "console"
            and getattr(request.user, "is_console_holder", False)
            and request.user.is_active
        )


class FamilySurfaceOnly(BasePermission):
    message = "The family app only."

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        session = getattr(request, "auth_session", None)
        return bool(
            session is not None
            and session.surface in ("family", "family_web")  # the same app, on a phone or in a browser (ADR 0007)
            and getattr(request.user, "realm", "family") == "family"
            and not getattr(request.user, "is_console_holder", False)
            and request.user.is_active
        )


class FamilyWebSurfaceOnly(BasePermission):
    message = "The web version only."

    def has_permission(self, request, view):
        session = getattr(request, "auth_session", None)
        return bool(request.user and request.user.is_authenticated and session is not None and session.surface == "family_web")


class FamilyAISurfaceOnly(BasePermission):
    """ADR 0005: the FamilyAI app's session, linked to a family session (checked on every request)."""

    message = "FamilyAI only."

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        session = getattr(request, "auth_session", None)
        return bool(
            session is not None
            and session.surface == "familyai"
            and session.parent_id is not None
            and getattr(request.user, "realm", "family") == "family"
            and not getattr(request.user, "is_console_holder", False)
            and request.user.is_active
        )


class OutsiderSurfaceOnly(BasePermission):
    message = "This works in Family Circle only."

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        session = getattr(request, "auth_session", None)
        return bool(
            session is not None
            and session.surface == "outsider"
            and getattr(request.user, "realm", "family") == "outside"
            and request.user.is_active
        )
