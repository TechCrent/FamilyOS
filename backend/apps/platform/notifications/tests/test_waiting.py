"""Notices held for later stay out of sight until their time, and one that fails never stops the others."""

import datetime

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.departments.dashboards.widget_data import notifications_unread
from apps.platform.notifications import tasks
from apps.platform.notifications.models import Notification

pytestmark = pytest.mark.django_db
S = Notification.Status


def _notice(account, family_group, title, minutes, status=S.PENDING):
    return Notification.objects.create(recipient=account, family_group=family_group, department="D01", title=title, status=status, channels=["in_app"],
                                       scheduled_for=timezone.now() + datetime.timedelta(minutes=minutes))


def test_a_waiting_notice_is_not_listed_counted_or_read_early(account, membership, family_group):
    later = _notice(account, family_group, "Later", 60)
    client = APIClient()
    client.force_authenticate(account)
    head = {"HTTP_X_FAMILY_GROUP_ID": str(family_group.id)}
    assert client.get("/api/v1/notifications/", **head).json() == []
    assert notifications_unread(account=account, family_group=family_group, config=None)["value"] == 0
    client.get(f"/api/v1/notifications/{later.id}/", **head)
    client.post("/api/v1/notifications/read-all/", {}, format="json", **head)
    later.refresh_from_db()
    assert later.status == S.PENDING, "opened early, it must still come"
    Notification.objects.filter(id=later.id).update(scheduled_for=timezone.now() - datetime.timedelta(minutes=1))
    assert tasks.deliver_due_notifications() == 1
    assert [n["title"] for n in client.get("/api/v1/notifications/", **head).json()] == ["Later"]
    assert notifications_unread(account=account, family_group=family_group, config=None)["value"] == 1


def test_one_failed_notice_does_not_stop_the_rest_and_is_tried_again(account, membership, family_group, monkeypatch):
    bad, good = _notice(account, family_group, "Bad", -2), _notice(account, family_group, "Good", -1)
    real = tasks.deliver_notification

    def deliver(n):
        if n.pk == bad.pk:
            raise RuntimeError("no")
        return real(n)

    monkeypatch.setattr(tasks, "deliver_notification", deliver)
    assert tasks.deliver_due_notifications() == 1
    good.refresh_from_db()
    bad.refresh_from_db()
    assert (good.status, bad.status) == (S.DELIVERED, S.PENDING)
    monkeypatch.setattr(tasks, "deliver_notification", real)
    assert tasks.deliver_due_notifications() == 1
