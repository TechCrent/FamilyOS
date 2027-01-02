"""Endpoints for asking a person to let a household live in their private home (home_asks.py)."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import ValidationPlatformError

from . import home_asks, services


class MyHomeAsksView(APIView):
    """Asks waiting for my answer, then the rest."""

    def get(self, request):
        return Response(home_asks.mine(account=request.user, page=request.query_params.get("page")))


class HomeAskView(APIView):
    def get(self, request, ask_id):
        return Response(home_asks.detail(account=request.user, ask_id=ask_id))


class HomeAskActionView(APIView):
    def post(self, request, ask_id, action):
        if action == "accept":
            home_asks.accept(account=request.user, ask_id=ask_id, property_id=request.data.get("property_id"),
                             component_id=request.data.get("component_id") or None)
        elif action == "decline":
            home_asks.decline(account=request.user, ask_id=ask_id, reason=request.data.get("reason") or "")
        elif action == "withdraw":
            home_asks.withdraw(account=request.user, ask_id=ask_id)
        else:
            raise ValidationPlatformError("Unknown action.")
        return Response(home_asks.detail(account=request.user, ask_id=ask_id))


class HouseholdHomeAsksView(APIView):
    def get(self, request, household_id):
        h, view, _ = services.get_household(account=request.user, household_id=household_id, family_group=resolve_family_group(request))
        return Response(home_asks.for_household(household=h, view=view, account=request.user, page=request.query_params.get("page")))

    def post(self, request, household_id):
        h, view, _ = services.get_household(account=request.user, household_id=household_id, family_group=resolve_family_group(request))
        made = home_asks.ask(account=request.user, household=h, view=view, username=request.data.get("username"),
                             basis=request.data.get("basis") or "", note=request.data.get("note") or "")
        return Response(home_asks.detail(account=request.user, ask_id=made.id), status=status.HTTP_201_CREATED)
