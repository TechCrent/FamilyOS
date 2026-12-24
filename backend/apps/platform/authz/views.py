import datetime

from django.db.models import Q
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.authn.permissions import IsAuthenticatedAndUnlocked
from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import Person, UserAccount
from apps.surfaces.permissions import ConsoleSurfaceOnly, FamilySurfaceOnly

from . import authority, private_access
from .models import DelegatedAuthority, EmergencyAccessGrant, PrivateAccessRequest, RoleAssignment
from .services import has_permission, user_permission_codes


class MyPermissionsView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        codes = sorted(user_permission_codes(account=request.user, family_group=family))
        assignments = RoleAssignment.objects.filter(
            account=request.user,
            family_group=family,
            is_archived=False,
        ).select_related("role")
        return Response(
            {
                "family_group_id": str(family.id),
                "permissions": codes,
                # Adults manage their own Circle people.
                "adult": request.user.person is not None and not authority.is_minor(request.user.person),
                "roles": [
                    {
                        "code": a.role.code,
                        "name": a.role.name,
                        "department": a.role.department,
                    }
                    for a in assignments
                ],
            }
        )


# ---- Delegated authority and emergency access --------------------------------
# Shared platform primitives (specs/platform-delegated-authority-and-emergency-access.md).


def _person(person_id) -> Person:
    try:
        return Person.objects.get(id=person_id, is_archived=False)
    except (Person.DoesNotExist, ValueError, TypeError) as exc:
        raise ValidationPlatformError("Person not found.") from exc
    except Exception as exc:  # malformed UUID raises django ValidationError
        raise ValidationPlatformError("Person not found.") from exc


def _dt(value):
    if not value:
        return None
    parsed = parse_datetime(str(value))
    if parsed is None:
        raise ValidationPlatformError(f"Invalid date-time: {value}")
    return parsed


def _delegation_json(d: DelegatedAuthority) -> dict:
    return {
        "id": str(d.id),
        "represented_person_id": str(d.represented_id),
        "representative_person_id": str(d.representative_id),
        "basis": d.basis,
        "status": d.status,
        "reason": d.reason,
        "scopes": [
            {
                "department": s.department,
                "resource_type": s.resource_type,
                "permitted_actions": s.permitted_actions,
            }
            for s in d.scopes.all()
        ],
        "restricted_actions": d.restricted_actions,
        "starts_at": d.starts_at,
        "expires_at": d.expires_at,
        "review_at": d.review_at,
        "may_subdelegate": d.may_subdelegate,
        "ended_at": d.ended_at,
        "end_reason": d.end_reason,
    }


def _family_delegation(request, delegation_id) -> DelegatedAuthority:
    family = resolve_family_group(request)
    try:
        return DelegatedAuthority.objects.get(id=delegation_id, family_group=family)
    except DelegatedAuthority.DoesNotExist as exc:
        raise PermissionDeniedError("Delegation not found.") from exc


class DelegationListCreateView(APIView):
    def get(self, request):
        """Delegations you hold, that act for you, or that you granted.
        Delegation approvers see every delegation in the family."""
        family = resolve_family_group(request)
        qs = DelegatedAuthority.objects.filter(family_group=family)
        if not has_permission(
            account=request.user,
            family_group=family,
            permission_code=authority.PERM_APPROVE_DELEGATIONS,
        ):
            me = request.user.person_id
            qs = qs.filter(
                Q(represented_id=me) | Q(representative_id=me) | Q(granted_by=request.user)
            )
        return Response([_delegation_json(d) for d in qs.prefetch_related("scopes")])

    def post(self, request):
        family = resolve_family_group(request)
        delegation = authority.grant_delegation(
            family_group=family,
            represented=_person(request.data.get("represented_person_id")),
            representative=_person(request.data.get("representative_person_id")),
            basis=request.data.get("basis") or "",
            scopes=request.data.get("scopes") or [],
            granted_by=request.user,
            reason=request.data.get("reason") or "",
            starts_at=_dt(request.data.get("starts_at")),
            expires_at=_dt(request.data.get("expires_at")),
            review_at=_dt(request.data.get("review_at")),
            restricted_actions=request.data.get("restricted_actions") or [],
            may_subdelegate=bool(request.data.get("may_subdelegate", False)),
        )
        return Response(_delegation_json(delegation), status=status.HTTP_201_CREATED)


class DelegationApproveView(APIView):
    def post(self, request, delegation_id):
        d = authority.approve_delegation(
            delegation=_family_delegation(request, delegation_id), actor=request.user
        )
        return Response(_delegation_json(d))


class DelegationRejectView(APIView):
    def post(self, request, delegation_id):
        d = authority.reject_delegation(
            delegation=_family_delegation(request, delegation_id),
            actor=request.user,
            reason=request.data.get("reason") or "",
        )
        return Response(_delegation_json(d))


class DelegationRevokeView(APIView):
    def post(self, request, delegation_id):
        d = authority.revoke_delegation(
            delegation=_family_delegation(request, delegation_id),
            actor=request.user,
            reason=request.data.get("reason") or "",
        )
        return Response(_delegation_json(d))


def _grant_json(g: EmergencyAccessGrant) -> dict:
    return {
        "id": str(g.id),
        "requested_by": g.requested_by.username,
        "department": g.department,
        "resource_type": g.resource_type,
        "resource_id": g.resource_id,
        "justification": g.justification,
        "verification_method": g.verification_method,
        "starts_at": g.starts_at,
        "expires_at": g.expires_at,
        "revoked_at": g.revoked_at,
        "reviewed_at": g.reviewed_at,
        "review_outcome": g.review_outcome,
    }


def _family_grant(request, grant_id) -> EmergencyAccessGrant:
    family = resolve_family_group(request)
    try:
        return EmergencyAccessGrant.objects.select_related("requested_by").get(
            id=grant_id, family_group=family
        )
    except EmergencyAccessGrant.DoesNotExist as exc:
        raise PermissionDeniedError("Emergency access grant not found.") from exc


class EmergencyAccessListCreateView(APIView):
    def get(self, request):
        """Your own grants; reviewers see every grant in the family.
        ?outstanding=1 lists only grants still awaiting review."""
        family = resolve_family_group(request)
        qs = EmergencyAccessGrant.objects.filter(family_group=family).select_related(
            "requested_by"
        )
        if not has_permission(
            account=request.user,
            family_group=family,
            permission_code=authority.PERM_REVIEW_EMERGENCY,
        ):
            qs = qs.filter(requested_by=request.user)
        if request.query_params.get("outstanding") in {"1", "true", "yes"}:
            qs = qs.filter(reviewed_at__isnull=True)
        return Response([_grant_json(g) for g in qs])

    def post(self, request):
        family = resolve_family_group(request)
        try:
            minutes = int(request.data.get("duration_minutes") or 0)
        except (TypeError, ValueError) as exc:
            raise ValidationPlatformError("duration_minutes must be a whole number.") from exc
        notify_ids = [str(i) for i in (request.data.get("notify_account_ids") or [])]
        try:
            notify = list(UserAccount.objects.filter(id__in=notify_ids))
        except Exception as exc:  # malformed ids
            raise ValidationPlatformError("notify_account_ids contains an invalid id.") from exc
        grant = authority.request_emergency_access(
            family_group=family,
            account=request.user,
            department=request.data.get("department") or "",
            resource_type=request.data.get("resource_type") or "",
            resource_id=request.data.get("resource_id") or "",
            justification=request.data.get("justification") or "",
            verification_method=request.data.get("verification_method") or "",
            duration=datetime.timedelta(minutes=minutes),
            notify=notify,
        )
        return Response(_grant_json(grant), status=status.HTTP_201_CREATED)


class EmergencyAccessReviewView(APIView):
    def post(self, request, grant_id):
        grant = authority.review_emergency_access(
            grant=_family_grant(request, grant_id),
            reviewer=request.user,
            outcome=request.data.get("outcome") or "",
            notes=request.data.get("notes") or "",
        )
        return Response(_grant_json(grant))


class EmergencyAccessRevokeView(APIView):
    def post(self, request, grant_id):
        grant = authority.revoke_emergency_access(
            grant=_family_grant(request, grant_id), actor=request.user
        )
        return Response(_grant_json(grant))


def _private_row(request, request_id):
    family = resolve_family_group(request)
    row = PrivateAccessRequest.objects.filter(
        id=request_id, family_group=family
    ).select_related("subject", "requester", "grant").first()
    if row is None or not private_access.visible_for(
        account=request.user, family_group=family
    ).filter(id=row.id).exists():
        raise PermissionDeniedError("Private access request not found.")
    return row


class PrivateAccessView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        qs = private_access.visible_for(account=request.user, family_group=family)
        return Response([private_access.serialize(row, request.user) for row in qs])

    def post(self, request):
        if not ConsoleSurfaceOnly().has_permission(request, self):
            raise PermissionDeniedError("Only the console office can request private access.")
        family = resolve_family_group(request)
        row = private_access.create_request(
            actor=request.user,
            family_group=family,
            subject=_person(request.data.get("subject_person_id")),
            resource_type=request.data.get("resource_type") or "",
            # The console asks for an area; the member picks the records (it can't know their ids).
            resource_id="",
            reason=request.data.get("reason") or "",
            access_level=request.data.get("access_level") or "view",
            is_emergency=bool(request.data.get("is_emergency", False)),
        )
        return Response(private_access.serialize(row, request.user), status=status.HTTP_201_CREATED)


class PrivateAccessDetailView(APIView):
    def get(self, request, request_id):
        return Response(private_access.serialize(_private_row(request, request_id), request.user))


class PrivateAccessDecideView(APIView):
    permission_classes = [IsAuthenticatedAndUnlocked, FamilySurfaceOnly]

    def post(self, request, request_id):
        row = _private_row(request, request_id)
        row = private_access.decide_consent(
            row=row, actor=request.user, decision=request.data.get("decision") or "",
            chosen=request.data.get("chosen_ids") or [], reason=request.data.get("reason") or "",
        )
        return Response(private_access.serialize(row, request.user))


class PrivateAccessRecordsView(APIView):
    """The member's own records in the requested area, to tick which to share (10 at a time)."""

    permission_classes = [IsAuthenticatedAndUnlocked, FamilySurfaceOnly]

    def get(self, request, request_id):
        from apps.platform.authz.private_records import describe
        from apps.platform.common.paging import paged

        row = _private_row(request, request_id)
        qs, fields = private_access.member_records(row=row, actor=request.user, q=(request.query_params.get("q") or "").strip())
        if fields is None:
            return paged(request, [])
        return paged(request, qs, lambda obj: describe(obj, *fields))


class PrivateAccessVoteView(APIView):
    permission_classes = [IsAuthenticatedAndUnlocked, FamilySurfaceOnly]

    def post(self, request, request_id):
        row = _private_row(request, request_id)
        row = private_access.cast_vote(
            row=row,
            actor=request.user,
            decision=request.data.get("decision") or "",
            reason=request.data.get("reason") or "",
        )
        return Response(private_access.serialize(row, request.user))


class PrivateAccessObjectionView(APIView):
    permission_classes = [IsAuthenticatedAndUnlocked, FamilySurfaceOnly]

    def post(self, request, request_id):
        row = _private_row(request, request_id)
        row = private_access.add_objection(
            row=row, actor=request.user, objection=request.data.get("objection") or ""
        )
        return Response(private_access.serialize(row, request.user))


class PrivateAccessRevokeView(APIView):
    permission_classes = [IsAuthenticatedAndUnlocked, FamilySurfaceOnly]

    def post(self, request, request_id):
        row = _private_row(request, request_id)
        row = private_access.revoke(row=row, actor=request.user)
        return Response(private_access.serialize(row, request.user))


class PrivateAccessOpenVoteView(APIView):
    permission_classes = [IsAuthenticatedAndUnlocked, ConsoleSurfaceOnly]

    def post(self, request, request_id):
        row = _private_row(request, request_id)
        row = private_access.open_vote(row=row, actor=request.user)
        return Response(private_access.serialize(row, request.user))


class PrivateAccessActivityView(APIView):
    def get(self, request, request_id):
        row = _private_row(request, request_id)
        return Response(
            [
                {
                    "id": str(item.id),
                    "action": item.action,
                    "summary": item.summary,
                    "after": item.after,
                    "created_at": item.created_at,
                }
                for item in private_access.request_activity(row=row)
            ]
        )


class AudienceView(APIView):
    """Who can see a sensitive record, and why (Batch 12.3). Owners and managers only."""

    def get(self, request, object_type, object_id):
        from .audience import who_can_see

        family = resolve_family_group(request)
        return Response(who_can_see(account=request.user, family_group=family, object_type=object_type, object_id=object_id))


# --- Roles, from the console ---------------------------------------------------


from . import roles as role_service  # noqa: E402
from .models import Role  # noqa: E402


def _until(value):
    if not value:
        return None
    from django.utils import timezone as tz

    parsed = parse_datetime(str(value))
    if parsed is None and len(str(value)) == 10:
        try:
            day = datetime.date.fromisoformat(str(value))
        except ValueError:
            day = None
        parsed = datetime.datetime.combine(day, datetime.time(23, 59, 59)) if day else None
    if parsed is None:
        raise ValidationPlatformError("Until must be a date.")
    return tz.make_aware(parsed) if tz.is_naive(parsed) else parsed


def _console_family(request):
    from apps.surfaces.console import manages_family

    fg = resolve_family_group(request)
    if not manages_family(request.user, fg):
        raise PermissionDeniedError("Only the console manages roles.")
    return fg


def _body(request) -> dict:
    if not isinstance(request.data, dict):
        raise ValidationPlatformError("Send the details as an object.")
    return request.data


def _role(request, role_id):
    fg = _console_family(request)
    role = Role.objects.filter(id=role_id, family_group=fg, is_archived=False).first()
    if role is None:
        raise PermissionDeniedError("Role not found.")
    return role


class RoleListView(APIView):
    permission_classes = [IsAuthenticatedAndUnlocked, ConsoleSurfaceOnly]

    def get(self, request):
        fg = _console_family(request)
        return Response({"roles": role_service.roles_for(fg), "catalogue": role_service.catalogue()})

    def post(self, request):
        fg = _console_family(request)
        d = _body(request)
        role = role_service.save_role(holder=request.user, family_group=fg, name=d.get("name"), description=d.get("description") or "",
                                      permissions=d.get("permissions") or [], reason=d.get("reason"), password=d.get("password") or "",
                                      request=request)
        return Response(role_service.role_dict(role), status=status.HTTP_201_CREATED)


class RoleDetailView(APIView):
    permission_classes = [IsAuthenticatedAndUnlocked, ConsoleSurfaceOnly]

    def patch(self, request, role_id):
        role = _role(request, role_id)
        d = _body(request)
        role = role_service.save_role(holder=request.user, family_group=role.family_group, role=role, name=d.get("name", role.name),
                                      description=d.get("description", role.description), permissions=d.get("permissions"),
                                      reason=d.get("reason"), password=d.get("password") or "", request=request)
        return Response(role_service.role_dict(role))

    def delete(self, request, role_id):
        role = _role(request, role_id)
        role_service.remove_role(holder=request.user, role=role, reason=_body(request).get("reason"),
                                 password=request.data.get("password") or "", request=request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class RoleGrantView(APIView):
    permission_classes = [IsAuthenticatedAndUnlocked, ConsoleSurfaceOnly]

    def post(self, request, role_id):
        role = _role(request, role_id)
        d = _body(request)
        role_service.grant(holder=request.user, role=role, username=d.get("username"), reason=d.get("reason"),
                           password=d.get("password") or "", request=request, valid_until=_until(d.get("until")))
        return Response(role_service.role_dict(role), status=status.HTTP_201_CREATED)


class RoleRevokeView(APIView):
    permission_classes = [IsAuthenticatedAndUnlocked, ConsoleSurfaceOnly]

    def post(self, request, role_id, assignment_id):
        role = _role(request, role_id)
        a = RoleAssignment.objects.filter(id=assignment_id, role=role).select_related("account", "role").first()
        if a is None:
            raise PermissionDeniedError("Not found.")
        role_service.revoke(holder=request.user, assignment=a, reason=_body(request).get("reason"),
                            password=request.data.get("password") or "", request=request)
        return Response(role_service.role_dict(role))
