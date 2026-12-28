from django.conf import settings
from .policy import idle_timeout
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import ValidationPlatformError

from apps.surfaces.permissions import ConsoleSurfaceOnly

from .permissions import AllowLockedSession, IsAuthenticatedAndUnlocked
from . import console_security, phone_lock, services
from .policy import require_console_step_up


class FamilyAILinkSecretView(APIView):
    """The family app gets the secret its link service keeps (ADR 0005, C2)."""

    permission_classes = [AllowLockedSession]

    def post(self, request):
        from . import familyai

        return Response(familyai.issue_link_secret(request=request), status=status.HTTP_201_CREATED)


class FamilyAILinkCodeView(APIView):
    """A code for the FamilyAI app on the same phone (ADR 0005): asked by the family app's link service with its
    link secret, or by the family app itself."""

    permission_classes = [AllowAny]

    def post(self, request):
        from apps.platform.common.exceptions import PermissionDeniedError

        from . import familyai

        secret = request.headers.get("X-FamilyAI-Link-Secret", "")
        if secret:
            session = familyai.session_for_link_secret(secret)
            return Response(familyai.issue_link_code(request=request, session=session),
                            status=status.HTTP_201_CREATED)
        if not request.user or not request.user.is_authenticated:
            raise PermissionDeniedError(familyai.LINK_REFUSED)
        return Response(familyai.issue_link_code(request=request), status=status.HTTP_201_CREATED)


class FamilyAILinkView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []
    throttle_classes = [type("FamilyAILinkThrottle", (AnonRateThrottle,), {"scope": "familyai_link", "rate": "20/min"})]

    def post(self, request):
        from . import familyai

        d = request.data
        session, token = familyai.link(request=request, code=str(d.get("code") or ""),
                                         device_fingerprint=str(d.get("device_fingerprint") or ""),
                                         proof_key=str(d.get("proof_key") or ""),
                                         unlock_key=str(d.get("unlock_key") or ""))
        return Response({"token": token, "session_id": str(session.id),
                         "family_group_id": str(session.family_group_id) if session.family_group_id else None},
                        status=status.HTTP_201_CREATED)


class FamilyAICheckView(APIView):
    """The FamilyAI app proves the family app is still on the phone and signed in (a fresh code from it)."""

    permission_classes = [AllowLockedSession]

    def post(self, request):
        from . import familyai

        s = familyai.check_presence(request=request, code=str(request.data.get("code") or ""))
        return Response({"checked_at": s.link_checked_at, "check_every_minutes": 5})


class FamilyAIChallengeView(APIView):
    permission_classes = [AllowLockedSession]

    def post(self, request):
        from . import familyai

        return Response(familyai.challenge(request=request))


class FamilyAIUnlockView(APIView):
    permission_classes = [AllowLockedSession]

    def post(self, request):
        from . import familyai

        familyai.unlock(request=request, signature=str(request.data.get("signature") or ""))
        return Response({"unlocked": True})


class FamilyAILinkedView(APIView):
    """The family app's "Linked apps" in Me: list, and unlink one or all."""

    def get(self, request):
        from . import familyai

        return Response([{"id": str(s.id), "app": "FamilyAI", "linked_at": s.created_at,
                          "last_used_at": s.last_activity_at}
                         for s in familyai.linked_sessions(account=request.user)])

    def delete(self, request):
        from . import familyai

        return Response({"ended": familyai.unlink(request=request, session_id=request.query_params.get("id"))})


class FirstSetupView(APIView):
    """Is this a brand-new server? Says only that, so the console knows which page to show."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        from . import first_setup

        return Response(first_setup.status())


class FirstSetupStepView(APIView):
    """The first-run page's steps (first_setup.py). Every one needs the setup code."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request, step):
        from . import first_setup

        data = request.data if hasattr(request.data, "get") else {}
        first_setup.check_code(request=request, code=data.get("setup_code"))
        if step == "code":
            return Response({"ok": True})
        details = first_setup.clean(data)
        if step == "authenticator":
            return Response(first_setup.new_authenticator(details))
        family, session, token, recovery_codes = first_setup.finish(
            request=request, details=details, secret=data.get("secret"), otp_code=data.get("otp_code"),
            device_label=str(data.get("device_label") or ""), device_fingerprint=str(data.get("device_fingerprint") or ""),
            proof_key=str(data.get("proof_key") or ""))
        cookie = getattr(settings, "CONSOLE_SESSION_COOKIE", True)
        response = Response({"token": None if cookie else token, "surface": session.surface, "session_id": str(session.id),
                             "family_group_id": str(family.id), "account": {"username": session.account.username},
                             "recovery_codes": recovery_codes}, status=status.HTTP_201_CREATED)
        if cookie:
            set_session_cookies(response, token)
        return response


class LoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        username = (request.data.get("username") or "").strip()
        password = request.data.get("password") or ""
        session, token = services.login_with_password(
            request=request,
            username=username,
            password=password,
            device_label=request.data.get("device_label", ""),
            device_fingerprint=request.data.get("device_fingerprint", ""),
            family_group_id=request.data.get("family_group_id"),
            otp_code=request.data.get("otp_code") or "",
            surface=request.data.get("surface") or None,
            proof_key=request.data.get("proof_key") or "",
        )
        return _login_response(session, token)


def _login_response(session, token):
    """What a sign-in gives back, the same whether the person used the password or the phone's lock."""
    from . import usernames
    from .my_details import first_time
    from .two_step import must_set_up_now

    # The console keeps its session in a cookie its page can't read (§3a): the token never reaches it.
    cookie = session.surface == "console" and getattr(settings, "CONSOLE_SESSION_COOKIE", True)
    response = Response(
        {
            "token": None if cookie else token,
            "surface": session.surface,
            "session_id": str(session.id),
            "is_locked": session.is_locked,
            "auth_methods": session.auth_methods,
            "auth_strength": session.auth_strength,
            "family_group_id": str(session.family_group_id) if session.family_group_id else None,
            "account": {
                "id": str(session.account_id),
                "username": session.account.username,
                "former_usernames": usernames.former(session.account),
                "first_time": first_time(session.account),
                "two_step_blocked": must_set_up_now(session.account),
                "person_id": str(session.account.person_id),
            },
        },
        status=status.HTTP_200_OK,
    )
    if cookie:
        set_session_cookies(response, token)
    return response


def set_session_cookies(response, token: str) -> None:
    import secrets

    from .authentication import CSRF_COOKIE, SESSION_COOKIE

    secure = getattr(settings, "CONSOLE_COOKIE_SECURE", True)
    age = getattr(settings, "CONSOLE_COOKIE_MAX_AGE", 60 * 60 * 24 * 14)
    response.set_cookie(SESSION_COOKIE, token, max_age=age, path="/api/", secure=secure, httponly=True, samesite="Strict")
    response.set_cookie(CSRF_COOKIE, secrets.token_urlsafe(32), max_age=age, path="/", secure=secure, httponly=False, samesite="Strict")


def set_family_web_cookies(response, token: str) -> None:
    """Session cookies (gone when the browser closes), tied to the web version's own address by the __Host- prefix."""
    import secrets

    from .authentication import WEB_CSRF_COOKIE, WEB_SESSION_COOKIE

    response.set_cookie(WEB_SESSION_COOKIE, token, path="/", secure=True, httponly=True, samesite="Strict")
    response.set_cookie(WEB_CSRF_COOKIE, secrets.token_urlsafe(32), path="/", secure=True, httponly=False, samesite="Strict")


def clear_family_web_cookies(response) -> None:
    from .authentication import WEB_CSRF_COOKIE, WEB_SESSION_COOKIE

    for name in (WEB_SESSION_COOKIE, WEB_CSRF_COOKIE):
        response.set_cookie(name, "", max_age=0, path="/", secure=True, samesite="Strict")


def clear_session_cookies(response) -> None:
    from .authentication import CSRF_COOKIE, SESSION_COOKIE

    response.delete_cookie(SESSION_COOKIE, path="/api/", samesite="Strict")
    response.delete_cookie(CSRF_COOKIE, path="/", samesite="Strict")


class FileTicketView(APIView):
    """A 60-second link to one file path, for things a phone loads by URL (photos, voice notes,
    downloads) where each fetch can't be signed (§3b). Only a proven session gets one."""

    def post(self, request):
        from . import proof

        path = str(request.data.get("path") or "").split("?")[0]
        if not path.startswith("/api/v1/") or ".." in path:
            raise ValidationPlatformError("That isn't a file path.")
        if request.auth_session.surface == "family_web":
            from apps.platform.common.exceptions import PermissionDeniedError
            from apps.platform.family_web import actions, allowed

            if not allowed.may_call(path):
                raise PermissionDeniedError("This isn't available on the web.")
            if actions.needs_fresh("GET", path):
                actions.require_fresh(request.auth_session)
        return Response({"ticket": proof.issue_ticket(request.auth_session, path), "expires_in": proof.TICKET_SECONDS})


class StepUpView(APIView):
    """Re-prove identity with the password and authenticator code before a risky console action (R1)."""

    def post(self, request):
        from .policy import step_up_seconds

        session = services.step_up(request=request, password=request.data.get("password") or "",
                                   code=request.data.get("code") or "")
        return Response({"valid_for_seconds": step_up_seconds(), "at": session.step_up_at})


class ReauthenticateView(APIView):
    permission_classes = [AllowLockedSession]

    def post(self, request):
        session = services.reauthenticate(
            request=request, password=request.data.get("password") or ""
        )
        return Response(
            {
                "session_id": str(session.id),
                "is_locked": session.is_locked,
            }
        )


class LogoutView(APIView):
    permission_classes = [AllowLockedSession]
    allowed_before_two_step = True

    def post(self, request):
        who = request.user if request.user and request.user.is_authenticated else None
        on_web = getattr(getattr(request, "auth_session", None), "surface", "") == "family_web"
        services.logout(request=request)
        if who is not None:
            from apps.platform.navigation.services import forget_recent

            forget_recent(account=who)  # recently opened goes with you (Batch 10.3)
        response = Response(status=status.HTTP_204_NO_CONTENT)
        # Only the app that signed out: in development the console shares the address.
        clear_family_web_cookies(response) if on_web else clear_session_cookies(response)
        return response


class SessionView(APIView):
    permission_classes = [AllowLockedSession]
    allowed_before_two_step = True

    def get(self, request):
        from . import usernames
        from .my_details import first_time
        from .two_step import must_set_up_now

        from apps.platform.family_web import limits

        session = getattr(request, "auth_session", None)
        on_web = session is not None and session.surface == "family_web"
        return Response(
            {
                "session_id": str(session.id) if session else None,
                "is_locked": bool(getattr(request, "session_idle_locked", False)),
                # So the page can lock itself on time, not at the next request.
                "idle_timeout_seconds": idle_timeout(session) if session else None,
                "family_group_id": str(session.family_group_id)
                if session and session.family_group_id
                else None,
                "username": request.user.username,
                # So a phone can move what it keeps under an old username, and when the next change is allowed.
                "former_usernames": usernames.former(request.user),
                "username_change_from": usernames.next_change_at(request.user),
                "first_time": first_time(request.user),
                # Past the deadline for two-step sign-in: the app opens only to set it up. A passkey is already two steps.
                "two_step_blocked": not on_web and must_set_up_now(request.user),
                # Time left today on the web, for someone who also has the Android app.
                "web_time": limits.status(request.user) if on_web else None,
                # Your own name, always: the family list may be closed to you (e.g. recorded as deceased).
                "display_name": request.user.person.display_name if request.user.person_id else request.user.username,
                "surface": session.surface if session else None,
                "surface_lock_enabled": bool(getattr(settings, "SURFACE_LOCK_ENABLED", False)),
                "is_console_holder": bool(request.user.is_console_holder),
                # Operations opens only for the console holder who also has staff access.
                "is_technical_operator": request.user.is_technical_operator,
            }
        )


class SwitchFamilyContextView(APIView):
    """Switch active family context without granting cross-family access."""

    def post(self, request):
        session = getattr(request, "auth_session", None)
        if session is None:
            raise ValidationPlatformError("No active session.")
        family = resolve_family_group(request)
        session.family_group = family
        session.save(update_fields=["family_group", "updated_at"])
        return Response(
            {
                "session_id": str(session.id),
                "family_group_id": str(family.id),
                "family_name": family.name,
            }
        )


def _serialize_device(device) -> dict:
    return {
        "id": str(device.id),
        "device_label": device.device_label,
        "platform": device.platform,
        "status": device.status,
        "verification_method": device.verification_method,
        "authorised_at": device.authorised_at,
        "revoked_at": device.revoked_at,
        "last_seen_at": device.last_seen_at,
        "created_at": device.created_at,
        # Signing in with the phone's own lock: null when it isn't on for this phone.
        "phone_lock": phone_lock.for_device(device),
    }


class DeviceListView(APIView):
    """List this family account's own devices."""

    def get(self, request):
        devices = services.list_devices(account=request.user, realm="family")
        return Response([_serialize_device(d) for d in devices])


class OutsideDeviceListView(APIView):
    """List this outside account's own devices. A family session cannot call it."""

    def get(self, request):
        devices = services.list_devices(account=request.user, realm="outside")
        return Response([_serialize_device(d) for d in devices])


class DeviceRevokeView(APIView):
    """Revoke a device and end its sessions."""

    def post(self, request, device_id):
        device = services.revoke_device(
            account=request.user,
            device_id=device_id,
            reason=(request.data.get("reason") or "").strip(),
            password=request.data.get("password") or "",
            request=request,
        )
        return Response(_serialize_device(device))



class DeviceAuthoriseView(APIView):
    """The console holder approves someone else's phone, with their own password."""

    def post(self, request, device_id):
        device = services.authorise_device(
            request=request,
            account=request.user,
            device_id=device_id,
            password=request.data.get("password") or "",
            replace_old=request.data.get("replace_old") is True,
        )
        return Response(_serialize_device(device))


class MfaStatusView(APIView):
    allowed_before_two_step = True

    def get(self, request):
        return Response(services.mfa_status(account=request.user))


class TotpSetupView(APIView):
    allowed_before_two_step = True

    def post(self, request):
        return Response(
            services.start_totp_setup(
                request=request, account=request.user, password=request.data.get("password") or ""
            )
        )


class TotpConfirmView(APIView):
    allowed_before_two_step = True

    def post(self, request):
        codes = services.confirm_totp_setup(
            account=request.user, code=request.data.get("code") or ""
        )
        return Response(
            {
                "totp_enabled": True,
                "recovery_codes": codes,
                "note": "Store these recovery codes safely. They are shown only once.",
            }
        )


class TotpDisableView(APIView):
    def post(self, request):
        services.disable_totp(
            request=request,
            account=request.user,
            password=request.data.get("password") or "",
            code=request.data.get("code") or "",
        )
        return Response({"totp_enabled": False})


class RecoveryCodesRegenerateView(APIView):
    def post(self, request):
        codes = services.regenerate_recovery_codes(
            request=request,
            account=request.user,
            password=request.data.get("password") or "",
            code=request.data.get("code") or "",
        )
        return Response({"recovery_codes": codes})


class PasswordChangeView(APIView):
    def post(self, request):
        ended = services.change_password(
            request=request,
            account=request.user,
            current_password=request.data.get("current_password") or "",
            new_password=request.data.get("new_password") or "",
        )
        return Response({"password_changed": True, "other_sessions_ended": ended})


class MyDetailsView(APIView):
    """Your own details: shown before anything else on the first sign-in, and from settings after that."""

    def get(self, request):
        from . import my_details

        return Response(my_details.show(account=request.user, request=request))

    def post(self, request):
        from . import my_details

        return Response(my_details.save(account=request.user, request=request, data=request.data))


class UsernameChangeView(APIView):
    def post(self, request):
        from . import usernames

        account = usernames.change(request=request, account=request.user, password=request.data.get("password") or "",
                                   username=request.data.get("username") or "")
        return Response({"username": account.username, "former_usernames": usernames.former(account),
                         "username_change_from": usernames.next_change_at(account)})


def _serialize_session(session, current_id) -> dict:
    return {
        "id": str(session.id),
        "is_current": session.id == current_id,
        "device_id": str(session.device_id) if session.device_id else None,
        "device_label": session.device.device_label if session.device else None,
        "auth_methods": session.auth_methods,
        "auth_strength": session.auth_strength,
        "created_at": session.created_at,
        "last_activity_at": session.last_activity_at,
        "ip_address": session.ip_address,
    }


class SessionListView(APIView):
    def get(self, request):
        current = getattr(request, "auth_session", None)
        current_id = current.id if current else None
        from .signin_alerts import recent_new_sign_ins

        flagged = recent_new_sign_ins(request.user)
        return Response(
            [{**_serialize_session(s, current_id), "new_sign_in": str(s.id) in flagged}
             for s in services.list_sessions(account=request.user)]
        )


class SessionNotMeView(APIView):
    """R2: "This wasn't me" ends that session; the person is then asked to change their password."""

    def post(self, request, session_id):
        from .signin_alerts import not_me

        session = not_me(account=request.user, session_id=session_id, request=request)
        return Response({"id": str(session.id), "is_active": session.is_active,
                         "detail": "That session is signed out. Change your password now, so it can't sign in again."})


class SessionEndOthersView(APIView):
    def post(self, request):
        ended = services.end_other_sessions(account=request.user, password=request.data.get("password") or "", request=request)
        return Response({"ended": ended})


class SessionRevokeView(APIView):
    def post(self, request, session_id):
        session = services.revoke_session(account=request.user, session_id=session_id)
        return Response({"id": str(session.id), "is_active": session.is_active})


# ---- Password reset and assisted recovery (D13 §4.2) -----------------------------------


class PasswordResetRequestView(APIView):
    """Signed-out. Same answer whether or not the account exists."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        from .recovery import request_reset

        return Response({"detail": request_reset(request=request, username=request.data.get("username") or "")})


class PasswordResetCompleteView(APIView):
    """Signed-out. POST {token, check: true} says whether an authenticator code is needed;
    POST {token, new_password, code} sets the new password. The token never goes in a URL."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        from .recovery import check_reset_token, complete_reset

        if request.data.get("check"):
            # Token in the body, never in a URL that a proxy might log.
            return Response(check_reset_token(request.data.get("token") or ""))
        complete_reset(request=request, token=request.data.get("token") or "", new_password=request.data.get("new_password") or "",
                       code=request.data.get("code") or "")
        return Response({"detail": "Password changed. Sign in with your new password."})


class AssistedRecoveryCompleteView(APIView):
    """Signed-out: finish a recovery with the code an officer handed over."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        from .recovery import complete_assisted

        complete_assisted(request=request, username=request.data.get("username") or "", code=request.data.get("code") or "",
                          new_password=request.data.get("new_password") or "",
                          device_fingerprint=request.data.get("device_fingerprint") or "",
                          device_label=request.data.get("device_label") or "")
        return Response({"detail": "Account recovered. Sign in with your new password on this device."})


def _recovery_dict(r, me) -> dict:
    from .recovery import may_issue

    return {"id": str(r.id), "username": r.account.username, "status": r.status, "initiated_by": r.initiated_by.username,
            "approved_by": r.approved_by.username if r.approved_by_id else None, "verification_method": r.verification_method,
            "verification_notes": r.verification_notes, "reset_authenticator": r.reset_authenticator,
            "expires_at": r.expires_at, "created_at": r.created_at, "cancelled_reason": r.cancelled_reason,
            "can_approve": r.status == "pending" and may_issue(me, r)}  # the console alone is enough


class AssistedRecoveryListView(APIView):
    """Security officers: list and start assisted recoveries for this family."""

    def get(self, request):
        from .models import AssistedRecovery
        from .recovery import _officer

        family = resolve_family_group(request)
        _officer(request.user, family)
        qs = AssistedRecovery.objects.filter(family_group=family).select_related("account", "initiated_by", "approved_by")[:100]
        return Response([_recovery_dict(r, request.user) for r in qs])

    def post(self, request):
        from .recovery import start_assisted

        family = resolve_family_group(request)
        r = start_assisted(actor=request.user, family_group=family, username=request.data.get("username") or "",
                           verification_method=request.data.get("verification_method") or "",
                           verification_notes=request.data.get("verification_notes") or "",
                           reset_authenticator=bool(request.data.get("reset_authenticator")))
        return Response(_recovery_dict(r, request.user), status=status.HTTP_201_CREATED)


class AssistedRecoveryActionView(APIView):
    def post(self, request, recovery_id):
        from apps.platform.common.exceptions import PermissionDeniedError

        from .models import AssistedRecovery
        from .recovery import _officer, approve_assisted, cancel_assisted

        family = resolve_family_group(request)
        _officer(request.user, family)
        r = AssistedRecovery.objects.filter(id=recovery_id, family_group=family).first()
        if r is None:
            raise PermissionDeniedError("Not found.")
        action = request.data.get("action")
        if action == "approve":
            code = approve_assisted(actor=request.user, recovery=r)
            r.refresh_from_db()
            return Response({**_recovery_dict(r, request.user), "code": code,
                             "detail": "Give this code to the person in person. It's shown only once."})
        if action == "cancel":
            r = cancel_assisted(actor=request.user, recovery=r, reason=request.data.get("reason") or "")
            return Response(_recovery_dict(r, request.user))
        raise ValidationPlatformError("Unknown action.")


def _waiting_device(device) -> dict:
    person = device.account.person
    return {
        **_serialize_device(device),
        "username": device.account.username,
        "name": person.preferred_name or person.legal_name,
        "realm": device.account.realm,
        # A hint for the approver: the same person's earlier entry for this same phone (see one_app.earlier_install).
        "same_phone": _same_phone(device),
    }


def _same_phone(device):
    from .one_app import earlier_install

    old = earlier_install(device)
    return {"label": "Same phone, reinstalled", "old_device_id": str(old.id), "old_label": old.device_label} if old else None


class DeviceSyncView(APIView):
    """Fresh-install check. It never signs anyone in."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        return Response(
            services.device_sync(
                request=request,
                fingerprint=request.data.get("device_fingerprint") or "",
            )
        )


class EnrolmentRevealView(APIView):
    """The phone reveals a member password once. The console holder cannot."""

    permission_classes = [AllowAny]

    def post(self, request):
        from apps.platform.common.exceptions import PermissionDeniedError

        if getattr(request.user, "is_console_holder", False):
            raise PermissionDeniedError("The console cannot read a member password.")
        password = services.reveal_enrolment(
            username=request.data.get("username") or "",
            handoff_code=request.data.get("handoff_code") or "",
        )
        return Response({"password": password})


class ConsoleAccountCreateView(APIView):
    permission_classes = [IsAuthenticatedAndUnlocked, ConsoleSurfaceOnly]

    def post(self, request):
        require_console_step_up(request, "create an account")
        from django.db import transaction

        from apps.platform.notifications import contacts

        email = (request.data.get("email") or "").strip()
        with transaction.atomic():
            account, handoff = services.create_member_account(
                holder=request.user,
                username=request.data.get("username") or "",
                legal_name=request.data.get("legal_name") or "",
                date_of_birth=request.data.get("date_of_birth"),
                realm=request.data.get("realm") or "family",
                family_group_id=request.data.get("family_group_id") or None,
                person_id=request.data.get("person_id") or None,
                confirm_duplicate=request.data.get("confirm_duplicate") is True,
            )
            if email:
                # Optional: the person confirms it with the emailed code from their app, so a
                # forgotten password can be reset from the first day.
                contacts.add_email(account=account, address=email, send=False)
        # The code is shown to the console either way, so a failed email never loses it.
        emailed = {"emailed": services.email_handoff(account=account, address=email, handoff=handoff)} if email else {}
        return Response(
            {
                "id": str(account.id),
                "username": account.username,
                "realm": account.realm,
                "handoff_code": handoff,
                **emailed,
            },
            status=status.HTTP_201_CREATED,
        )


class ConsoleDeviceQueueView(APIView):
    permission_classes = [IsAuthenticatedAndUnlocked, ConsoleSurfaceOnly]

    def get(self, request):
        people = []
        for row in services.list_devices_by_person(holder=request.user, person_ids=_people(request)):
            people.append(
                {
                    "username": row["username"],
                    "person_id": row["person_id"],
                    "steward": row["steward"],
                    "name": row["name"],
                    "realm": row["realm"],
                    "count": row["count"],
                    "devices": [_waiting_device(device) for device in row["devices"]],
                }
            )
        return Response({"people": people})


def _people(request):
    """The people a console list is narrowed to: `?person=`, and `?app=family|circle` (the family
    app's members or Family Circle's wider family)."""
    from apps.platform.common.api.filters import person_ids
    from apps.platform.identity.models import UserAccount

    ids = person_ids(request.query_params)
    app =(request.query_params.get("app") or "").strip()
    if app in ("family", "circle"):
        realm = "family" if app == "family" else "outside"
        wanted = {str(p) for p in UserAccount.objects.filter(realm=realm, person__isnull=False).values_list("person_id", flat=True)}
        ids = {i for i in ids if str(i) in wanted} if ids is not None else wanted
    return ids


class ConsoleSessionsView(APIView):
    """Everyone's signed-in sessions (console Security tab)."""

    permission_classes = [IsAuthenticatedAndUnlocked, ConsoleSurfaceOnly]

    def get(self, request):
        return Response(console_security.sessions(holder=request.user, person_ids=_people(request),
                                                  surface=request.query_params.get("surface", "")))


class ConsoleSessionEndView(APIView):
    permission_classes = [IsAuthenticatedAndUnlocked, ConsoleSurfaceOnly]

    def post(self, request, session_id):
        console_security.end_session(holder=request.user, session_id=session_id,
                                     password=request.data.get("password") or "", request=request)
        return Response({"ended": True})


class ConsolePersonEndSessionsView(APIView):
    permission_classes = [IsAuthenticatedAndUnlocked, ConsoleSurfaceOnly]

    def post(self, request, person_id):
        n = console_security.end_all_sessions(holder=request.user, person_id=person_id,
                                              password=request.data.get("password") or "", request=request)
        return Response({"ended": n})


class ConsolePersonUnlockView(APIView):
    permission_classes = [IsAuthenticatedAndUnlocked, ConsoleSurfaceOnly]

    def post(self, request, person_id):
        console_security.unlock(holder=request.user, person_id=person_id,
                                password=request.data.get("password") or "", request=request)
        return Response({"unlocked": True})


class ConsoleProtectionView(APIView):
    permission_classes = [IsAuthenticatedAndUnlocked, ConsoleSurfaceOnly]

    def get(self, request):
        return Response(console_security.protection(holder=request.user, person_ids=_people(request)))


class ConsoleProtectionNudgeView(APIView):
    permission_classes = [IsAuthenticatedAndUnlocked, ConsoleSurfaceOnly]

    def post(self, request, person_id):
        return Response(console_security.nudge(holder=request.user, person_id=person_id))


class ConsoleSignInAlertsView(APIView):
    permission_classes = [IsAuthenticatedAndUnlocked, ConsoleSurfaceOnly]

    def get(self, request):
        q = request.query_params
        return Response(console_security.alerts(holder=request.user, person_ids=_people(request),
                                                days=int(q.get("days") or 30) if (q.get("days") or "30").isdigit() else 30,
                                                problems_only=(q.get("problems") or "") in {"1", "true", "yes"}))


class ConsoleAuditView(APIView):
    """Read the office trace. This view has no delete."""

    permission_classes = [IsAuthenticatedAndUnlocked, ConsoleSurfaceOnly]

    def get(self, request):
        return Response(
            [
                {
                    "id": str(row.id),
                    "action": row.action,
                    "summary": row.summary,
                    "actor": row.actor.username if row.actor else None,
                    "object_type": row.object_type,
                    "object_id": row.object_id,
                    "created_at": row.created_at,
                }
                for row in services.list_console_audit(holder=request.user)
            ]
        )


class ConsoleSuccessionView(APIView):
    permission_classes = [IsAuthenticatedAndUnlocked, ConsoleSurfaceOnly]

    def get(self, request):
        return Response({"successors": services.successor_line(holder=request.user)})

    def post(self, request):
        require_console_step_up(request, "change who takes over the console")
        people = request.data.get("successors") or []  # person ids, 1st to 3rd
        if isinstance(people, str):
            people = [people]
        services.set_successor_line(holder=request.user, person_ids=list(people))
        return Response({"successors": services.successor_line(holder=request.user)})


class ConsoleDeclineView(APIView):
    """The told successor declines; the next in line is told."""

    def post(self, request):
        services.decline_console(account=request.user, password=request.data.get("password") or "", request=request)
        return Response({"declined": True})


class ConsoleTransferView(APIView):
    def post(self, request):
        console = services.transfer_console(
            account=request.user,
            password=request.data.get("password") or "",
            request=request,
        )
        # The new console account's password is shown here once and never again.
        return Response({"transferred": True, "console_username": console["username"], "console_password": console["password"]})


class DeviceStatusThrottle(AnonRateThrottle):
    """Per address. A waiting phone asks every 5 seconds (12 a minute); this leaves room for a few
    phones behind one home router while keeping the open endpoint from being hammered."""

    scope = "device_status"
    rate = "40/min"


class DeviceStatusView(APIView):
    """A phone waiting for approval asks whether it has been approved yet. It sends the id the server gave it at sign-in
    and its own private device number; nothing else is answered."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [DeviceStatusThrottle]

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        return Response({"status": services.device_status(device_id=data.get("device_id"),
                                                          fingerprint=data.get("device_fingerprint"))})


# ---- The phone's own lock --------------------------------------------------------------------------


class PhoneLockView(APIView):
    """Whether the phone's lock is on for the phone in use, and turning it off."""

    def get(self, request):
        return Response(phone_lock.status(request.auth_session))

    def delete(self, request):
        return Response({"ended": phone_lock.disable(request=request)})


class PhoneLockEnrolChallengeView(APIView):
    """The password (and authenticator code) first; the phone then gets a challenge to sign with its new key."""

    def post(self, request):
        d = request.data
        return Response(phone_lock.start_enrol(request=request, password=str(d.get("password") or ""),
                                               public_key=str(d.get("public_key") or ""), otp_code=str(d.get("otp_code") or "")))


class PhoneLockEnableView(APIView):
    def post(self, request):
        d = request.data
        phone_lock.enable(request=request, challenge_id=str(d.get("challenge_id") or ""),
                          public_key=str(d.get("public_key") or ""), signature=str(d.get("signature") or ""),
                          protection=str(d.get("protection") or ""))
        return Response(phone_lock.status(request.auth_session), status=status.HTTP_201_CREATED)


def _throttle(scope: str, rate: str):
    return [type(f"PhoneLock{scope}Throttle", (AnonRateThrottle,), {"scope": scope, "rate": rate})]


class PhoneLockSignInChallengeView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []
    throttle_classes = _throttle("phone_lock_challenge", "30/min")

    def post(self, request):
        d = request.data
        return Response(phone_lock.sign_in_challenge(request=request, lock_id=d.get("lock_id"),
                                                     device_fingerprint=str(d.get("device_fingerprint") or "")))


class PhoneLockSignInView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []
    throttle_classes = _throttle("phone_lock_signin", "20/min")

    def post(self, request):
        d = request.data
        session, token = phone_lock.sign_in(
            request=request, challenge_id=str(d.get("challenge_id") or ""), signature=str(d.get("signature") or ""),
            device_fingerprint=str(d.get("device_fingerprint") or ""), proof_key=str(d.get("proof_key") or ""),
            device_label=str(d.get("device_label") or ""), otp_code=str(d.get("otp_code") or ""),
            family_group_id=d.get("family_group_id"), surface=str(d.get("surface") or ""))
        return _login_response(session, token)


class PhoneLockUnlockChallengeView(APIView):
    permission_classes = [AllowLockedSession]

    def post(self, request):
        return Response(phone_lock.unlock_challenge(request=request))


class PhoneLockUnlockView(APIView):
    permission_classes = [AllowLockedSession]

    def post(self, request):
        phone_lock.unlock(request=request, challenge_id=str(request.data.get("challenge_id") or ""),
                          signature=str(request.data.get("signature") or ""))
        return Response({"unlocked": True})
