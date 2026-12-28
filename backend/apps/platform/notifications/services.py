"""Notification delivery foundations.

Recipient rules for unresolved cases are deferred.
Intelligent escalation (Batch 9) is deferred.
"""

from __future__ import annotations

import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.utils import timezone

from apps.platform.common.text import shortened

from .models import Notification, NotificationDelivery, NotificationPreference


CHANNEL_ADAPTERS = {
    "in_app": "apps.platform.notifications.adapters.in_app",
}


def get_or_create_preferences(*, account) -> NotificationPreference:
    prefs, _ = NotificationPreference.objects.get_or_create(
        account=account,
        defaults={
            "channels_enabled": {
                "in_app": True,
                "email": False,
                # On from the start only where the server sends phone notices; the phone still asks each person first.
                "push": bool(getattr(settings, "PUSH_PROVIDER", "")),
                "sms": False,
            }
        },
    )
    return prefs


VOTE_SOURCES = {"Proposal", "Election", "Vote", "FamilyVote", "Ballot"}
SECURITY_SOURCES = {"PrivateAccessRequest", "EmergencyAccessGrant", "AuthSession", "RegisteredDevice", "UserAccount",
                    "ConsoleOffice", "AssistedRecovery"}
EMERGENCY_SOURCES = {"Incident", "EmergencyIncident", "SafeguardingConcern"}


def tag_for(*, department: str, title: str, priority: str = "", source_object_type: str = "") -> str:
    """The tag a notification gets when its sender doesn't choose one (§7).

    Family: about the family as a whole (governance notices, family-wide changes).
    Private: just for you, about your own things. That's the default.
    """
    T = Notification.Tag
    words = (title or "").lower()
    if source_object_type == "ApprovalRequest":
        return T.APPROVALS
    if source_object_type in VOTE_SOURCES or "vote" in words or "voting" in words or "ballot" in words or "nomination" in words:
        return T.VOTES
    if source_object_type in EMERGENCY_SOURCES or (department == "D15" and priority == Notification.Priority.URGENT):
        return T.EMERGENCIES
    if source_object_type in SECURITY_SOURCES or department == "D13":
        return T.SECURITY
    if "mentioned you" in words:
        return T.MENTIONS
    if department == "D14":
        return T.FAMILY
    return T.PRIVATE


def create_notification(
    *,
    recipient,
    department: str,
    title: str,
    body: str = "",
    family_group=None,
    priority: str = Notification.Priority.NORMAL,
    requires_acknowledgement: bool = False,
    scheduled_for=None,
    channels: list[str] | None = None,
    locked_preview: str = "New notification",
    activity_event=None,
    source_object_type: str = "",
    source_object_id: str = "",
    metadata: dict | None = None,
    tag: str = "",
    app: str = "",
    dedupe: bool = False,
    opens: tuple | None = None,
) -> Notification:
    """`opens` is the (type, id) of a record a tap should open when the notice isn't itself about that record: it is
    only offered to someone who can open it, and never hides the notice. `app` is "circle" for a notice about a Family Circle account; anything sent to a Circle
    account is always "circle"."""
    from apps.platform.audit.context import note_told

    # Automatic notices (scheduled jobs, retries) pass dedupe=True: the same one to the same person within
    # 10 minutes is sent once (Batch 9.7). Anything a person did, a new message or a notice that needs an
    # answer is always sent.
    if dedupe and not requires_acknowledgement:
        same = Notification.objects.filter(recipient=recipient, title=title, body=body, source_object_type=source_object_type,
                                           source_object_id=source_object_id, created_at__gte=timezone.now() - DUPLICATE_WINDOW)
        if existing := same.order_by("-created_at").first():
            note_told(existing)
            return existing
    # Every notice also goes to the phone. The person's own phone-notification switch, quiet hours
    # and mutes still decide whether it's sent.
    channels = list(channels or ["in_app", "push"])
    # The console's security and urgent alerts also go by email (develop-readiness R4), so they aren't missed
    # while nobody is looking at the screen. The console's own email settings still decide whether it's sent.
    if getattr(recipient, "is_console_holder", False) and (str(tag) == "security" or str(priority) in ("high", "urgent")) \
            and "email" not in channels:
        channels.append("email")
    tag = tag or tag_for(department=department, title=title, priority=priority, source_object_type=source_object_type)
    # Security notices (new sign-ins, lockouts, recovery) go to every confirmed email of anyone, whatever their
    # settings. A caller that already emailed directly says so in metadata.
    if str(tag) == "security" and "email" not in channels and not (metadata or {}).get("emailed_directly"):
        channels.append("email")
    if getattr(recipient, "realm", "family") == "outside":
        app = Notification.App.CIRCLE
    notification = Notification.objects.create(
        app=app or Notification.App.FAMILY,
        tag=tag,
        family_group=family_group,
        recipient=recipient,
        department=department,
        title=shortened(title),
        body=body,
        locked_preview=shortened(locked_preview),
        priority=priority,
        requires_acknowledgement=requires_acknowledgement,
        scheduled_for=scheduled_for,
        channels=channels,
        activity_event=activity_event,
        source_object_type=source_object_type,
        source_object_id=str(source_object_id) if source_object_id else "",
        metadata={**(metadata or {}), **({"opens": {"type": opens[0], "id": str(opens[1])}} if opens and opens[1] else {})},
        status=Notification.Status.PENDING,
    )
    note_told(notification)
    if scheduled_for is None or scheduled_for <= timezone.now():
        deliver_notification(notification)
    return notification


def save_zone(*, account, zone) -> str:
    """The person's own time zone, told by the phone or browser they're using, for quiet hours, reminders and the times
    they say to FamilyAI."""
    from apps.platform.common.exceptions import ValidationPlatformError

    try:
        ZoneInfo(str(zone or ""))
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise ValidationPlatformError("That isn't a time zone.") from exc
    prefs = get_or_create_preferences(account=account)
    if prefs.timezone != zone:
        prefs.timezone = zone
        prefs.save(update_fields=["timezone", "updated_at"])
    return prefs.timezone


def _local_zone(prefs: NotificationPreference):
    try:
        return ZoneInfo(prefs.timezone or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def in_quiet_hours(prefs: NotificationPreference, at: datetime.datetime) -> bool:
    """True if `at` falls inside the recipient's quiet window, in their time zone.

    The window may cross midnight (e.g. 22:00-07:00). The end time is exclusive.
    """
    if not (prefs.quiet_hours_enabled and prefs.quiet_hours_start and prefs.quiet_hours_end):
        return False
    start, end = prefs.quiet_hours_start, prefs.quiet_hours_end
    if start == end:
        return False
    local = at.astimezone(_local_zone(prefs)).time().replace(tzinfo=None)
    if start < end:
        return start <= local < end
    return local >= start or local < end


def quiet_hours_end_after(prefs: NotificationPreference, at: datetime.datetime) -> datetime.datetime:
    """The next moment the quiet window ends, after `at` (returned in UTC)."""
    zone = _local_zone(prefs)
    local = at.astimezone(zone)
    candidate = local.replace(
        hour=prefs.quiet_hours_end.hour,
        minute=prefs.quiet_hours_end.minute,
        second=0,
        microsecond=0,
    )
    if candidate <= local:
        candidate += datetime.timedelta(days=1)
    return candidate.astimezone(datetime.timezone.utc)


def breaks_quiet_hours(notification: Notification) -> bool:
    return notification.tag in (Notification.Tag.EMERGENCIES, Notification.Tag.SECURITY)


def can_be_muted(notification: Notification) -> bool:
    """Welfare emergencies and security alerts always get through (Batch 9.5), so they can't be muted."""
    return not breaks_quiet_hours(notification)


def is_muted(notification: Notification) -> bool:
    from .models import NotificationMute

    if not can_be_muted(notification):
        return False
    mutes = NotificationMute.objects.filter(account_id=notification.recipient_id, department=notification.department)
    area = mutes.filter(scope=NotificationMute.Scope.AREA)
    if notification.source_object_type and notification.source_object_id:
        record = mutes.filter(scope=NotificationMute.Scope.RECORD, source_object_type=notification.source_object_type,
                              source_object_id=notification.source_object_id)
        return area.exists() or record.exists()
    return area.exists()


SNOOZE_CHOICES = ("1h", "tonight", "morning")


def snooze_until(prefs: NotificationPreference, choice: str, at: datetime.datetime | None = None) -> datetime.datetime:
    """When a snoozed notice comes back: in an hour, tonight at 20:00, or tomorrow at 08:00, in the
    person's own time zone (returned in UTC). "Tonight" after 20:00 means in an hour."""
    from apps.platform.common.exceptions import ValidationPlatformError

    at = at or timezone.now()
    if choice not in SNOOZE_CHOICES:
        raise ValidationPlatformError("Snooze for 1 hour, until tonight or until tomorrow morning.")
    if choice == "1h":
        return at + datetime.timedelta(hours=1)
    local = at.astimezone(_local_zone(prefs))
    if choice == "tonight":
        target = local.replace(hour=20, minute=0, second=0, microsecond=0)
        if target <= local:
            return at + datetime.timedelta(hours=1)
    else:
        target = (local + datetime.timedelta(days=1)).replace(hour=8, minute=0, second=0, microsecond=0)
    return target.astimezone(datetime.timezone.utc)


DUPLICATE_WINDOW = datetime.timedelta(minutes=10)


def _newer_in_chat(notification: Notification) -> bool:
    if notification.scheduled_for is None or notification.source_object_type != "Conversation" or notification.requires_acknowledgement:
        return False
    return Notification.objects.filter(recipient=notification.recipient, source_object_type="Conversation",
                                       source_object_id=notification.source_object_id, created_at__gt=notification.created_at).exists()


def _over_by(notification: Notification, at: datetime.datetime) -> bool:
    """What a reminder is about will already have started by then."""
    starts = (notification.metadata or {}).get("starts_at")
    return bool(starts) and datetime.datetime.fromisoformat(starts) <= at


def deliver_notification(notification: Notification) -> Notification:
    prefs = get_or_create_preferences(account=notification.recipient)
    now = timezone.now()

    # Quiet hours hold everything until the window ends, except welfare emergencies and security alerts
    # (sign-in from a new device, account locked): Batch 9.5. The scheduled task sends the rest then.
    # A reminder the person set for themselves still comes 10 minutes before and at its time.
    quietly = False
    if not breaks_quiet_hours(notification) and not (notification.metadata or {}).get("through_quiet") and in_quiet_hours(prefs, now):
        ends = quiet_hours_end_after(prefs, now)
        if not _over_by(notification, ends):
            notification.status = Notification.Status.PENDING
            notification.scheduled_for = ends
            notification.save(update_fields=["status", "scheduled_for", "updated_at"])
            return notification
        quietly = True  # "in 2 hours" would be wrong by then: it goes in the list now, without a sound

    if is_muted(notification):
        # Muted (Batch 15, G1): it lands in the inbox already read, and is never pushed or emailed.
        NotificationDelivery.objects.create(notification=notification, channel="in_app", status="muted")
        notification.status = Notification.Status.READ
        notification.read_at = notification.delivered_at = now
        notification.save(update_fields=["status", "read_at", "delivered_at", "updated_at"])
        return notification

    delivered_any = False
    for channel in notification.channels:
        if quietly and channel != "in_app":
            NotificationDelivery.objects.create(notification=notification, channel=channel, status="skipped_quiet")
            continue
        if channel == "push" and _newer_in_chat(notification):
            # A night's messages held by quiet hours: the phone gets one notice per chat in the morning, not one each.
            NotificationDelivery.objects.create(notification=notification, channel=channel, status="skipped_newer")
            continue
        if channel in ("email", "push"):
            # Real external delivery (round 1): queued for the
            # worker only if the person turned the channel on and has a
            # verified contact; what it may say is decided in channels.py.
            from .contacts import queue_external

            delivered_any = queue_external(notification, channel, prefs).status == "queued" or delivered_any
            continue
        enabled = prefs.channels_enabled.get(channel, channel == "in_app")
        if not enabled:
            NotificationDelivery.objects.create(
                notification=notification,
                channel=channel,
                status="skipped_preference",
            )
            continue
        NotificationDelivery.objects.create(
            notification=notification,
            channel=channel,
            status="delivered",
        )
        delivered_any = True

    if delivered_any:
        notification.status = Notification.Status.DELIVERED
        notification.delivered_at = now
    else:
        notification.status = Notification.Status.NOT_DELIVERED
        notification.delivered_at = None
    notification.save(update_fields=["status", "delivered_at", "updated_at"])
    return notification


def acknowledge_notification(*, notification: Notification, account) -> Notification:
    if notification.recipient_id != account.id:
        from apps.platform.common.exceptions import PermissionDeniedError

        raise PermissionDeniedError("You cannot acknowledge another user's notification.")
    if not notification.requires_acknowledgement:
        from apps.platform.common.exceptions import ValidationPlatformError

        raise ValidationPlatformError("This notification does not require acknowledgement.")
    notification.status = Notification.Status.ACKNOWLEDGED
    notification.acknowledged_at = timezone.now()
    notification.save(update_fields=["status", "acknowledged_at", "updated_at"])
    from apps.departments.messaging.features import acknowledge_from_notification

    acknowledge_from_notification(notification, account)
    return notification

RESTRICTED_TITLE = "Restricted notification"


def restricted_ids(notifications, *, account) -> set:
    """Ids of notifications whose source record the recipient may no longer see.

    Permissions are rechecked on every read (D01 v1.0 §16.3): if access to the
    underlying record was revoked, the notification's text is masked rather
    than shown. Notifications with no source record, or none in a family
    context, are not affected.
    """
    from .about import visible_ids

    groups: dict = {}
    for n in notifications:
        if n.family_group_id and n.source_object_type and n.source_object_id:
            key = (n.family_group_id, n.source_object_type)
            groups.setdefault(key, []).append(n)
    restricted = set()
    for (_, object_type), items in groups.items():
        visible = visible_ids(account=account, family_group=items[0].family_group, kind=object_type,
                              ids=[n.source_object_id for n in items])
        restricted.update(n.id for n in items if n.source_object_id not in visible)
    return restricted


def present(notification: Notification, *, restricted: bool) -> dict:
    """How D01 presents a notification. Restricted ones keep their status and
    priority but hide title, body and source reference."""
    if restricted:
        return {
            "title": notification.locked_preview or RESTRICTED_TITLE,
            "body": "",
            "source_object_type": "",
            "source_object_id": "",
            "metadata": {},
            "restricted": True,
        }
    return {
        "title": notification.title,
        "body": notification.body,
        "source_object_type": notification.source_object_type,
        "source_object_id": notification.source_object_id,
        "metadata": notification.metadata,
        # It says itself that there is nothing to open yet, so a tap leads nowhere, on older apps too.
        "restricted": bool((notification.metadata or {}).get("opens_nothing")),
    }
