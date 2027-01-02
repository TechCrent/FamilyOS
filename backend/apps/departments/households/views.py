from django.utils.dateparse import parse_date, parse_datetime
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import Person, UserAccount

from . import home_asks, services
from .models import HouseholdMember


def _d(value, label):
    if value in (None, ""):
        return None
    parsed = parse_date(str(value))
    if parsed is None:
        raise ValidationPlatformError(f"{label} must be a date (YYYY-MM-DD).")
    return parsed


def _name(person):
    return person.preferred_name or person.legal_name


def _rule(r) -> dict:
    return {
        "id": str(r.id), "category": r.category, "title": r.title, "text": r.text, "status": services.effective_status(r),
        "effective_from": r.effective_from, "review_on": r.review_on, "expires_on": r.expires_on,
        "supersedes": str(r.supersedes_id) if r.supersedes_id else None, "author": r.author.username,
    }


def _property_name(prop, viewer) -> str:
    """Living there doesn't open a private property: its name is only for people who may see it."""
    from apps.departments.properties import services as ps
    from apps.departments.properties.privacy import is_private

    if is_private(prop) and (viewer is None or "basic" not in ps.actions_for(viewer, prop)):
        return "A private property"
    return prop.name


def _household(h, view: services.View, detail=False, viewer=None) -> dict:
    data = {
        "id": str(h.id), "name": h.name, "category": h.category, "location": h.location, "status": h.status,
        "my_view": view.level, "my_powers": sorted(view.powers) if view.level != "admin" else ["all"],
        "my_membership": (
            {"id": str(view.membership.id), "occupancy": view.membership.occupancy, "status": view.membership.status}
            if view.membership else None
        ),
    }
    if not detail:
        return data
    data["rules"] = [_rule(r) for r in services.visible_rules(household=h, view=view)]
    if view.level == "limited":
        return data  # staff and guests: nothing about other occupants (§24.2)
    data["description"] = h.description
    data["members"] = [
        {"id": str(m.id), "person_id": str(m.person_id), "name": _name(m.person), "occupancy": m.occupancy, "status": m.status,
         # Routines, shopping and meals are given to an occupant by username; offered as choices.
         "username": getattr(getattr(m.person, "account", None), "username", None),
         "starts_on": m.starts_on, "expected_end": m.expected_end, "ended_on": m.ended_on,
         "responsibilities": m.responsibilities if view.can("manage_membership") or m.person_id == (view.membership.person_id if view.membership else None) else ""}
        for m in h.members.select_related("person").exclude(status=HouseholdMember.Status.ARCHIVED)
    ]
    # The property's name, so the screen can show it. A private home shows only what its viewer may know.
    data["properties"] = [home_asks.property_entry(p, view, viewer) for p in h.properties.filter(ended_on__isnull=True).select_related("property", "component")]
    asks = home_asks.summary_for_household(h, view, viewer) if viewer is not None else None
    if asks is not None:
        data.update(asks)
    if view.can("manage_membership"):
        data["roles"] = [
            {"id": str(r.id), "username": r.account.username, "role": r.role, "title": r.title, "powers": r.powers,
             "expires_at": r.expires_at, "revoked_at": r.revoked_at}
            for r in h.roles.select_related("account")
        ]
    return data


def _admin_filters(rows, params):
    """The administrator view's filters. They only narrow."""
    from apps.platform.common.api.filters import flag, person_ids

    from .models import HouseholdMember, HouseholdRequest

    ids = [str(h.id) for h, _ in rows]
    people = person_ids(params)
    if people is not None:
        with_them = {str(x) for x in HouseholdMember.objects.filter(
            household_id__in=ids, person_id__in=people, status__in=list(HouseholdMember.CURRENT),
        ).values_list("household_id", flat=True)}
        rows = [(h, v) for h, v in rows if str(h.id) in with_them]
    if params.get("category"):
        wanted = set(params["category"].split(","))
        rows = [(h, v) for h, v in rows if h.category in wanted]
    if flag(params, "open_repairs"):
        open_ids = {str(x) for x in HouseholdRequest.objects.filter(
            household_id__in=ids, status__in=["reported", "acknowledged", "in_progress"],
        ).values_list("household_id", flat=True)}
        rows = [(h, v) for h, v in rows if str(h.id) in open_ids]
    return rows


class HouseholdListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        ctx = services.Ctx(request.user, family)
        return Response({
            "can_create": ctx.admin,
            "households": [_household(h, v) for h, v in _admin_filters(
                list(services.my_households(account=request.user, family_group=family)), request.query_params)],
        })

    def post(self, request):
        family = resolve_family_group(request)
        h = services.create_household(account=request.user, family_group=family, data=dict(request.data))
        return Response(_household(h, services.View(level="admin"), True, request.user), status=status.HTTP_201_CREATED)


class HouseholdDetailView(APIView):
    def get(self, request, household_id):
        h, view, _ = services.get_household(account=request.user, household_id=household_id, family_group=resolve_family_group(request))
        return Response(_household(h, view, True, request.user))

    def patch(self, request, household_id):
        h, view, _ = services.get_household(account=request.user, household_id=household_id, family_group=resolve_family_group(request))
        h = services.update_household(account=request.user, household=h, view=view, data=dict(request.data))
        return Response(_household(h, view, True, request.user))


class PropertyLinkView(APIView):
    def post(self, request, household_id):
        h, view, _ = services.get_household(account=request.user, household_id=household_id, family_group=resolve_family_group(request))
        services.link_property(account=request.user, household=h, view=view, property_id=request.data.get("property_id"),
                               basis=request.data.get("basis") or "", is_primary=bool(request.data.get("is_primary")),
                               starts_on=_d(request.data.get("starts_on"), "starts_on"))
        return Response(_household(h, view, True, request.user), status=status.HTTP_201_CREATED)


class PropertyMovedOutView(APIView):
    def post(self, request, household_id, link_id):
        from .models import HouseholdProperty

        h, view, _ = services.get_household(account=request.user, household_id=household_id, family_group=resolve_family_group(request))
        link = HouseholdProperty.objects.filter(id=link_id, household=h).first()
        if link is None:
            raise ValidationPlatformError("Property link not found.")
        services.end_property_link(account=request.user, household=h, link=link, view=view, ended_on=_d(request.data.get("ended_on"), "ended_on"))
        return Response(_household(h, view, True, request.user))


class MemberView(APIView):
    def post(self, request, household_id):
        h, view, _ = services.get_household(account=request.user, household_id=household_id, family_group=resolve_family_group(request))
        person = Person.objects.filter(id=request.data.get("person_id")).first()
        if person is None:
            raise ValidationPlatformError("Person not found.")
        m = services.add_member(
            account=request.user, household=h, view=view, person=person, occupancy=request.data.get("occupancy") or "",
            status=request.data.get("status") or "active", starts_on=_d(request.data.get("starts_on"), "starts_on"),
            expected_end=_d(request.data.get("expected_end"), "expected_end"), responsibilities=request.data.get("responsibilities") or "",
        )
        return Response({"id": str(m.id), "status": m.status, "occupancy": m.occupancy}, status=status.HTTP_201_CREATED)


class MemberStatusView(APIView):
    def post(self, request, household_id, member_id):
        h, view, _ = services.get_household(account=request.user, household_id=household_id, family_group=resolve_family_group(request))
        member = h.members.filter(id=member_id).first()
        if member is None or (view.level == "limited" and member.person_id != request.user.person_id):
            raise PermissionDeniedError("Not found.")
        m = services.change_member_status(account=request.user, household=h, view=view, member=member,
                                          status=request.data.get("status") or "", reason=request.data.get("reason") or "")
        return Response({"id": str(m.id), "status": m.status})


class RoleView(APIView):
    def post(self, request, household_id):
        h, view, _ = services.get_household(account=request.user, household_id=household_id, family_group=resolve_family_group(request))
        grantee = UserAccount.objects.filter(username=(request.data.get("username") or "").strip()).first()
        if grantee is None:
            raise ValidationPlatformError("No such user.")
        expires = request.data.get("expires_at")
        role = services.grant_role(
            account=request.user, household=h, view=view, grantee=grantee, role=request.data.get("role") or "",
            powers=request.data.get("powers") or [], title=request.data.get("title") or "", purpose=request.data.get("purpose") or "",
            expires_at=parse_datetime(expires) if expires else None,
        )
        return Response({"id": str(role.id), "role": role.role, "powers": role.powers}, status=status.HTTP_201_CREATED)


class RoleRevokeView(APIView):
    def post(self, request, household_id, role_id):
        h, view, _ = services.get_household(account=request.user, household_id=household_id, family_group=resolve_family_group(request))
        role = h.roles.filter(id=role_id).select_related("account").first()
        if role is None:
            raise PermissionDeniedError("Not found.")
        services.revoke_role(account=request.user, household=h, view=view, role=role, reason=request.data.get("reason") or "")
        return Response(status=status.HTTP_204_NO_CONTENT)


class RuleView(APIView):
    def post(self, request, household_id):
        h, view, _ = services.get_household(account=request.user, household_id=household_id, family_group=resolve_family_group(request))
        supersedes = h.rules.filter(id=request.data["supersedes"]).first() if request.data.get("supersedes") else None
        rule = services.draft_rule(
            account=request.user, household=h, view=view, category=request.data.get("category") or "",
            title=request.data.get("title") or "", text=request.data.get("text") or "", supersedes=supersedes,
            effective_from=_d(request.data.get("effective_from"), "effective_from"), review_on=_d(request.data.get("review_on"), "review_on"),
            expires_on=_d(request.data.get("expires_on"), "expires_on"),
        )
        return Response(_rule(rule), status=status.HTTP_201_CREATED)


class RuleActionView(APIView):
    def post(self, request, household_id, rule_id):
        h, view, _ = services.get_household(account=request.user, household_id=household_id, family_group=resolve_family_group(request))
        rule = h.rules.filter(id=rule_id).first()
        if rule is None:
            raise PermissionDeniedError("Not found.")
        action = request.data.get("action")
        if action == "publish":
            rule = services.publish_rule(account=request.user, household=h, view=view, rule=rule)
        elif action == "archive":
            rule = services.archive_rule(account=request.user, household=h, view=view, rule=rule, reason=request.data.get("reason") or "")
        else:
            raise ValidationPlatformError("action must be publish or archive.")
        return Response(_rule(rule))


class HistoryView(APIView):
    def get(self, request, household_id):
        h, view, _ = services.get_household(account=request.user, household_id=household_id, family_group=resolve_family_group(request))
        if not (view.level == "admin" or view.powers):
            raise PermissionDeniedError("Household history is for its representatives.")
        return Response([{"action": e.action, "actor": e.actor.username if e.actor_id else None, "detail": e.detail, "at": e.created_at}
                         for e in h.events.select_related("actor")])
