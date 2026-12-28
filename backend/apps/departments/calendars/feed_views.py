"""Calendar links: the person's own list (signed in) and the public address other apps fetch (no sign-in)."""

from __future__ import annotations

import hashlib

from django.http import HttpResponse
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.authn.policy import step_up_seconds
from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import StepUpRequiredError

from . import feed_build, feeds


def _step_up(request, what: str) -> None:
    """Making or renewing a link hands your calendar to another company's app, so it asks for the password again."""
    session = getattr(request, "auth_session", None)
    if session is None or not session.has_recent_step_up(step_up_seconds()):
        raise StepUpRequiredError(f"Enter your password and authenticator code to {what}.", details={"valid_for_seconds": step_up_seconds()})


def _data(request) -> dict:
    return request.data if isinstance(request.data, dict) else {}


def _with_address(request, feed, secret: str) -> dict:
    from django.conf import settings

    base = (getattr(settings, "CIRCLE_INVITE_BASE_URL", "") or request.build_absolute_uri("/")).rstrip("/")
    https = f"{base}/api/v1/calendar/feed/{secret}.ics"
    return {**feeds.feed_dict(feed), "url": https, "webcal_url": "webcal://" + https.split("://", 1)[1]}


class FeedListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        return Response([feeds.feed_dict(f) for f in feeds.my_feeds(account=request.user, family_group=family)])

    def post(self, request):
        family = resolve_family_group(request)
        _step_up(request, "make a calendar link")
        feed, secret = feeds.create_feed(account=request.user, family_group=family, data=_data(request))
        return Response(_with_address(request, feed, secret), status=201)


class FeedDetailView(APIView):
    def patch(self, request, feed_id):
        family = resolve_family_group(request)
        feed = feeds.get_mine(account=request.user, family_group=family, feed_id=feed_id)
        feed = feeds.rename_feed(account=request.user, feed=feed, name=_data(request).get("name"))
        return Response(feeds.feed_dict(feed))

    def delete(self, request, feed_id):
        family = resolve_family_group(request)
        feeds.stop_feed(account=request.user, feed=feeds.get_mine(account=request.user, family_group=family, feed_id=feed_id))
        return Response(status=204)


class FeedRenewView(APIView):
    def post(self, request, feed_id):
        family = resolve_family_group(request)
        feed = feeds.get_mine(account=request.user, family_group=family, feed_id=feed_id)
        _step_up(request, "make a new calendar link")
        secret = feeds.renew_feed(account=request.user, feed=feed)
        return Response(_with_address(request, feed, secret))


def _plain(status: int, body: str, retry: int = 0) -> HttpResponse:
    response = HttpResponse(body, status=status, content_type="text/plain; charset=utf-8")
    _private(response)
    if retry:
        response["Retry-After"] = str(retry)
    return response


def _private(response: HttpResponse) -> HttpResponse:
    response["Cache-Control"] = "no-store"
    response["X-Robots-Tag"] = "noindex, nofollow"
    response["Referrer-Policy"] = "no-referrer"
    response["X-Content-Type-Options"] = "nosniff"
    return response


class FeedFileView(APIView):
    """The address other apps fetch. The secret is in the path, so every answer for a wrong, stopped or unknown one is
    the same short "not found", and the path is scrubbed from the logs (ops/logging.py)."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, secret):
        if feeds.too_many_misses(request):
            return _plain(429, "Too many tries.", retry=900)
        feed = feeds.open_feed(secret)
        if feed is None:
            feeds.note_miss(request)
            return _plain(404, "Not found.")
        if feeds.over_limit(feed):
            return _plain(429, "Too many requests.", retry=3600)
        feeds.touch(feed)
        body = feed_build.build_feed(feed)
        etag = '"' + hashlib.sha256(body.encode()).hexdigest()[:32] + '"'
        if request.headers.get("If-None-Match") == etag:
            response = HttpResponse(status=304)
        else:
            response = HttpResponse(body, content_type="text/calendar; charset=utf-8")
            response["Content-Disposition"] = 'inline; filename="calendar.ics"'
        response["ETag"] = etag
        return _private(response)
