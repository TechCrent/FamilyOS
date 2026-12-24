"""Resolve the active family-group context for an authenticated request."""

from __future__ import annotations

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.departments.families.models import FamilyGroup, FamilyMembership


# The API areas (the part after /api/v1/) the Family Circle app calls. A Circle account gets no family context
# anywhere else, so a family department that forgets a membership check still shows them nothing.
CIRCLE_API_AREAS = frozenset({"auth", "notifications", "messages", "circle", "finance", "businesses", "documents"})


def _api_area(request) -> str | None:
    parts = (getattr(request, "path", "") or "").strip("/").split("/")
    if len(parts) >= 3 and parts[0] == "api" and parts[1].startswith("v"):
        return parts[2]
    return None


def resolve_family_group(request, *, required: bool = True) -> FamilyGroup | None:
    """Family context from session, then X-Family-Group-Id / query / body."""
    family_group = None
    session = getattr(request, "auth_session", None)
    if session and session.family_group_id:
        family_group = session.family_group

    header_id = request.headers.get("X-Family-Group-Id")
    query_id = request.query_params.get("family_group_id")
    body_id = None
    if hasattr(request, "data") and isinstance(request.data, dict):
        body_id = request.data.get("family_group_id")

    selected = header_id or query_id or body_id
    if selected:
        try:
            family_group = FamilyGroup.objects.get(id=selected, is_archived=False)
        except FamilyGroup.DoesNotExist as exc:
            raise ValidationPlatformError("Family group not found.") from exc

    if family_group is None:
        if required:
            raise ValidationPlatformError(
                "Family group context is required "
                "(session context, X-Family-Group-Id, or family_group_id)."
            )
        return None

    if not request.user or not request.user.is_authenticated:
        raise PermissionDeniedError("Authentication required.")

    from apps.surfaces.console import manages_family

    if manages_family(request.user, family_group):
        # ADR 0003: the console manages the family without being a member of it.
        return family_group
    if getattr(request.user, "realm", "family") == "outside":
        # Family Circle: the family their Circle profile belongs to, and only in the areas the Circle app uses
        #. Inside them, what they may see is still decided record by record.
        area = _api_area(request)
        if area is not None and area not in CIRCLE_API_AREAS:
            raise PermissionDeniedError("That isn't available in Family Circle.")
        from apps.departments.circle.models import CircleProfile

        if CircleProfile.objects.filter(account=request.user, family_group=family_group).exists():
            return family_group
        raise PermissionDeniedError("No connection to this family group.")
    if not FamilyMembership.objects.filter(
        family_group=family_group,
        person=request.user.person,
        status=FamilyMembership.MembershipStatus.ACTIVE,
        is_archived=False,
    ).exists():
        raise PermissionDeniedError("No active membership in this family group.")

    return family_group
