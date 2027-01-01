"""Outbound channels: email and push. The only code that sends anything out
of the platform.

Privacy rule: an email never carries a notification's title or body - only a fixed
hint of what it is about (hints.py) and a link back in. A phone notice says that same
hint, and for a message who sent it; one that arrives while the phone is locked says only
the locked preview ("New message"). It carries the title and
body only for family news and changes the console announced to everyone or for people who switched details on; and never for a record they may not see. Security messages (password reset, sign-in alerts) are written for external
delivery on purpose and go through send_security_email.
"""

from __future__ import annotations

import json
import logging
import re
import urllib.error
import urllib.request

from django.conf import settings
from django.core.mail import EmailMultiAlternatives

from . import email_design, email_log
from .hints import hint

logger = logging.getLogger(__name__)


PUSH_TOKEN_RE = re.compile(r"^Expo(nent)?PushToken\[[A-Za-z0-9_-]{10,200}\]$")
ADDRESS_REFUSED = "this server's IP address isn't authorised with the email service"
EXPO_URL = "https://exp.host/--/api/v2/push/send"


class ChannelError(Exception):
    """A send failed. `permanent` means retrying won't help (e.g. the device
    uninstalled the app)."""

    def __init__(self, message: str, permanent: bool = False):
        super().__init__(message)
        self.permanent = permanent


def app_url(path: str = "") -> str:
    return (getattr(settings, "WEB_APP_URL", "http://localhost:3000") or "").rstrip("/") + path


def reading_url(account) -> str:
    """Where this person reads their notices in a browser: the console for its holder, the web version for someone who
    uses it, and nothing for everyone else, whose notices are on their phone."""
    if getattr(account, "is_console_holder", False):
        return app_url("/command-centre/notifications")
    from apps.platform.family_web.models import WebPasskey, WebSettings

    if getattr(account, "realm", "family") == "outside" or not WebSettings.objects.filter(is_open=True).exists():
        return ""
    return f"{settings.FAMILY_WEB_ORIGIN}/notifications" if WebPasskey.objects.filter(account=account).exists() else ""


def safe_content(notification) -> tuple[str, str]:
    """(subject, text) safe to leave the platform."""
    mail = safe_mail(notification)
    return f"{email_design.brand(mail.brand).name}: {mail.heading}", email_design.render_text(mail)


def _restricted(notification) -> bool:
    from .services import restricted_ids

    return notification.id in restricted_ids([notification], account=notification.recipient)


def outside_words(notification) -> str:
    """The hint, or for a record they may not see (any more) only the locked preview."""
    return locked_words(notification) if _restricted(notification) else hint(notification)


def locked_words(notification) -> str:
    return (notification.locked_preview or "New notification").strip()


APP_NAMES = {"familyai": "FamilyAI"}


def push_content(notification, app: str = "main") -> tuple[str, str]:
    """(title, text) for a phone notice. Family news always says what happened; anything else does only for people who
    switched details on. Otherwise it is a hint of what it is about, and for a message who sent it and in
    which group, unless they hide that. A record the person may not see is never described, whatever their switches say: they
    get the same words as in the app's list."""
    from .models import Notification, NotificationPreference
    from .services import present

    # Set only by the family news and the console's own notices: other family notices can be about something sad.
    news = notification.tag == Notification.Tag.FAMILY and bool((notification.metadata or {}).get("family_news"))
    prefs = NotificationPreference.objects.filter(account_id=notification.recipient_id).first()
    name = push_name(notification, app)
    if news or (prefs is not None and prefs.lock_screen_details):
        shown = present(notification, restricted=_restricted(notification))
        return (shown["title"] or name)[:120], (shown["body"] or "")[:180]
    message = (notification.metadata or {}).get("message") or {}
    if message.get("sender") and (prefs is None or prefs.show_sender) and not _restricted(notification):
        where = f" in {message['group']}" if message.get("group") else ""
        return str(message["sender"])[:120], f"{message.get('says') or locked_words(notification)}{where}"[:180]
    return name, outside_words(notification)[:180]


def push_name(notification, app: str = "main") -> str:
    return APP_NAMES.get(app) or ("Family Circle" if getattr(notification.recipient, "realm", "") == "outside" else "FamilyOS")


def locked_push(notification, app: str = "main") -> dict:
    """What the phone shows instead while it is locked (the app swaps the words). Nothing for someone who switched
    details on, or for news everyone may read: those say the same either way."""
    from .models import NotificationPreference

    if (notification.metadata or {}).get("family_news") or NotificationPreference.objects.filter(
            account_id=notification.recipient_id, lock_screen_details=True).exists():
        return {}
    return {"locked_title": push_name(notification, app), "locked_text": locked_words(notification)[:180]}


def phone_words(notification, contact) -> tuple[str, str, dict]:
    """(title, text, extra data) for one phone. An app that can't swap the words safely gets the few words it may always
    show, and nothing to swap."""
    locked = locked_push(notification, contact.app)
    if locked and contact.app == "main" and CHANNEL_SET <= contact.channel_set < SWAPS_WORDS_SAFELY:
        return locked["locked_title"], locked["locked_text"], {}
    return (*push_content(notification, contact.app), locked)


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
        parts.append(ADDRESS_REFUSED)
    return ", ".join(p for p in parts if p)


_ADDRESS_RE = re.compile(r"^[^\s<>,;\"']+@[^\s<>,;\"']+$")


def clean_subject(subject: str) -> str:
    """One line, always: a line break in a subject is how a message gets a forged header added."""
    return re.sub(r"\s+", " ", str(subject or "")).strip()[:200] or "FamilyOS"


def safe_mail(notification) -> email_design.Mail:
    """The notice as an email: a hint of what it is about and a way back in, never its title or body."""
    circle = getattr(notification.recipient, "realm", "") == "outside"
    name = email_design.brand("circle" if circle else "family").name
    mail = email_design.Mail(
        heading=outside_words(notification), brand="circle" if circle else "family", preheader=f"The details are in {name}.",
        after=["For your privacy, emails only give a hint of what a notification is about.",
               "You can change how you're notified under Security in the app."])
    if url := reading_url(notification.recipient):
        mail.paragraphs = ["The details are waiting for you in the app."]
        mail.button_label, mail.button_url = f"Open {name}", url
    else:
        mail.paragraphs = [f"Open {name} on your phone to read the details."]
    return mail


def send_email(to: str, subject: str, text: str = "", *, mail: email_design.Mail | dict | None = None,
               brand: str = "family", attachments: list | None = None) -> dict:
    """Send one email: plain text and HTML together. Give `mail` (the parts of the message) to have both made in the
    shared design; with only `text`, the text is sent as written and an HTML copy of it is made."""
    from apps.departments.ops.pause import refuse_outgoing

    refuse_outgoing()  # nothing leaves while the service is paused (emergency shutdown)
    to = (to or "").strip()
    if not _ADDRESS_RE.match(to):
        logger.warning("Email not sent: the address is not a single plain address")
        raise ChannelError("bad_address", permanent=True)
    subject = clean_subject(subject)
    base = app_url()
    if mail is not None:
        mail = email_design.Mail.from_dict(mail) if isinstance(mail, dict) else mail
        plain, html = email_design.render(mail, base_url=base)
    else:
        plain, html = text, email_design.plain_to_html(text, subject=subject, base_url=base, brand_key=brand)
    try:
        message = EmailMultiAlternatives(subject=subject, body=plain, from_email=settings.DEFAULT_FROM_EMAIL, to=[to])
        message.attach_alternative(html, "text/html")
        for name, content, mimetype in attachments or []:  # (file name, content, type), e.g. a calendar invitation
            message.attach(name, content, mimetype)
        sent = message.send(fail_silently=False)
    except Exception as exc:  # noqa: BLE001 - any transport error is a failed delivery
        why = _why(exc)
        logger.warning("Email not sent: %s", why)
        email_log.record(sent=False, address_refused=ADDRESS_REFUSED in why)
        raise ChannelError(type(exc).__name__) from exc
    email_log.record(sent=bool(sent))
    if not sent:
        raise ChannelError("not_sent")
    return {"provider": "email", "backend": settings.EMAIL_BACKEND.rsplit(".", 1)[-1]}


def send_security_email(to: str, subject: str, text: str = "", *, mail: email_design.Mail | dict | None = None) -> dict:
    return send_email(to, f"FamilyOS security: {clean_subject(subject)}", text, mail=mail)


# The kind of notice each app sets up on Android, which is what lets it pop up. Without one, Android files the notice
# under "Miscellaneous", which only ever sits in the tray. Same names as in the apps' push listeners.
ANDROID_CHANNEL = {"main": "default", "familyai": "familyai-push"}
# From 0.18.0 each kind has its own sound and its own switch in the phone's settings. An app that
# hasn't said it made these gets the old one: Android drops a notice sent to a kind the app never made.
CHANNEL_SET = 1
# The family app and Circle say 2 once they can swap a notice's words safely. Those that say 1 (0.18.0 to 0.72.6) closed each
# time a notice with lock-screen words arrived while the phone was open.
SWAPS_WORDS_SAFELY = 2
ANDROID_KINDS = {"D10": "familyos-messages", "D09": "familyos-tasks", "D08": "familyos-calendar"}


def android_channel(notification, contact) -> str:
    if contact.channel_set < CHANNEL_SET:
        return ANDROID_CHANNEL.get(contact.app, "default")
    if notification.source_object_type == "AppUpdate":
        return "familyos-updates"
    if contact.app == "familyai":
        return "familyos-answers"
    if notification.tag == "security":
        return "familyos-security"
    if notification.source_object_type == "AssistantReminder":
        return "familyos-calendar"
    return ANDROID_KINDS.get(notification.department, "familyos-notices")


def send_push(token: str, title: str, body: str, data: dict | None = None, *, app: str = "main", channel: str = "") -> dict:
    from apps.departments.ops.pause import refuse_outgoing

    refuse_outgoing()  # nothing leaves while the service is paused (emergency shutdown)
    provider = (getattr(settings, "PUSH_PROVIDER", "") or "").lower()
    if provider != "expo":
        raise ChannelError("push_not_configured", permanent=True)
    payload = json.dumps({"to": token, "title": title, "body": body, "data": data or {}, "sound": "default", "priority": "high",
                          "channelId": channel or ANDROID_CHANNEL.get(app, "default")}).encode()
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
