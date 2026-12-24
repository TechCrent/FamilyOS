"""Batch 9, alerts and escalation: approvals that wait, quiet hours that
only welfare emergencies and security alerts break, no duplicate notices, 90-day archiving, and push shown as
"coming soon" until it's set up."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.documents.tests.test_documents import _client, _member
from apps.platform.approvals.escalation import escalate_waiting
from apps.platform.approvals.models import ApprovalAssignment, ApprovalRequest
from apps.platform.notifications.models import Notification
from apps.platform.notifications.services import create_notification, get_or_create_preferences
from apps.platform.notifications.tasks import archive_old_notifications


@pytest.fixture
def people(family_group):
    return {n: _member(n, family_group) for n in ("ama", "kofi", "esi")}


def _request(family_group, requester, approvers, hours_ago):
    req = ApprovalRequest.objects.create(family_group=family_group, department="D07", title="Release GHS 500 for repairs",
                                         status=ApprovalRequest.Status.SUBMITTED, requester=requester)
    ApprovalRequest.objects.filter(id=req.id).update(created_at=timezone.now() - datetime.timedelta(hours=hours_ago))
    for a in approvers:
        ApprovalAssignment.objects.create(request=req, assignee=a, is_active=True)
    return req


def _told(req):
    return list(Notification.objects.filter(source_object_type="ApprovalRequest", source_object_id=str(req.id))
                .values_list("recipient__username", flat=True))


@pytest.mark.django_db
def test_a_waiting_approval_reminds_approvers_then_tells_the_manager_and_never_repeats(family_group, people):
    from apps.platform.identity.models import Person, UserAccount

    console = UserAccount.objects.create_user(username="console", password="x" * 12,
                                              person=Person.objects.create(legal_name="Console", date_of_birth=datetime.date(1980, 1, 1)), is_console_holder=True)
    fresh = _request(family_group, people["ama"], [people["kofi"]], hours_ago=10)
    req = _request(family_group, people["ama"], [people["kofi"], people["esi"]], hours_ago=50)
    escalate_waiting()
    assert sorted(_told(req)) == ["esi", "kofi"] and _told(fresh) == []  # 48 h: the approvers, not the requester
    escalate_waiting()
    assert sorted(_told(req)) == ["esi", "kofi"]  # not again
    ApprovalRequest.objects.filter(id=req.id).update(created_at=timezone.now() - datetime.timedelta(hours=73))
    escalate_waiting()
    assert "console" not in _told(req)  # step 1 went out just now: the manager waits a day after it
    escalate_waiting(now=timezone.now() + datetime.timedelta(hours=25)); escalate_waiting(now=timezone.now() + datetime.timedelta(hours=26))
    told = _told(req)
    assert sorted(told) == ["console", "esi", "kofi"]  # 72 h: the family manager, once; two steps at most
    note = Notification.objects.get(recipient=console, source_object_id=str(req.id))
    assert "Waiting on" in note.body and note.locked_preview == "Approval waiting"
    assert console.is_console_holder


@pytest.mark.django_db
def test_quiet_hours_hold_everything_but_emergencies_and_security(family_group, people):
    ama = people["ama"]
    prefs = get_or_create_preferences(account=ama)
    now = timezone.localtime()
    prefs.quiet_hours_enabled = True
    prefs.quiet_hours_start = (now - datetime.timedelta(hours=1)).time().replace(second=0, microsecond=0)
    prefs.quiet_hours_end = (now + datetime.timedelta(hours=1)).time().replace(second=0, microsecond=0)
    prefs.timezone = str(timezone.get_current_timezone())
    prefs.save()
    urgent_task = create_notification(recipient=ama, department="D09", title="Urgent task", priority=Notification.Priority.URGENT,
                                      family_group=family_group, source_object_type="Task", source_object_id="1")
    emergency = create_notification(recipient=ama, department="D15", title="Welfare emergency", priority=Notification.Priority.URGENT,
                                    family_group=family_group, source_object_type="WelfareCase", source_object_id="2")
    security = create_notification(recipient=ama, department="D13", title="Sign-in from a new device", family_group=family_group,
                                   source_object_type="RegisteredDevice", source_object_id="3")
    assert urgent_task.status == Notification.Status.PENDING and urgent_task.scheduled_for  # waits, even urgent
    assert emergency.status == Notification.Status.DELIVERED and security.status == Notification.Status.DELIVERED


@pytest.mark.django_db
def test_the_same_notice_within_ten_minutes_is_sent_once(family_group, people):
    ama = people["ama"]
    a = create_notification(recipient=ama, department="D10", title="New message from Kofi in Siblings",
                            family_group=family_group, source_object_type="Task", source_object_id="t1", dedupe=True)
    b = create_notification(recipient=ama, department="D10", title="New message from Kofi in Siblings",
                            family_group=family_group, source_object_type="Task", source_object_id="t1", dedupe=True)
    assert a.id == b.id and Notification.objects.filter(recipient=ama).count() == 1
    # Without dedupe (a person's action, a new message) both are sent.
    x = create_notification(recipient=ama, department="D10", title="New message from Kofi", family_group=family_group,
                            source_object_type="Conversation", source_object_id="c1")
    y = create_notification(recipient=ama, department="D10", title="New message from Kofi", family_group=family_group,
                            source_object_type="Conversation", source_object_id="c1")
    assert x.id != y.id
    Notification.objects.filter(id=a.id).update(created_at=timezone.now() - datetime.timedelta(minutes=11))
    c = create_notification(recipient=ama, department="D10", title="New message from Kofi in Siblings",
                            family_group=family_group, source_object_type="Task", source_object_id="t1", dedupe=True)
    assert c.id != a.id


@pytest.mark.django_db
def test_notices_older_than_ninety_days_are_archived_out_of_the_inbox(family_group, people):
    ama = people["ama"]
    old = create_notification(recipient=ama, department="D09", title="Old", family_group=family_group)
    new = create_notification(recipient=ama, department="D09", title="New", family_group=family_group)
    Notification.objects.filter(id=old.id).update(created_at=timezone.now() - datetime.timedelta(days=91))
    assert archive_old_notifications() == 1
    rows = _client("ama", family_group).get("/api/v1/notifications/").json()
    rows = rows["results"] if isinstance(rows, dict) else rows
    ids = {r["id"] for r in rows}
    assert str(new.id) in ids and str(old.id) not in ids
    assert Notification.objects.get(id=old.id).status == Notification.Status.ARCHIVED  # kept, not deleted


@pytest.mark.django_db
def test_push_is_coming_soon_until_set_up(family_group, people, settings):
    app = _client("ama", family_group)
    settings.PUSH_PROVIDER = ""
    assert app.get("/api/v1/notifications/push-status/").json() == {"available": False}
    settings.PUSH_PROVIDER = "expo"
    assert app.get("/api/v1/notifications/push-status/").json() == {"available": True}
    # The delivery history is the console's only.
    assert app.get("/api/v1/notifications/deliveries/").status_code == 403
