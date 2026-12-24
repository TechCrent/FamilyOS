"""Emergency shutdown endpoints (ops/pause.py, pause_access.py). The contract:

GET  /ops/paused/             public: {"paused": bool}, nothing else
GET  /ops/shutdown/           console manager: {"paused", "last"}
POST /ops/shutdown/           console manager: password, code, word "SHUT DOWN", reason, sign_out_everyone
POST /ops/shutdown/lift/      no session: username, password, code, word "TURN ON"
"""

from __future__ import annotations

from rest_framework.permissions import AllowAny, BasePermission
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from apps.platform.authn.permissions import IsAuthenticatedAndUnlocked
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.net import client_ip

from . import pause, pause_access


class IsConsoleManager(BasePermission):
    message = "The console office only."

    def has_permission(self, request, view):
        return pause_access.is_console_manager(request)


class PausedView(APIView):
    """Public, so a phone or the console can ask whether to carry on. It says only yes or no."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        response = Response({"paused": pause.is_paused()})
        response["Cache-Control"] = "no-store"
        return response


class ShutdownThrottle(UserRateThrottle):
    scope = "service_shutdown"
    rate = "10/min"


class ShutdownView(APIView):
    permission_classes = [IsAuthenticatedAndUnlocked, IsConsoleManager]
    throttle_classes = [ShutdownThrottle]

    def get(self, request):
        return Response({"paused": pause.is_paused(), "last": pause.describe_last()})

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        reason = data.get("reason")
        sign_out = data.get("sign_out_everyone", False)
        if not isinstance(reason, str) or not reason.strip():
            raise ValidationPlatformError("Say why, in a few words.")
        if len(reason.strip()) > pause.MAX_REASON:
            raise ValidationPlatformError(f"Keep the reason under {pause.MAX_REASON} characters.")
        if not isinstance(sign_out, bool):
            raise ValidationPlatformError("Choose whether to sign everyone out.")
        pause_access.verify_for_shutdown(request, password=data.get("password"), code=data.get("code"),
                                         word=data.get("word"))
        pause.start(account=request.user, reason=reason, sign_out_everyone=sign_out)
        return Response({"paused": True})


class _LiftThrottle(SimpleRateThrottle):
    """By real address (the proxy-aware one the rest of the project uses), not a header anyone can send."""

    def get_cache_key(self, request, view):
        return f"throttle_{self.scope}_{client_ip(request) or 'unknown'}"


class LiftPerMinute(_LiftThrottle):
    scope = "service_lift_minute"
    rate = "5/min"


class LiftPerHour(_LiftThrottle):
    scope = "service_lift_hour"
    rate = "20/hour"


class LiftView(APIView):
    """Works with no session: the office may have been signed out by the shutdown. It never creates one."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [LiftPerMinute, LiftPerHour]

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        account = pause_access.verify_for_lift(request, username=data.get("username"), password=data.get("password"),
                                               code=data.get("code"), word=data.get("word"))
        pause.end(account=account, how="lift")
        return Response({"paused": False})
