"""The console's Circle mode, console only, and a Circle
person's own profile in Family Circle. The family app
never reaches these."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.authn import device_names
from apps.platform.authn.permissions import IsAuthenticatedAndUnlocked
from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import UserAccount
from apps.platform.updates import app_file
from apps.platform.updates import services as updates
from apps.surfaces.permissions import ConsoleSurfaceOnly, OutsiderSurfaceOnly

from . import services
from .models import CircleMemberType, CircleRequest

CONSOLE = [IsAuthenticatedAndUnlocked, ConsoleSurfaceOnly]
CIRCLE_APP = [IsAuthenticatedAndUnlocked, OutsiderSurfaceOnly]


def _list(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value if v]
    return [v.strip() for v in str(value).split(",") if v.strip()]


def _type_dict(t, counts=None):
    return {"id": str(t.id), "name": t.name, "description": t.description, "retired": t.retired_at is not None,
            "people": (counts or {}).get(t.id, 0)}


def _person_dict(account, detail=False):
    person = account.person
    profile = getattr(account, "circle_profile", None) if hasattr(account, "circle_profile") else None
    out = {
        "account_id": str(account.id), "username": account.username, "person_id": str(account.person_id) if account.person_id else None,
        "name": (person.preferred_name or person.legal_name) if person else account.username,
        "types": [_type_dict(t) for t in profile.types.all()] if profile else [],
        "connected_through": [{"id": str(p.id), "name": str(p)} for p in profile.connected_through.all()] if profile else [],
        "phone": profile.phone if profile else "", "email": profile.email if profile else "",
        "needs_details": profile is None or not profile.connected_through.exists(),
        "active": account.is_active, "last_sign_in": account.last_login,
        "has_photo": bool(profile and profile.photo_id),
        "messages": bool(profile and profile.messages_enabled),
    }
    if detail:
        out.update({"notes": profile.notes if profile else "", "shared": services.shared_with(account),
                    "invited_by": profile.invited_by.username if profile and profile.invited_by_id else None,
                    "since": profile.created_at if profile else account.date_joined if hasattr(account, "date_joined") else None,
                    "changes": services.changes_of(profile) if profile else []})
    return out


def _account(family, account_id):
    a = services.circle_accounts(family).filter(id=account_id).first()
    if a is None:
        raise PermissionDeniedError("Not found.")
    return a


class CircleHomeView(APIView):
    permission_classes = CONSOLE

    def get(self, request):
        family = resolve_family_group(request)
        services.require_console(request.user, family)
        people = services.directory(actor=request.user, family_group=family)
        from apps.platform.authn.models import RegisteredDevice

        return Response({
            "people": len(people),
            "needs_details": sum(1 for a in people if _person_dict(a)["needs_details"]),
            "never_signed_in": sum(1 for a in people if not a.last_login),
            "devices_waiting": RegisteredDevice.objects.filter(account__in=people, status=RegisteredDevice.Status.PENDING).count(),
            "shared": sum(len(services.shared_with(a)) for a in people),
            "requests_waiting": CircleRequest.objects.filter(family_group=family, status=CircleRequest.Status.WAITING).count(),
        })


class CircleDirectoryView(APIView):
    permission_classes = CONSOLE

    def get(self, request):
        family = resolve_family_group(request)
        q = request.query_params
        rows = services.directory(actor=request.user, family_group=family, type_id=q.get("type") or None,
                                  connected_id=q.get("connected") or None, q=q.get("q") or "")
        return Response([_person_dict(a) for a in rows])


class CirclePersonView(APIView):
    permission_classes = CONSOLE

    def get(self, request, account_id):
        family = resolve_family_group(request)
        services.require_console(request.user, family)
        return Response(_person_dict(_account(family, account_id), detail=True))

    def put(self, request, account_id):
        family = resolve_family_group(request)
        account = _account(family, account_id)
        d = request.data
        services.save_profile(actor=request.user, family_group=family, account=account, type_ids=_list(d.get("types")),
                              connected_ids=_list(d.get("connected_through")), phone=d.get("phone") or "", email=d.get("email") or "",
                              notes=d.get("notes") or "")
        account.refresh_from_db()
        return Response(_person_dict(account, detail=True))


class CircleInviteView(APIView):
    permission_classes = CONSOLE

    def post(self, request):
        from apps.platform.authn.policy import require_console_step_up

        from apps.platform.authn.services import email_handoff

        require_console_step_up(request, "create a Family Circle account")
        family = resolve_family_group(request)
        d = request.data
        account, handoff = services.invite(actor=request.user, family_group=family, username=d.get("username") or "",
                                           legal_name=d.get("legal_name") or "", date_of_birth=d.get("date_of_birth") or None,
                                           type_ids=_list(d.get("types")), connected_ids=_list(d.get("connected_through")),
                                           phone=d.get("phone") or "", email=d.get("email") or "", notes=d.get("notes") or "")
        email = (d.get("email") or "").strip()
        emailed = {"emailed": email_handoff(account=account, address=email, handoff=handoff)} if email else {}
        return Response({**_person_dict(account), "handoff_code": handoff, **emailed}, status=status.HTTP_201_CREATED)


class CircleTypesView(APIView):
    permission_classes = CONSOLE

    def get(self, request):
        from django.db.models import Count

        family = resolve_family_group(request)
        services.require_console(request.user, family)
        types = services.member_types(family)
        counts = dict(CircleMemberType.objects.filter(family_group=family).annotate(n=Count("people")).values_list("id", "n"))
        return Response([_type_dict(t, counts) for t in types])

    def post(self, request):
        family = resolve_family_group(request)
        t = services.add_type(actor=request.user, family_group=family, name=request.data.get("name") or "",
                              description=request.data.get("description") or "")
        return Response(_type_dict(t), status=status.HTTP_201_CREATED)


class CircleTypeView(APIView):
    permission_classes = CONSOLE

    def patch(self, request, type_id):
        family = resolve_family_group(request)
        t = CircleMemberType.objects.filter(id=type_id, family_group=family).first()
        if t is None:
            raise PermissionDeniedError("Not found.")
        d = request.data
        t = services.change_type(actor=request.user, family_group=family, member_type=t, name=d.get("name"),
                                 description=d.get("description"), retired=d.get("retired") if "retired" in d else None)
        return Response(_type_dict(t))


class CircleSharedView(APIView):
    """Everything shared with any Circle person, by kind."""

    permission_classes = CONSOLE

    def get(self, request):
        family = resolve_family_group(request)
        out = []
        for a in services.directory(actor=request.user, family_group=family):
            person = _person_dict(a)
            for row in services.shared_with(a):
                out.append({**row, "person": {"account_id": person["account_id"], "name": person["name"]}})
        return Response(out)


class CircleShareView(APIView):
    permission_classes = CONSOLE

    def delete(self, request, kind, share_id):
        family = resolve_family_group(request)
        reason = (request.query_params.get("reason") or "").strip()
        if not reason:
            raise ValidationPlatformError("Say why, so it's clear later.")
        services.take_back(actor=request.user, family_group=family, kind=kind, share_id=share_id, reason=reason)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CircleCardView(APIView):
    """A Circle person's basic details, for family members who see something they took part in. Here
    for the console and future use (fund records, chats); others reach it through those records."""

    permission_classes = CONSOLE

    def get(self, request, account_id):
        family = resolve_family_group(request)
        services.require_console(request.user, family)
        a = UserAccount.objects.filter(id=account_id, realm="outside").select_related("person").first()
        if a is None:
            raise PermissionDeniedError("Not found.")
        return Response(services.circle_person_card(a))


def _photo_response(profile):
    from django.http import FileResponse

    if profile is None or profile.photo_id is None:
        raise PermissionDeniedError("No photo.")
    asset = profile.photo
    response = FileResponse(asset.file.open("rb"), content_type=asset.content_type or "image/jpeg")
    response["Cache-Control"] = "private, max-age=300"
    return response


class CirclePersonPhotoView(APIView):
    """The console sees a Circle person's photo."""

    permission_classes = CONSOLE

    def get(self, request, account_id):
        family = resolve_family_group(request)
        services.require_console(request.user, family)
        return _photo_response(services._profile_of(_account(family, account_id)))


# --- Family Circle: the person's own profile ------------------------------------------------


class CircleMeView(APIView):
    permission_classes = CIRCLE_APP

    def get(self, request):
        return Response(services.my_profile_dict(request.user))

    def patch(self, request):
        d = request.data
        services.update_own_contact(account=request.user, phone=d.get("phone") if "phone" in d else None,
                                    email=d.get("email") if "email" in d else None)
        return Response(services.my_profile_dict(request.user))


class CircleMePhotoView(APIView):
    permission_classes = CIRCLE_APP

    def get(self, request):
        return _photo_response(services.own_profile(request.user))

    def post(self, request):
        services.set_own_photo(account=request.user, upload=request.FILES.get("photo"))
        return Response(services.my_profile_dict(request.user), status=status.HTTP_201_CREATED)

    def delete(self, request):
        services.remove_own_photo(account=request.user)
        return Response(services.my_profile_dict(request.user))


class CircleBusinessesView(APIView):
    """Approved family businesses, for "Add to a business" on a Circle person."""

    permission_classes = CONSOLE

    def get(self, request):
        return Response(services.businesses_to_share(actor=request.user, family_group=resolve_family_group(request)))


class CircleShareBusinessView(APIView):
    permission_classes = CONSOLE

    def post(self, request, account_id):
        family = resolve_family_group(request)
        account = _account(family, account_id)
        d = request.data
        services.share_business(actor=request.user, family_group=family, account=account, business_id=d.get("business_id"),
                                role=d.get("role") or "", modules=_list(d.get("modules")), expires_on=d.get("expires_on") or None,
                                profession=d.get("profession") or "", organisation=d.get("organisation") or "",
                                purpose=d.get("purpose") or "", can_edit=bool(d.get("can_edit")))
        return Response(_person_dict(account, detail=True), status=status.HTTP_201_CREATED)


class CircleFundsView(APIView):
    """Family and purpose funds, for "Give fund access" on a Circle person."""

    permission_classes = CONSOLE

    def get(self, request):
        return Response(services.funds_to_share(actor=request.user, family_group=resolve_family_group(request)))


class CircleShareFundView(APIView):
    permission_classes = CONSOLE

    def post(self, request, account_id):
        family = resolve_family_group(request)
        account = _account(family, account_id)
        d = request.data
        services.share_fund(actor=request.user, family_group=family, account=account, entity_id=d.get("entity_id"),
                            level=d.get("level") or "", reason=d.get("reason") or "", expires_on=d.get("expires_on") or None)
        return Response(_person_dict(account, detail=True), status=status.HTTP_201_CREATED)


class CircleMessagesView(APIView):
    """The console turns Messages on or off for a Circle person, with a reason (circle plan §6a)."""

    permission_classes = CONSOLE

    def post(self, request, account_id):
        family = resolve_family_group(request)
        account = _account(family, account_id)
        services.set_messages(actor=request.user, family_group=family, account=account, enabled=bool(request.data.get("enabled")),
                              reason=request.data.get("reason") or "")
        return Response(_person_dict(account, detail=True))


class CircleMeContactsView(APIView):
    """Who a Circle person can message: the family members they're connected through, while messages are on."""

    permission_classes = CIRCLE_APP

    def get(self, request):
        profile = services.own_profile(request.user)
        if not profile.messages_enabled:
            raise PermissionDeniedError("Messages aren't available.")
        return Response([{"username": a.username, "name": (a.person.preferred_name or a.person.legal_name) if a.person else a.username}
                         for a in services.connected_accounts(request.user, profile.family_group)])


# --- Circle management in the family app -------------------------

from django.conf import settings as _settings  # noqa: E402
from django.http import HttpResponse  # noqa: E402
from django.utils.html import escape  # noqa: E402
from rest_framework.permissions import AllowAny  # noqa: E402

from apps.surfaces.permissions import FamilySurfaceOnly  # noqa: E402

from . import requests as circle_requests  # noqa: E402

FAMILY_APP = [IsAuthenticatedAndUnlocked, FamilySurfaceOnly]


def _invite_link(request, code: str) -> str:
    """Where the QR points: the family's own server's download page. CIRCLE_INVITE_BASE_URL is the address other
    phones reach the server at (e.g. http://192.168.1.20:8000); without it, the address this request came in on."""
    from urllib.parse import quote

    base = (getattr(_settings, "CIRCLE_INVITE_BASE_URL", "") or request.build_absolute_uri("/")).rstrip("/")
    return f"{base}/api/v1/circle/get/?code={quote(code)}"


class MyCircleView(APIView):
    permission_classes = FAMILY_APP

    def get(self, request):
        return Response(circle_requests.my_circle(actor=request.user, family_group=resolve_family_group(request)))


class MyCirclePersonView(APIView):
    permission_classes = FAMILY_APP

    def get(self, request, account_id):
        return Response(circle_requests.person_for_member(actor=request.user, family_group=resolve_family_group(request),
                                                          account_id=account_id))


class MyCircleRemovalView(APIView):
    permission_classes = FAMILY_APP

    def post(self, request, account_id):
        r = circle_requests.ask_removal(actor=request.user, family_group=resolve_family_group(request), account_id=account_id,
                                        reason=request.data.get("reason") or "")
        return Response({"id": str(r.id), "status": r.status}, status=status.HTTP_201_CREATED)


class MyCircleInviteView(APIView):
    permission_classes = FAMILY_APP

    def post(self, request):
        d = request.data
        r, code = circle_requests.ask_invite(actor=request.user, family_group=resolve_family_group(request),
                                             legal_name=d.get("legal_name") or "", phone=d.get("phone") or "",
                                             date_of_birth=d.get("date_of_birth") or None, type_ids=_list(d.get("types")),
                                             note=d.get("note") or "")
        return Response({"id": str(r.id), "status": r.status, "link": _invite_link(request, code)}, status=status.HTTP_201_CREATED)


class MyCircleInviteCodeView(APIView):
    permission_classes = FAMILY_APP

    def post(self, request, request_id):
        code = circle_requests.new_code(actor=request.user, family_group=resolve_family_group(request), request_id=request_id)
        return Response({"link": _invite_link(request, code)})


class MyCircleWithdrawView(APIView):
    permission_classes = FAMILY_APP

    def post(self, request, request_id):
        r = circle_requests.withdraw(actor=request.user, family_group=resolve_family_group(request), request_id=request_id)
        return Response({"id": str(r.id), "status": r.status})


class CircleRequestsView(APIView):
    permission_classes = CONSOLE

    def get(self, request):
        return Response(circle_requests.waiting_for_console(actor=request.user, family_group=resolve_family_group(request)))


class CircleRequestDecideView(APIView):
    permission_classes = CONSOLE

    def post(self, request, request_id):
        from apps.platform.authn.policy import require_console_step_up

        d = request.data
        approve = bool(d.get("approve"))
        if approve:
            require_console_step_up(request, "decide a Circle request")
        r = circle_requests.decide(actor=request.user, family_group=resolve_family_group(request), request_id=request_id,
                                   approve=approve, username=d.get("username") or "", date_of_birth=d.get("date_of_birth") or None,
                                   type_ids=_list(d.get("types")) if d.get("types") is not None else None, note=d.get("note") or "")
        return Response({"id": str(r.id), "status": r.status})


class CircleJoinView(APIView):
    """The invited phone, before it has an account."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        d = request.data
        return Response(circle_requests.open_invite(code=d.get("code") or "", device_fingerprint=d.get("device_fingerprint") or "",
                                                    device_label=device_names.from_request(request) or d.get("device_label") or ""))


class CircleGetAppView(APIView):
    """The page the QR opens: download the Circle app, then open it with the invite."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        from urllib.parse import quote

        code = (request.GET.get("code") or "").strip()[:64]
        scheme, name, colour = _settings.CIRCLE_APP_SCHEME, _settings.CIRCLE_APP_NAME, _settings.CIRCLE_APP_COLOUR
        open_link = f"{scheme}://join?code={quote(code)}"
        from apps.platform.notifications.brand import preview_head
        from apps.platform.updates.links import older_phone_link

        html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
{preview_head(request, "circle-app")}<title>{escape(name)}</title><style>body{{font-family:system-ui,sans-serif;background:#0b0b0b;color:#f5f5f5;margin:0;padding:48px 24px;text-align:center}}
a{{display:block;max-width:320px;margin:16px auto;padding:16px;border-radius:999px;text-decoration:none;font-weight:600}}
body{{animation:rise .2s ease-out}}a{{transition:transform .12s ease-out}}a:active{{transform:scale(.98)}}@keyframes rise{{from{{opacity:0;transform:translateY(8px)}}to{{opacity:1;transform:none}}}}@media (prefers-reduced-motion:reduce){{*{{animation:none!important;transition:none!important}}}}
.main{{background:{colour};color:#141414}}.second{{border:1px solid #444;color:#f5f5f5}}p{{color:#bbb;line-height:1.5}}</style></head>
<body><img src="/api/v1/notifications/brand/mail-circle.png" width="72" height="72" alt="" style="border-radius:18px"><h1>{escape(name)}</h1><p>1. Download and install the app.<br>2. Come back here and tap Open.</p>
<a class="main" href="/api/v1/circle/get/app.apk">Download</a>{older_phone_link("circle", "/api/v1/circle/get/app.apk", "margin:0 auto;padding:0;display:inline;color:#bbb;text-decoration:underline;font-weight:400")}<a class="second" href="{escape(open_link)}">Open</a></body></html>"""
        response = HttpResponse(html)
        response["Cache-Control"] = "no-store"
        response["Referrer-Policy"] = "no-referrer"  # the invite code is in this address
        response["X-Robots-Tag"] = "noindex, nofollow"
        return response


class CircleAppFileView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        import os

        # The build published in the console, else the file put on the server by hand (CIRCLE_APP_FILE).
        abi = updates.phone_abi(request.GET.get("abi"))
        if abi is None:
            return HttpResponse("The app isn't available here yet.", status=404, content_type="text/plain")
        build = updates.current("circle", abi)
        # The hand-placed file is a 64-bit one.
        legacy = getattr(_settings, "CIRCLE_APP_FILE", "") or "" if abi == updates.DEFAULT_ABI else ""
        path = str(updates.path_of(build)) if build else legacy
        if not path or not os.path.isfile(path):
            return HttpResponse("The app isn't available here yet.", status=404, content_type="text/plain")
        return app_file.serve(request, path, "circle.apk")
