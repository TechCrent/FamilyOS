"""Contact methods and external delivery.

Rules:
  - An email address is used only after the person proves they receive it
    (a 6-digit code, 15 minutes, 5 tries). Push tokens come from a signed-in
    device and are trusted as that person's.
  - Email is off until the person turns it on. Push is on for new accounts, but nothing is sent until their phone
    allows it and registers itself; in-app is always on.
  - External messages carry only a hint of what they are about (hints.py), never the notice's own words.
"""

from __future__ import annotations

import datetime
import hashlib
import hmac
import secrets

from django.conf import settings
from django.core.validators import validate_email
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import channels, email_design
from .models import ContactMethod, NotificationDelivery

CODE_MINUTES = 15
MAX_CODE_ATTEMPTS = 5
MAX_CONTACTS = 10
CHANNELS = ("in_app", "email", "push")
EXTERNAL = ["in_app", "email", "push"]  # for reminders and approvals people asked to hear about


def _hash(code: str) -> str:
    return hmac.new(settings.SECRET_KEY.encode(), code.encode(), hashlib.sha256).hexdigest()


def contact_dict(c: ContactMethod) -> dict:
    shown = c.address if c.kind == ContactMethod.Kind.EMAIL else f"…{c.address[-10:-1]}"
    return {"id": str(c.id), "kind": c.kind, "address": shown, "label": c.label, "verified": c.verified_at is not None,
            # A code was really sent and still works; otherwise they need to ask for one.
            "code_waiting": bool(c.code_hash and c.code_expires_at and c.code_expires_at > timezone.now()),
            "active": c.is_active, "disabled_reason": c.disabled_reason, "added": c.created_at}


def usable(account, kind: str) -> list[ContactMethod]:
    return list(ContactMethod.objects.filter(account=account, kind=kind, is_active=True, verified_at__isnull=False))


def add_email(*, account, address: str, label: str = "", send: bool = True) -> ContactMethod:
    """`send=False` keeps the address without emailing its code yet; it stays unconfirmed until they ask for one."""
    address = (address or "").strip().lower()
    try:
        validate_email(address)
    except DjangoValidationError as exc:
        raise ValidationPlatformError("Enter a valid email address.") from exc
    if ContactMethod.objects.filter(account=account, is_active=True).count() >= MAX_CONTACTS:
        raise ValidationPlatformError("You have the maximum number of contact methods. Remove one first.")
    contact, _ = ContactMethod.objects.get_or_create(account=account, kind=ContactMethod.Kind.EMAIL, address=address,
                                                     defaults={"label": label[:120]})
    if contact.verified_at and contact.is_active:
        raise ValidationPlatformError("That address is already verified.")
    contact.is_active, contact.disabled_reason, contact.label = True, "", label[:120] or contact.label
    contact.save()
    if send:
        send_code(contact)
    return contact


def send_code(contact: ContactMethod) -> None:
    if contact.kind != ContactMethod.Kind.EMAIL:
        raise ValidationPlatformError("Only email addresses are verified by code.")
    if contact.code_expires_at and contact.code_expires_at - datetime.timedelta(minutes=CODE_MINUTES - 1) > timezone.now():
        raise ValidationPlatformError("A code was just sent. Wait a minute before asking for another.")
    code = f"{secrets.randbelow(10**6):06d}"
    contact.code_hash, contact.code_attempts = _hash(code), 0
    contact.code_expires_at = timezone.now() + datetime.timedelta(minutes=CODE_MINUTES)
    contact.save(update_fields=["code_hash", "code_attempts", "code_expires_at", "updated_at"])
    try:
        circle = getattr(contact.account, "realm", "") == "outside"
        app = "Family Circle" if circle else "FamilyOS"
        channels.send_security_email(
            contact.address, "confirm your email address",
            f"Your confirmation code is {code}\n\nIt expires in {CODE_MINUTES} minutes. If you didn't add this address to "
            f"{app}, you can ignore this email; nothing will be sent to it.",
            mail=email_design.Mail(
                heading="Confirm your email address", brand="circle" if circle else "family", tone="security",
                paragraphs=[f"Enter this code in {app} to confirm this address."], code=code, code_label="Your confirmation code",
                after=[f"The code works for {CODE_MINUTES} minutes. Don't share it with anyone.",
                       f"Didn't add this address to {app}? Ignore this email. Nothing will be sent to it."],
                preheader="Confirm your email address."),
        )
    except channels.ChannelError as exc:
        # Nothing was sent: no code to enter, and no wait before trying again. The reason is in the server log.
        contact.code_hash, contact.code_expires_at = "", None
        contact.save(update_fields=["code_hash", "code_expires_at", "updated_at"])
        raise ValidationPlatformError("The email couldn't be sent. Try again in a few minutes.") from exc


def verify_email(*, account, contact_id, code: str) -> ContactMethod:
    # A wrong try is saved before the error is raised: raising inside the
    # atomic block would roll the count back (found in round 1 testing).
    wrong = False
    with transaction.atomic():
        contact = ContactMethod.objects.select_for_update().filter(id=contact_id, account=account, kind="email").first()
        if contact is None:
            raise PermissionDeniedError("Not found.")
        if contact.verified_at:
            return contact
        if not contact.code_hash or not contact.code_expires_at or contact.code_expires_at < timezone.now():
            raise ValidationPlatformError("That code has expired. Ask for a new one.")
        if contact.code_attempts >= MAX_CODE_ATTEMPTS:
            raise ValidationPlatformError("Too many wrong codes. Ask for a new one.")
        if not hmac.compare_digest(contact.code_hash, _hash((code or "").strip())):
            contact.code_attempts += 1
            contact.save(update_fields=["code_attempts", "updated_at"])
            wrong = True
        else:
            contact.verified_at, contact.code_hash, contact.code_expires_at = timezone.now(), "", None
            contact.save()
    if wrong:
        raise ValidationPlatformError("That code isn't right.")
    record_audit(department="D13", action="contact.verified", summary=f"{account.username} verified an email address",
                 actor=account, object_type="ContactMethod", object_id=str(contact.id))
    return contact


def register_push(*, account, token: str, label: str = "", app: str = "main", device=None, channel_set=0) -> ContactMethod:
    token = (token or "").strip()
    known = channel_set if isinstance(channel_set, int) and 0 <= channel_set <= 1000 else 0
    if not channels.PUSH_TOKEN_RE.match(token):
        raise ValidationPlatformError("That isn't a valid push token.")
    # A token belongs to one device; if it was registered to someone else (a
    # shared phone changed hands), it moves to the person now signed in.
    ContactMethod.objects.filter(kind=ContactMethod.Kind.PUSH, address=token).exclude(account=account).update(
        is_active=False, disabled_reason="Registered by another account on this device")
    contact, _ = ContactMethod.objects.update_or_create(
        account=account, kind=ContactMethod.Kind.PUSH, address=token,
        defaults={"label": label[:120], "app": app, "device": device, "channel_set": known, "verified_at": timezone.now(), "is_active": True, "disabled_reason": ""})
    return contact


def remove(*, account, contact_id) -> None:
    contact = ContactMethod.objects.filter(id=contact_id, account=account).first()
    if contact is None:
        raise PermissionDeniedError("Not found.")
    contact.is_active, contact.disabled_reason = False, "Removed by owner"
    contact.save(update_fields=["is_active", "disabled_reason", "updated_at"])
    record_audit(department="D13", action="contact.removed", summary=f"{account.username} removed a {contact.kind} contact",
                 actor=account, object_type="ContactMethod", object_id=str(contact.id))


def clean_channels(value) -> dict:
    if not isinstance(value, dict) or set(value) - set(CHANNELS) or not all(isinstance(v, bool) for v in value.values()):
        raise ValidationPlatformError("channels_enabled maps in_app, email and push to true or false.")
    return {**value, "in_app": True}  # in-app can't be switched off: it's the record


# --- external delivery --------------------------------------------------------------

FAMILYAI_SOURCES = {"AssistantJob", "AssistantBriefing", "AssistantReminder"}


def _is_familyais(notification) -> bool:
    """FamilyAI's own notices, and the one saying FamilyAI itself has a new version."""
    return notification.source_object_type in FAMILYAI_SOURCES or (
        notification.source_object_type == "AppUpdate" and notification.source_object_id == "familyai")


def _signed_in(phones, account) -> list[ContactMethod]:
    """Leaves out phones that were signed out or removed. One registered before phones were noted (no device) stays;
    it is noted the next time its app opens."""
    from apps.platform.authn.models import AuthSession

    live = set(AuthSession.objects.filter(account=account, is_active=True, device_id__in=[c.device_id for c in phones if c.device_id])
               .values_list("device_id", "surface"))

    def on(contact) -> bool:
        if contact.app == "web":
            from apps.platform.family_web import push as web_push

            return web_push.may_receive(contact)
        surfaces = {surface for device, surface in live if device == contact.device_id}
        return "familyai" in surfaces if contact.app == "familyai" else bool(surfaces - {"familyai"})

    return [c for c in phones if c.device_id is None or on(c)]


def push_targets(notification, prefs) -> list[ContactMethod]:
    """The phones a notice goes to. FamilyAI's own notices go to FamilyAI where it's registered (registering is its
    switch), so the same phone isn't told twice; everything else goes to the family or Circle app, if switched on."""
    phones = _signed_in(usable(notification.recipient, "push"), notification.recipient)
    if _is_familyais(notification):
        own = [c for c in phones if c.app == "familyai"]
        if own:
            return own
    # A browser is switched on by itself, in that browser.
    web = [c for c in phones if c.app == "web"]
    return web + ([c for c in phones if c.app == "main"] if prefs.channels_enabled.get("push", False) else [])



def _push_data(notification, contact) -> dict:
    """What a tap needs. FamilyAI can't look a notice up, so its own say which chat they are about."""
    data = {"notification_id": str(notification.id), "url": "/command-centre/notifications"}
    chat = (notification.metadata or {}).get("conversation")
    if contact.app == "familyai" and notification.source_object_type == "AppUpdate":
        return {**data, "update": True}
    if chat and contact.app == "familyai" and notification.source_object_type in FAMILYAI_SOURCES:
        return {**data, "conversation": str(chat)}
    page = {"AssistantBriefing": "briefing", "AssistantReminder": "reminder"}.get(notification.source_object_type)
    if page and contact.app == "familyai":
        return {**data, page: notification.source_object_id}
    return data


def queue_external(notification, channel: str, prefs) -> NotificationDelivery:
    """Record the external delivery and hand it to the worker."""
    always = channel == "email" and notification.tag == "security"  # security notices always email
    if channel == "push" and push_targets(notification, prefs):
        always = True
    if not always and not prefs.channels_enabled.get(channel, False):
        return NotificationDelivery.objects.create(notification=notification, channel=channel, status="skipped_preference")
    if not (push_targets(notification, prefs) if channel == "push" else usable(notification.recipient, channel)):
        return NotificationDelivery.objects.create(notification=notification, channel=channel, status="skipped_no_contact")
    delivery = NotificationDelivery.objects.create(notification=notification, channel=channel, status="queued")
    transaction.on_commit(lambda: _enqueue(str(delivery.id)))
    return delivery


def _enqueue(delivery_id: str) -> None:
    """Hand to the worker; if the broker is down, the 5-minute sweep
    (retry_queued_deliveries) sends it instead of the request failing."""
    from .tasks import send_external_delivery

    try:
        send_external_delivery.apply_async(args=[delivery_id], retry=False)
    except Exception:  # noqa: BLE001 - broker unavailable; the sweep will pick it up
        pass


def send_delivery(delivery: NotificationDelivery) -> NotificationDelivery:
    """Send to every usable contact of the channel. Raises ChannelError if
    nothing could be sent and a retry may help."""
    notification = delivery.notification
    subject, text = channels.safe_content(notification)
    sent, errors, retryable = [], [], False
    if delivery.channel == "push":
        from .services import get_or_create_preferences

        targets = push_targets(notification, get_or_create_preferences(account=notification.recipient))
    else:
        targets = usable(notification.recipient, delivery.channel)
    for contact in targets:
        try:
            if delivery.channel == "email":
                result = channels.send_email(contact.address, subject, text, mail=channels.safe_mail(notification))
            elif contact.app == "web":
                from apps.platform.family_web import push as web_push

                result = web_push.send(contact)
            else:
                title, preview = channels.push_content(notification, contact.app)
                result = channels.send_push(contact.address, title, preview,
                                            {**_push_data(notification, contact), **channels.locked_push(notification, contact.app)}, app=contact.app,
                                            channel=channels.android_channel(notification, contact))
            sent.append({"contact": str(contact.id), **result})
            ContactMethod.objects.filter(id=contact.id).update(last_used_at=timezone.now())
        except channels.ChannelError as exc:
            errors.append({"contact": str(contact.id), "error": str(exc)})
            if exc.permanent and delivery.channel == "push" and str(exc) == "DeviceNotRegistered":
                ContactMethod.objects.filter(id=contact.id).update(is_active=False, disabled_reason="App removed from device")
            retryable = retryable or not exc.permanent
    delivery.attempted_at = timezone.now()
    delivery.provider_response = {"sent": sent, "errors": errors}
    if sent:
        delivery.status, delivery.error = "sent", ""
    elif errors:
        delivery.status, delivery.error = ("retrying" if retryable else "failed"), "; ".join(e["error"] for e in errors)[:500]
    else:
        delivery.status = "skipped_no_contact"
    delivery.save(update_fields=["status", "error", "attempted_at", "provider_response", "updated_at"])
    if delivery.status == "retrying":
        raise channels.ChannelError(delivery.error)
    return delivery
