"""Undo just-created simple records.

A task, an event or a contact created a moment ago can be undone for 10 seconds by whoever created it.
The create response carries a signed token naming the record and the person; nothing else can be
undone this way, since bigger things have their own reversal rules.
"""

import datetime

from django.core import signing
from django.utils import timezone

from apps.platform.common.exceptions import ValidationPlatformError

WINDOW = datetime.timedelta(seconds=10)
GRACE = datetime.timedelta(seconds=5)  # for a slow network between the tap and the server
_SALT = "fos.undo.v1"

# kind -> (app label, model, field naming who created it)
KINDS = {
    "task": ("tasks", "Task", "created_by"),
    "event": ("calendars", "Event", "owner"),
    "contact": ("contacts", "ContactRecord", "created_by"),
}


def token_for(account, kind: str, obj) -> str:
    return signing.dumps({"k": kind, "i": str(obj.pk), "a": str(account.pk)}, salt=_SALT)


def undo(*, account, token: str) -> str:
    from django.apps import apps

    try:
        data = signing.loads(token, salt=_SALT, max_age=(WINDOW + GRACE).total_seconds())
    except signing.SignatureExpired as exc:
        raise ValidationPlatformError("Too late to undo. You can still delete it from its page.") from exc
    except signing.BadSignature as exc:
        raise ValidationPlatformError("That can't be undone.") from exc
    if data.get("a") != str(account.pk) or data.get("k") not in KINDS:
        raise ValidationPlatformError("That can't be undone.")
    label, model, by = KINDS[data["k"]]
    obj = apps.get_model(label, model).objects.filter(pk=data["i"]).first()
    if obj is None:
        return data["k"]  # already gone
    if str(getattr(obj, f"{by}_id", "")) != str(account.pk) or obj.created_at < timezone.now() - WINDOW - GRACE:
        raise ValidationPlatformError("That can't be undone.")
    if data["k"] == "event" and obj.invitations.exists():
        # People were already invited and told; that's undone from the event's page, where they're told again.
        raise ValidationPlatformError("People were already invited. Cancel the event from its page instead.")
    from apps.platform.notifications.models import Notification

    gone = [obj.pk]
    if data["k"] == "task":  # the subtasks written with it go too
        gone += list(obj.subtasks.values_list("pk", flat=True))
    # Anyone already told about it (an assignee) has the notice withdrawn, so no link leads nowhere.
    Notification.objects.filter(source_object_id__in=[str(pk) for pk in gone]).delete()
    # It never happened: its activity leaves every feed.
    from apps.platform.activity.services import hide_events_for

    for pk in gone:
        hide_events_for(source_object_type=model, source_object_id=pk)
    if data["k"] == "contact":
        # Contacts keep their history: archived, as the contacts area does, not deleted.
        obj.is_archived, obj.archived_at, obj.archive_reason = True, timezone.now(), "Undone just after adding"
        obj.save(update_fields=["is_archived", "archived_at", "archive_reason", "updated_at"])
    else:
        obj.delete()
    return data["k"]
