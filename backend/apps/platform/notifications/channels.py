"""Outbound channels: email and push. The only code that sends anything out
of the platform.

Privacy rule: an email never carries a notification's title or body - only its
locked preview ("Finance update") and a link back in. A phone notice carries them
only for family news and changes the console announced to everyone, or for people who switched details on; and never for a record they may not
see. Security messages (password reset, sign-in alerts) are written for external
delivery on purpose and go through send_security_email.
"""

from __future__ import annotations

import json
import logging
import re
import urllib.error
import urllib.request

from django.conf import settings
from django.core.mail import EmailMessage

from apps.platform.common.departments import DEPARTMENT_CHOICES

logger = logging.getLogger(__name__)

DEPARTMENT_NAMES = dict(DEPARTMENT_CHOICES)
PUSH_TOKEN_RE = re.compile(r"^Expo(nent)?PushToken\[[A-Za-z0-9_-]{10,200}\]$")
EXPO_URL = "https://exp.host/--/api/v2/push/send"


class ChannelError(Exception):
    """A send failed. `permanent` means retrying won't help (e.g. the device
    uninstalled the app)."""

    def __init__(self, message: str, permanent: bool = False):
        super().__init__(message)
        self.permanent = permanent


def app_url(path: str = "") -> str:
    return (getattr(settings, "WEB_APP_URL", "http://localhost:3000") or "").rstrip("/") + path


def safe_content(notification) -> tuple[str, str]:
    """(subject, text) safe to leave the platform."""
    preview = (notification.locked_preview or "New notification").strip()
    area = DEPARTMENT_NAMES.get(notification.department, "FamilyOS")
    subject = f"FamilyOS: {preview}"
    text = (
        f"You have a new notification ({area}).\n\n"
        f"Open FamilyOS to read it:\n{app_url('/command-centre/notifications')}\n\n"
        "For your privacy, details are never included in emails or phone notifications.\n"
        "You can change how you're notified under Security in the app."
    )
    return subject, text


def push_content(notification) -> tuple[str, str]:
    """(title, text) for a phone notice. Family news always says what happened; anything else does only for people who
    switched details on (Batch 12.4), and otherwise says "New notification". A record the person may not see is never
    described, whatever their switch says: they get the same words as in the app's list."""
    from .models import Notification, NotificationPreference
    from .services import present, restricted_ids

    # Set only by the family news and the console's own notices: other family notices can be about something sad.
    news = notification.tag == Notification.Tag.FAMILY and bool((notification.metadata or {}).get("family_news"))
    prefs = NotificationPreference.objects.filter(account_id=notification.recipient_id).first()
    if news or (prefs is not None and prefs.lock_screen_details):
        shown = present(notification, restricted=notification.id in restricted_ids([notification], account=notification.recipient))
        return (shown["title"] or "FamilyOS")[:120], (shown["body"] or "")[:180]
    return "FamilyOS", "New notification"


def _why(exc: Exception) -> str:
    """Why the email service refused, for the server log. Its own message can repeat the address, so only the status,
    its short code and whether it was our server's address it refused are kept."""
    response = getattr(exc, "response", None)
    status = getattr(response, "status_code", None)
    try:
        answer = response.json() if response is not None else {}
    except ValueError:
        answer = {}
    answer = answer if isinstance(answer, dict) else {}
    code = str(answer.get("code") or "")
    parts = [type(exc).__name__, f"status {status}" if status else "", f"code {code}" if re.fullmatch(r"[a-z_]{1,40}", code) else ""]
    if re.search(r"unrecogni[sz]ed IP", str(answer.get("message") or ""), re.I):
        parts.append("this server's IP address isn't authorised with the email service")
    return ", ".join(p for p in parts if p)


def send_email(to: str, subject: str, text: str, *, attachments: list | None = None) -> dict:
    from apps.departments.ops.pause import refuse_outgoing

    refuse_outgoing()  # nothing leaves while the service is paused (emergency shutdown)
    try:
        message = EmailMessage(subject=subject, body=text, from_email=settings.DEFAULT_FROM_EMAIL, to=[to])
        for name, content, mimetype in attachments or []:  # (file name, content, type), e.g. a calendar invitation
            message.attach(name, content, mimetype)
        sent = message.send(fail_silently=False)
    except Exception as exc:  # noqa: BLE001 - any transport error is a failed delivery
        logger.warning("Email not sent: %s", _why(exc))
        raise ChannelError(type(exc).__name__) from exc
    if not sent:
        raise ChannelError("not_sent")
    return {"provider": "email", "backend": settings.EMAIL_BACKEND.rsplit(".", 1)[-1]}


def send_security_email(to: str, subject: str, text: str) -> dict:
    return send_email(to, f"FamilyOS security: {subject}", text)


# The kind of notice each app sets up on Android, which is what lets it pop up. Without one, Android files the notice
# under "Miscellaneous", which only ever sits in the tray. Same names as in the apps' push listeners.
ANDROID_CHANNEL = {"main": "default", "familyai": "familyai-push"}


def send_push(token: str, title: str, body: str, data: dict | None = None, *, app: str = "main") -> dict:
    from apps.departments.ops.pause import refuse_outgoing

    refuse_outgoing()  # nothing leaves while the service is paused (emergency shutdown)
    provider = (getattr(settings, "PUSH_PROVIDER", "") or "").lower()
    if provider != "expo":
        raise ChannelError("push_not_configured", permanent=True)
    payload = json.dumps({"to": token, "title": title, "body": body, "data": data or {}, "sound": "default", "priority": "high",
                          "channelId": ANDROID_CHANNEL.get(app, "default")}).encode()
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if getattr(settings, "EXPO_ACCESS_TOKEN", ""):
        headers["Authorization"] = f"Bearer {settings.EXPO_ACCESS_TOKEN}"
    request = urllib.request.Request(EXPO_URL, data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310 - fixed https URL
            result = json.loads(response.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        raise ChannelError(f"http_{exc.code}", permanent=exc.code in (400, 401, 403)) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ChannelError(type(exc).__name__) from exc
    ticket = (result.get("data") or [{}])[0] if isinstance(result.get("data"), list) else result.get("data") or {}
    if ticket.get("status") == "error":
        reason = (ticket.get("details") or {}).get("error") or "push_error"
        raise ChannelError(reason, permanent=reason in ("DeviceNotRegistered", "InvalidCredentials"))
    return {"provider": "expo", "ticket": ticket.get("id", "")}
