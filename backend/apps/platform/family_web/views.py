from django.conf import settings
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from apps.platform.authn.permissions import AllowLockedSession, IsAuthenticatedAndUnlocked
from apps.platform.authn.policy import require_console_step_up
from apps.platform.common.exceptions import ValidationPlatformError
from apps.platform.common.net import client_ip
from apps.surfaces.permissions import ConsoleSurfaceOnly, FamilyWebSurfaceOnly

from . import passkeys, push, services
from .actions import FRESH_SECONDS, require_fresh
from .models import WebLink, WebSettings


class _ByAddress(SimpleRateThrottle):
    def get_cache_key(self, request, view):
        return f"throttle:{self.scope}:{client_ip(request) or 'unknown'}"


class SignInThrottle(_ByAddress):
    scope, rate = "family_web_sign_in", "20/min"


class WaitingThrottle(_ByAddress):
    scope, rate = "family_web_waiting", "60/min"


class _Public(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []
    throttle_classes = [SignInThrottle]


def _browser(data) -> dict:
    return {"fingerprint": str(data.get("device_fingerprint") or ""), "label": str(data.get("device_label") or ""),
            "proof_key": str(data.get("proof_key") or ""), "shared": data.get("shared_computer") is True}


def _signed_in(session, raw, **extra) -> Response:
    from apps.platform.authn.views import set_family_web_cookies

    response = Response({"session_id": str(session.id), "surface": session.surface, "username": session.account.username,
                         "family_group_id": str(session.family_group_id) if session.family_group_id else None, **extra})
    set_family_web_cookies(response, raw)
    return response


class StartView(_Public):
    """The one-time code, or a recovery code. Answers with the number to read out to the console."""

    purpose = WebLink.Purpose.START

    def post(self, request):
        d = request.data
        link, token = services.start(request=request, username=str(d.get("username") or ""), code=str(d.get("code") or ""),
                                     purpose=self.purpose, **_browser(d))
        return Response({"link_token": token, "number": link.number}, status=status.HTTP_201_CREATED)


class RecoverView(StartView):
    purpose = WebLink.Purpose.RECOVER


class LinkStatusView(_Public):
    throttle_classes = [WaitingThrottle]

    def post(self, request):
        return Response({"status": services.link_status(str(request.data.get("link_token") or ""))})


class FirstPasskeyOptionsView(_Public):
    def post(self, request):
        return Response(services.first_passkey_options(str(request.data.get("link_token") or "")))


class FirstPasskeyView(_Public):
    def post(self, request):
        d = request.data
        session, raw, codes = services.first_passkey(
            request=request, token=str(d.get("link_token") or ""), challenge_id=str(d.get("challenge_id") or ""),
            credential=d.get("credential"), label=str(d.get("label") or ""))
        return _signed_in(session, raw, recovery_codes=codes)


class SignInOptionsView(_Public):
    def post(self, request):
        return Response(passkeys.sign_in_options(purpose="sign-in"))


class SignInView(_Public):
    def post(self, request):
        d = request.data
        session, raw = services.sign_in(request=request, challenge_id=str(d.get("challenge_id") or ""),
                                        credential=d.get("credential"), **_browser(d))
        return _signed_in(session, raw)


class ConfirmOptionsView(APIView):
    permission_classes = [AllowLockedSession, FamilyWebSurfaceOnly]

    def post(self, request):
        return Response(passkeys.sign_in_options(purpose=f"session:{request.auth_session.id}", account=request.user))


class ConfirmView(APIView):
    permission_classes = [AllowLockedSession, FamilyWebSurfaceOnly]
    throttle_classes = [SignInThrottle]

    def post(self, request):
        services.confirm(request=request, challenge_id=str(request.data.get("challenge_id") or ""),
                         credential=request.data.get("credential"))
        return Response({"is_locked": False, "fresh_for_seconds": FRESH_SECONDS})


class _Member(APIView):
    permission_classes = [IsAuthenticatedAndUnlocked, FamilyWebSurfaceOnly]

    def fresh(self, request):
        require_fresh(request.auth_session)


class PasskeysView(_Member):
    def get(self, request):
        return Response([{"id": str(p.id), "label": p.label, "synced": p.synced, "created_at": p.created_at,
                          "last_used_at": p.last_used_at} for p in request.user.web_passkeys.order_by("created_at")])

    def post(self, request):
        """Add another passkey."""
        self.fresh(request)
        d = request.data
        p = passkeys.register(request.user, challenge_id=str(d.get("challenge_id") or ""), credential=d.get("credential"),
                              label=str(d.get("label") or ""), purpose=f"add:{request.auth_session.id}")
        return Response({"id": str(p.id), "label": p.label}, status=status.HTTP_201_CREATED)

    def delete(self, request):
        self.fresh(request)
        services.remove_passkey(account=request.user, passkey_id=request.query_params.get("id"))
        return Response(status=status.HTTP_204_NO_CONTENT)


class AddPasskeyOptionsView(_Member):
    def post(self, request):
        self.fresh(request)
        return Response(passkeys.registration_options(request.user, purpose=f"add:{request.auth_session.id}"))


class RecoveryCodesView(_Member):
    def post(self, request):
        self.fresh(request)
        return Response({"recovery_codes": services.new_recovery_codes(request.user)})


class PushView(_Member):
    """Notices in this browser: whether they can be on, and switching them on or off."""

    def get(self, request):
        return Response({"key": push.public_key(), "on": push.is_on(device=request.auth_session.device)})

    def post(self, request):
        push.switch_on(account=request.user, device=request.auth_session.device, endpoint=request.data.get("endpoint"))
        return Response({"on": True})

    def delete(self, request):
        push.switch_off(device=request.auth_session.device)
        return Response({"on": False})


# ---- The console ----


class _Console(APIView):
    permission_classes = [IsAuthenticatedAndUnlocked, ConsoleSurfaceOnly]


class ConsoleView(_Console):
    def get(self, request):
        row = WebSettings.current()
        return Response({"is_open": row.is_open, "daily_minutes": row.daily_minutes, "address": settings.FAMILY_WEB_ORIGIN,
                         "people": services.people()})

    def post(self, request):
        require_console_step_up(request, "change the web version")
        changes = {k: request.data[k] for k in ("is_open", "daily_minutes") if k in request.data}
        services.set_settings(holder=request.user, **changes)
        return self.get(request)


def _member_account(account_id):
    from apps.platform.identity.models import UserAccount

    account = UserAccount.objects.select_related("person").filter(id=account_id).first()
    if account is None:
        raise ValidationPlatformError("Person not found.")
    return account


class ConsolePersonView(_Console):
    def post(self, request, account_id):
        require_console_step_up(request, "change who uses the web version")
        changes = {k: request.data[k] for k in ("enabled", "daily_minutes") if k in request.data}
        row = services.set_access(holder=request.user, account=_member_account(account_id), **changes)
        return Response({"enabled": row.enabled, "daily_minutes": row.daily_minutes})


class ConsoleCodeView(_Console):
    def post(self, request, account_id):
        require_console_step_up(request, "make a web code")
        code = services.issue_code(holder=request.user, account=_member_account(account_id))
        return Response({"code": code, "valid_hours": services.CODE_HOURS}, status=status.HTTP_201_CREATED)


class ConsoleWaitingView(_Console):
    def get(self, request):
        return Response([{"id": str(x.id), "name": x.device.account.person.display_name, "username": x.device.account.username,
                          "browser": x.device.device_label, "purpose": x.purpose, "ip_address": x.ip_address,
                          "asked_at": x.created_at} for x in services.waiting_links()])


class ConsoleDecideView(_Console):
    def post(self, request, link_id):
        require_console_step_up(request, "approve a browser")
        link = services.decide(holder=request.user, link_id=link_id, approve=request.data.get("approve") is True,
                               number=str(request.data.get("number") or ""))
        return Response({"status": link.status})
