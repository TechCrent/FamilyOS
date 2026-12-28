"""New versions of the phone apps.

GET  /apps/update/?code=N&abi=K    a signed-in phone app: {"update": {...} | null} for that app and kind of phone
                                   (no abi: the 64-bit file, as builds before 0.57.0 ask)
GET  /apps/update/file/?abi=K      the same app's newest file for that kind; carries on after a dropped download
GET  /apps/builds/                 console: what is out for each app and kind of phone, and what waits
POST /apps/builds/link/            console: a link to send to phones -> {url, ends_at}
POST /apps/familyai-link/          the family app: a link for FamilyAI alone -> {url, ends_at}
GET  /get/<token>                  anyone with that link: a page with the family app and FamilyAI
GET  /get/<token>/familyai/page/  anyone with a FamilyAI link: a page with FamilyAI only
GET  /apps/get/<token>/<app>/?abi=K  the file itself
POST /apps/builds/upload/          console, password and code: {app, abi, size} -> {upload}
POST /apps/builds/upload/<id>/     console: one piece of the file (offset, piece) -> {received}
POST /apps/builds/upload/<id>/publish/   console, password and code: {notes}
"""

from __future__ import annotations

from django.conf import settings
from django.http import HttpResponse
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.audit.services import record_audit
from apps.platform.authn.permissions import IsAuthenticatedAndUnlocked
from apps.platform.authn.policy import require_console_step_up
from apps.platform.common.exceptions import ValidationPlatformError
from apps.platform.notifications.brand import preview_head
from apps.surfaces.permissions import ConsoleSurfaceOnly

from . import app_file, links, services
from .models import AppBuild


def _app_of(request) -> str | None:
    return services.BY_SURFACE.get(getattr(getattr(request, "auth_session", None), "surface", ""))


class PhoneAppOnly(BasePermission):
    message = "The phone apps only."

    def has_permission(self, request, view):
        return _app_of(request) is not None


class UpdateView(APIView):
    permission_classes = [IsAuthenticatedAndUnlocked, PhoneAppOnly]

    def get(self, request):
        code = request.query_params.get("code", "")
        if not (code.isascii() and code.isdigit() and len(code) <= 9):
            raise ValidationPlatformError("Say which version is on the phone.")
        response = Response({"update": services.newer_than(_app_of(request), int(code), request.query_params.get("abi"))})
        response["Cache-Control"] = "no-store"
        return response


class UpdateFileView(APIView):
    permission_classes = [IsAuthenticatedAndUnlocked, PhoneAppOnly]

    def get(self, request):
        app = _app_of(request)
        abi = services.phone_abi(request.query_params.get("abi"))
        build = services.current(app, abi) if abi else None
        if build is None:
            raise NotFound("There's no update to download.")
        return app_file.serve(request, str(services.path_of(build)), services.APPS[app].download_name)


class _ConsoleView(APIView):
    permission_classes = [IsAuthenticatedAndUnlocked, ConsoleSurfaceOnly]

    @staticmethod
    def body(request) -> dict:
        return request.data if isinstance(request.data, dict) else {}


class BuildsView(_ConsoleView):
    def get(self, request):
        return Response([services.status(a.value) for a in AppBuild.App])


class RoomView(_ConsoleView):
    def get(self, request):
        return Response(services.room())


class LinkView(_ConsoleView):
    def post(self, request):
        # The same address other phones reach the server at as in Circle's invites.
        base = (getattr(settings, "CIRCLE_INVITE_BASE_URL", "") or request.build_absolute_uri("/")).rstrip("/")
        record_audit(department="D20", action="app_build.link_made", actor=request.user, object_type="AppBuild", object_id="",
                     summary="Made a download link for the phone apps")
        return Response({"url": f"{base}/get/{links.make()}", "ends_at": timezone.now() + links.LASTS}, status=201)


class FamilyAiLinkView(APIView):
    """A link for FamilyAI alone, made for whoever is signed in to the family app. Same address and lifetime as the others."""
    permission_classes = [IsAuthenticatedAndUnlocked]

    def post(self, request):
        if _app_of(request) != AppBuild.App.FAMILY.value:
            raise PermissionDenied("The family app only.")
        if services.current(links.AI) is None:
            raise NotFound("FamilyAI isn't available to download yet.")
        base = (getattr(settings, "CIRCLE_INVITE_BASE_URL", "") or request.build_absolute_uri("/")).rstrip("/")
        record_audit(department="D20", action="app_build.link_made", actor=request.user, object_type="AppBuild", object_id="",
                     summary="Made a download link for FamilyAI")
        return Response({"url": f"{base}/get/{links.make_ai()}/familyai/page/", "ends_at": timezone.now() + links.LASTS}, status=201)


class _Public(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []


def _page(html: str, status: int = 200) -> HttpResponse:
    response = HttpResponse(html, status=status)
    response["Cache-Control"] = "no-store"
    response["Referrer-Policy"] = "no-referrer"
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response


class GetAppsView(_Public):
    def get(self, request, token):
        head = preview_head(request, "apps")  # fixed words and our logo; opening the page never uses the link up
        return _page(links.page(token, head)) if links.works(token) else _page(links.ended(head), 404)


class GetFamilyAiView(_Public):
    def get(self, request, token):
        head = preview_head(request, "familyai-app")  # no word of the family app
        return _page(links.ai_page(token, head)) if links.works_ai(token) else _page(links.ended(head), 404)


class GetAppFileView(_Public):
    def get(self, request, token, app):
        abi = services.phone_abi(request.query_params.get("abi"))
        build = services.current(app, abi) if abi and links.allows(token, app) else None
        if build is None:
            return _page(links.ended(), 404)
        return app_file.serve(request, str(services.path_of(build)), services.APPS[app].download_name)


class UploadStartView(_ConsoleView):
    def post(self, request):
        require_console_step_up(request, "publish an app update")
        data = self.body(request)
        return Response({"upload": services.start_upload(app=data.get("app"), abi=data.get("abi"), size=data.get("size")),
                         "piece": services.MAX_PIECE}, status=201)


class UploadPieceView(_ConsoleView):
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, upload_id):
        offset = str(request.data.get("offset", ""))
        if not (offset.isascii() and offset.isdigit() and len(offset) <= 10):
            raise ValidationPlatformError("Start the upload again.")
        return Response({"received": services.add_piece(upload_id=upload_id, offset=int(offset), piece=request.FILES.get("piece"))})


class PublishView(_ConsoleView):
    def post(self, request, upload_id):
        require_console_step_up(request, "publish an app update")
        build = services.publish(actor=request.user, upload_id=upload_id, notes=self.body(request).get("notes") or "")
        return Response({**services.describe(build), "out": build.live, **services.status(build.app)}, status=201)
