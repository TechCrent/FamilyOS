from __future__ import annotations

import hmac
from datetime import timedelta

from django.utils import timezone
from rest_framework import authentication, exceptions

from . import device_names, proof
from .policy import idle_timeout
from .models import AuthSession, RegisteredDevice, hash_token

SESSION_COOKIE = "fos_session"
CSRF_COOKIE = "fos_csrf"
# The web version has cookies of its own, and says which it is, so it and the console never use each other's.
WEB_SESSION_COOKIE = "__Host-fos_web"
WEB_CSRF_COOKIE = "__Host-fos_web_csrf"
WEB_APP_HEADER = "X-FOS-App"
CSRF_HEADER = "X-CSRF-Token"
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")
# "Last used" on a phone is right to within this, without a write on every request.
DEVICE_SEEN_EVERY = timedelta(minutes=5)


def _note_device_used(device, now) -> None:
    """Keep a phone's "last used" true while it is used, not only when it signs in."""
    if device is not None and (device.last_seen_at is None or now - device.last_seen_at >= DEVICE_SEEN_EVERY):
        RegisteredDevice.objects.filter(pk=device.pk).update(last_seen_at=now)


class SessionTokenAuthentication(authentication.BaseAuthentication):
    """Sessions backed by AuthSession.

    The phones send `Authorization: Bearer <token>`. The console sends a cookie its page scripts can't
    read, plus a CSRF header on every change. Either way, a session holding a device key must prove
    each request with that key; a photo or file loaded by URL may use a short file ticket instead.

    Idle-locked sessions still authenticate the account so reauthentication
    can unlock them, but protected endpoints refuse access while locked.
    """

    keyword = "Bearer"

    def authenticate(self, request):
        raw, via_cookie, ticket_session = self._credential(request)
        if raw is None and ticket_session is None:
            return None
        try:
            query = AuthSession.objects.select_related("account", "account__person", "device", "family_group")
            session = query.get(id=ticket_session, is_active=True) if ticket_session else query.get(token_hash=hash_token(raw), is_active=True)
        except (AuthSession.DoesNotExist, ValueError) as exc:
            raise exceptions.AuthenticationFailed("Invalid or expired session.") from exc

        # D13 §5.2: accounts are used only from registered, authorised devices.
        if session.device_id is None or session.device.status != "authorised":
            raise exceptions.AuthenticationFailed("Device is not authorised.")
        device_names.refresh(session.device, request)

        on_web = session.surface == AuthSession.Surface.FAMILY_WEB
        if ticket_session is None and on_web != (via_cookie and self._from_web(request)):
            raise exceptions.AuthenticationFailed("Invalid or expired session.")
        if on_web:
            from apps.platform.family_web import gate

            gate.check(session, request.path)

        if session.surface == AuthSession.Surface.FAMILYAI:
            # ADR 0005: only while its family session is active (C3), and only the assistant (C9).
            from apps.platform.common.exceptions import PermissionDeniedError

            from . import familyai

            try:
                familyai.check_linked(session, request.path)
            except PermissionDeniedError as exc:
                raise exceptions.AuthenticationFailed(familyai.LINK_REFUSED) from exc
            except familyai.CheckNeeded as exc:
                from apps.platform.common.exceptions import FamilyAICheckNeededError

                raise FamilyAICheckNeededError(familyai.CHECK_NEEDED) from exc
            if not familyai.may_call(request.path):
                raise exceptions.PermissionDenied("FamilyAI can't open this.")

        if via_cookie and request.method not in SAFE_METHODS:
            sent, expected = request.headers.get(CSRF_HEADER, ""), request.COOKIES.get(WEB_CSRF_COOKIE if on_web else CSRF_COOKIE, "")
            if not sent or not expected or not hmac.compare_digest(sent, expected):
                raise exceptions.PermissionDenied("This change wasn't sent from the console page. Reload and try again.")

        if ticket_session is None:
            if session.proof_key:
                proof.check(request, session)
            elif proof.required():
                # Signed in before device keys: end it, so the app signs in again with one.
                session.revoke()
                raise exceptions.AuthenticationFailed("Sign in again to keep using this device.")

        if not session.is_locked:
            idle_seconds = (timezone.now() - session.last_activity_at).total_seconds()
            timeout = idle_timeout(session)
            if idle_seconds >= timeout:
                session.lock()

        request.auth_session = session
        request.session_idle_locked = bool(session.is_locked)
        # A screen refreshing by itself is not someone using the app, so it doesn't keep the session open
        # (the family app stopped auto-locking). It still locks an idle session, above.
        quiet = request.headers.get("X-Quiet-Refresh") == "1"
        if on_web and not session.is_locked:
            gate.check_time(session, request.path, in_use=not quiet)
            if ticket_session is None:
                from apps.platform.family_web import actions

                actions.check(request, session)
        if not session.is_locked and not quiet:
            now = timezone.now()
            session.last_activity_at = now
            session.save(update_fields=["last_activity_at", "updated_at"])
            _note_device_used(session.device, now)
        return (session.account, session)

    @staticmethod
    def _from_web(request) -> bool:
        return request.headers.get(WEB_APP_HEADER) == "family_web"

    def _credential(self, request):
        """(raw token, came from the cookie, session id from a file ticket)."""
        header = authentication.get_authorization_header(request).decode("utf-8")
        if header:
            parts = header.split()
            if len(parts) != 2 or parts[0] != self.keyword:
                return None, False, None
            return parts[1], False, None
        ticket = request.GET.get("ticket")
        if ticket and request.method in SAFE_METHODS:
            session_id = proof.read_ticket(ticket, request.path)
            if session_id is None:
                raise exceptions.AuthenticationFailed("This link has expired.")
            return None, False, session_id
        cookie = request.COOKIES.get(WEB_SESSION_COOKIE if self._from_web(request) else SESSION_COOKIE)
        if cookie:
            return cookie, True, None
        return None, False, None
