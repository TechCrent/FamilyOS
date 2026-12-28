"""The optional Google Calendar link: status, connecting, choices, sync now, disconnecting, and Google's return address."""

from __future__ import annotations

from django.core.cache import cache
from django.http import HttpResponse
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import (
    PermissionDeniedError,
    ValidationPlatformError,
)
from apps.platform.common.net import client_ip

from . import google_api as api
from . import google_connect as connect
from . import google_sync as sync
from .feed_views import _data, _private, _step_up
from .tasks import sync_google_link_task

CALLBACKS_PER_QUARTER_HOUR = 60
PAGE = ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        "<title>Google Calendar</title><style>body{font-family:system-ui,sans-serif;display:grid;place-items:center;min-height:100vh;"
        "margin:0;background:#f7f7f7;color:#141414}main{max-width:22rem;padding:2rem;text-align:center}h1{font-size:1.25rem}"
        "@media(prefers-color-scheme:dark){body{background:#0a0a0a;color:#f4f4f4}}</style></head><body><main>"
        "<h1>You can go back to the app now</h1><p>Close this page and carry on there.</p></main></body></html>")


def _family(request):
    return resolve_family_group(request)


class GoogleStatusView(APIView):
    def get(self, request):
        return Response(connect.status(request.user, _family(request)))

    def patch(self, request):
        family = _family(request)
        data = _data(request)
        if "default_calendar" not in data:
            raise ValidationPlatformError("Choose a calendar.")
        connect.set_default_calendar(account=request.user, family_group=family, calendar_id=data["default_calendar"])
        return Response(connect.status(request.user, family))

    def delete(self, request):
        family = _family(request)
        flag = request.query_params.get("remove_calendar") or _data(request).get("remove_calendar")
        connect.disconnect(account=request.user, family_group=family, remove_calendar=str(flag).lower() in {"1", "true", "yes"})
        return Response(connect.status(request.user, family))


class GoogleStartView(APIView):
    def post(self, request):
        family = _family(request)
        if not api.configured():
            raise PermissionDeniedError(connect.NOT_AVAILABLE)
        _step_up(request, "connect Google Calendar")
        started = connect.start(account=request.user, family_group=family, session=request.auth_session, request=request)
        return Response(started)


class GoogleClaimView(APIView):
    def post(self, request):
        family = _family(request)
        link = connect.claim(account=request.user, family_group=family, session=getattr(request, "auth_session", None),
                             claim=str(_data(request).get("claim") or ""))
        sync_google_link_task.delay(str(link.id))
        return Response(connect.status(request.user, family))


class GoogleSyncView(APIView):
    def post(self, request):
        family = _family(request)
        link = connect.get_link(request.user, family)
        if not api.configured() or link is None or link.status != link.Status.ACTIVE:
            raise ValidationPlatformError("Google Calendar is not connected.")
        if sync.request_now(link):
            sync_google_link_task.delay(str(link.id))
        return Response(connect.status(request.user, family))


class GoogleCallbackView(APIView):
    """Where Google sends the browser. No sign-in: it only parks the result; the app must claim it (google_connect.py).
    The page is the same for every outcome and echoes nothing."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        key = f"gcal-cb-{client_ip(request) or 'unknown'}"
        cache.add(key, 0, timeout=900)
        try:
            count = cache.incr(key)
        except ValueError:
            count = 1
            cache.set(key, 1, timeout=900)
        if api.configured() and count <= CALLBACKS_PER_QUARTER_HOUR:
            connect.finish_callback(state=request.query_params.get("state", "")[:200], code=request.query_params.get("code", "")[:2000])
        response = _private(HttpResponse(PAGE, content_type="text/html; charset=utf-8"))
        response["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"
        return response
