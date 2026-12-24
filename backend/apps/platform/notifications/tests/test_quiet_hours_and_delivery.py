"""D01 v1.0 reconciliation defects D-2 and D-3 (notifications)."""

import datetime
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone

from apps.platform.notifications.models import Notification, NotificationDelivery
from apps.platform.notifications.services import (
    create_notification,
    get_or_create_preferences,
    in_quiet_hours,
)
from apps.platform.notifications.tasks import deliver_due_notifications


def _prefs(account, start, end, tz="UTC", enabled=True):
    prefs = get_or_create_preferences(account=account)
    prefs.quiet_hours_enabled = enabled
    prefs.quiet_hours_start = start
    prefs.quiet_hours_end = end
    prefs.timezone = tz
    prefs.save()
    return prefs


def _at(hour, minute=0, tz="UTC"):
    return datetime.datetime(2026, 11, 9, hour, minute, tzinfo=ZoneInfo(tz))


@pytest.mark.django_db
def test_quiet_hours_window_is_respected(account):
    prefs = _prefs(account, datetime.time(22, 0), datetime.time(7, 0))
    assert in_quiet_hours(prefs, _at(23, 30))       # inside, before midnight
    assert in_quiet_hours(prefs, _at(3, 0))         # inside, after midnight
    assert not in_quiet_hours(prefs, _at(12, 0))    # outside
    assert not in_quiet_hours(prefs, _at(7, 0))     # end is exclusive


@pytest.mark.django_db
def test_quiet_hours_use_the_users_time_zone(account):
    prefs = _prefs(account, datetime.time(22, 0), datetime.time(7, 0), tz="Africa/Accra")
    # 23:00 in Accra (UTC+0) is quiet; 23:00 New York time is 04:00 UTC, also quiet.
    assert in_quiet_hours(prefs, _at(23, 0, "Africa/Accra"))
    prefs.timezone = "America/New_York"
    prefs.save()
    # 12:00 UTC is 07:00/08:00 in New York: not quiet.
    assert not in_quiet_hours(prefs, _at(12, 0))


@pytest.mark.django_db
def test_disabled_quiet_hours_never_suppress(account):
    prefs = _prefs(account, datetime.time(0, 0), datetime.time(23, 59), enabled=False)
    assert not in_quiet_hours(prefs, _at(12, 0))


@pytest.mark.django_db
def test_notification_outside_quiet_hours_is_delivered_now(account):
    now = timezone.now().astimezone(ZoneInfo("UTC"))
    start = (now + datetime.timedelta(hours=6)).time().replace(second=0, microsecond=0)
    end = (now + datetime.timedelta(hours=7)).time().replace(second=0, microsecond=0)
    _prefs(account, start, end)
    n = create_notification(recipient=account, department="D01", title="hello")
    assert n.status == Notification.Status.DELIVERED
    assert NotificationDelivery.objects.get(notification=n, channel="in_app").status == "delivered"


@pytest.mark.django_db
def test_quiet_hours_hold_then_deliver_after_window(account):
    now = timezone.now().astimezone(ZoneInfo("UTC"))
    start = (now - datetime.timedelta(minutes=30)).time().replace(second=0, microsecond=0)
    end = (now + datetime.timedelta(minutes=30)).time().replace(second=0, microsecond=0)
    _prefs(account, start, end)

    n = create_notification(recipient=account, department="D01", title="later")
    n.refresh_from_db()
    # Held, not falsely marked delivered.
    assert n.status == Notification.Status.PENDING
    assert n.scheduled_for is not None and n.scheduled_for > now
    assert not NotificationDelivery.objects.filter(notification=n, status="delivered").exists()

    # Once the window has passed, the scheduled task delivers it.
    Notification.objects.filter(id=n.id).update(scheduled_for=now - datetime.timedelta(minutes=1))
    prefs = get_or_create_preferences(account=account)
    prefs.quiet_hours_enabled = False
    prefs.save()
    assert deliver_due_notifications() == 1
    n.refresh_from_db()
    assert n.status == Notification.Status.DELIVERED


@pytest.mark.django_db
def test_urgent_bypasses_quiet_hours(account):
    _prefs(account, datetime.time(0, 0), datetime.time(23, 59))
    n = create_notification(
        recipient=account, department="D13", title="security", priority=Notification.Priority.URGENT
    )
    assert n.status == Notification.Status.DELIVERED


@pytest.mark.django_db
def test_not_marked_delivered_when_every_channel_is_disabled(account):
    prefs = get_or_create_preferences(account=account)
    prefs.channels_enabled = {"in_app": False}
    prefs.save()
    n = create_notification(recipient=account, department="D01", title="nowhere")
    n.refresh_from_db()
    assert n.status == Notification.Status.NOT_DELIVERED
    assert n.delivered_at is None


@pytest.mark.django_db
def test_due_notification_task_is_scheduled():
    from django.conf import settings

    schedule = settings.CELERY_BEAT_SCHEDULE
    tasks = {entry["task"] for entry in schedule.values()}
    assert "apps.platform.notifications.tasks.deliver_due_notifications" in tasks
