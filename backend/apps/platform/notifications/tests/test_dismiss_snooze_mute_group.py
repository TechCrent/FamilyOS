"""Batch 15 (G1, G2): dismissing, snoozing and muting notices, and grouping them by record."""

import datetime

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.platform.notifications.models import Notification, NotificationDelivery, NotificationPreference
from apps.platform.notifications.services import create_notification, snooze_until


def _client(account):
    c = APIClient(SERVER_NAME="localhost")
    c.force_authenticate(account)
    return c


def _titles(c, q=""):
    return sorted(r["title"] for r in c.get(f"/api/v1/notifications/{q}").json())


@pytest.mark.django_db
def test_dismiss_hides_a_notice_undo_brings_it_back_and_ones_needing_an_answer_cant_be_dismissed(account):
    plain = create_notification(recipient=account, department="D09", title="Task done")
    ask = create_notification(recipient=account, department="D13", title="Answer me", requires_acknowledgement=True)
    c = _client(account)
    assert c.post(f"/api/v1/notifications/{plain.id}/dismiss/").status_code == 200
    assert _titles(c) == ["Answer me"]
    assert _titles(c, "?status=dismissed") == ["Task done"]
    c.post(f"/api/v1/notifications/{plain.id}/restore/")
    assert _titles(c) == ["Answer me", "Task done"]
    assert Notification.objects.get(id=plain.id).status == "read"
    assert c.post(f"/api/v1/notifications/{ask.id}/dismiss/").status_code == 400


@pytest.mark.django_db
def test_snoozed_notice_leaves_the_inbox_and_count_then_returns_unread(account):
    n = create_notification(recipient=account, department="D09", title="Later")
    c = _client(account)
    c.get(f"/api/v1/notifications/{n.id}/")  # opened: read
    r = c.post(f"/api/v1/notifications/{n.id}/snooze/", {"until": "1h"}, format="json")
    assert r.status_code == 200
    assert _titles(c) == [] and _titles(c, "?unread=true") == []
    assert _titles(c, "?snoozed=true") == ["Later"]
    # "Mark all read" leaves a snoozed one alone.
    c.post("/api/v1/notifications/read-all/", {}, format="json")
    Notification.objects.filter(id=n.id).update(snoozed_until=timezone.now() - datetime.timedelta(minutes=1))
    assert _titles(c, "?unread=true") == ["Later"]  # back, as new
    assert c.post(f"/api/v1/notifications/{n.id}/snooze/", {"until": "forever"}, format="json").status_code == 400


def test_snooze_times_follow_the_persons_time_zone():
    prefs = NotificationPreference(timezone="Africa/Accra")  # UTC+0
    at = datetime.datetime(2026, 12, 11, 15, 0, tzinfo=datetime.timezone.utc)
    assert snooze_until(prefs, "tonight", at) == datetime.datetime(2026, 12, 11, 20, 0, tzinfo=datetime.timezone.utc)
    assert snooze_until(prefs, "morning", at) == datetime.datetime(2026, 12, 12, 8, 0, tzinfo=datetime.timezone.utc)
    late = datetime.datetime(2026, 12, 11, 21, 0, tzinfo=datetime.timezone.utc)
    assert snooze_until(prefs, "tonight", late) == late + datetime.timedelta(hours=1)
    london = NotificationPreference(timezone="Europe/Berlin")  # UTC+1 in December
    assert snooze_until(london, "tonight", at) == datetime.datetime(2026, 12, 11, 19, 0, tzinfo=datetime.timezone.utc)


@pytest.mark.django_db
def test_muted_record_and_area_arrive_read_and_are_never_pushed(account):
    first = create_notification(recipient=account, department="D09", title="Roof task changed",
                                source_object_type="Task", source_object_id="t-1")
    c = _client(account)
    assert c.post("/api/v1/notifications/mutes/", {"notification_id": str(first.id), "scope": "record"}, format="json").status_code == 201
    again = create_notification(recipient=account, department="D09", title="Roof task changed again", channels=["in_app", "push"],
                                source_object_type="Task", source_object_id="t-1")
    other = create_notification(recipient=account, department="D09", title="Another task", source_object_type="Task", source_object_id="t-2")
    assert again.status == "read" and other.status == "delivered"
    assert list(NotificationDelivery.objects.filter(notification=again).values_list("status", flat=True)) == ["muted"]
    # Muting the whole area.
    c.post("/api/v1/notifications/mutes/", {"notification_id": str(other.id), "scope": "area"}, format="json")
    assert create_notification(recipient=account, department="D09", title="Any task").status == "read"
    assert create_notification(recipient=account, department="D07", title="Money").status == "delivered"
    mutes = c.get("/api/v1/notifications/mutes/").json()
    assert {m["scope"] for m in mutes} == {"record", "area"}
    assert {m["label"] for m in mutes} >= {"Roof task changed"}
    # Switching a mute off.
    area = next(m for m in mutes if m["scope"] == "area")
    c.delete(f"/api/v1/notifications/mutes/{area['id']}/")
    assert create_notification(recipient=account, department="D09", title="New task").status == "delivered"


@pytest.mark.django_db
def test_emergencies_and_security_alerts_ignore_mutes_and_cant_be_muted(account):
    c = _client(account)
    sos = create_notification(recipient=account, department="D15", title="Emergency", tag="emergencies",
                              source_object_type="Incident", source_object_id="i-1")
    assert c.post("/api/v1/notifications/mutes/", {"notification_id": str(sos.id), "scope": "area"}, format="json").status_code == 400
    calm = create_notification(recipient=account, department="D15", title="Welfare note")
    c.post("/api/v1/notifications/mutes/", {"notification_id": str(calm.id), "scope": "area"}, format="json")
    assert create_notification(recipient=account, department="D15", title="Emergency 2", tag="emergencies").status == "delivered"
    assert create_notification(recipient=account, department="D15", title="Note 2").status == "read"
    rows = {r["title"]: r for r in c.get("/api/v1/notifications/").json()}
    assert rows["Emergency"]["can_mute"] is False and rows["Welfare note"]["can_mute"] is True


@pytest.mark.django_db
def test_grouped_inbox_shows_one_row_per_record_with_a_count_and_opens_to_its_list(account):
    for i in range(3):
        create_notification(recipient=account, department="D07", title=f"Building fund update {i}",
                            source_object_type="FinancialEntity", source_object_id="fund-1")
    create_notification(recipient=account, department="D09", title="A task", source_object_type="Task", source_object_id="t-9")
    create_notification(recipient=account, department="D01", title="Welcome")
    create_notification(recipient=account, department="D01", title="Welcome back")
    c = _client(account)
    rows = c.get("/api/v1/notifications/?grouped=true").json()
    counts = {r["title"]: r["group_count"] for r in rows}
    # Notices that aren't about a record are each a group of one (found on a test phone).
    assert counts == {"Building fund update 2": 3, "A task": 1, "Welcome": 1, "Welcome back": 1}
    assert all(r["group_unread"] == 0 for r in rows if r["title"].startswith("Welcome"))
    # Paging counts groups, not notices.
    page = c.get("/api/v1/notifications/?grouped=true&page=1&page_size=10").json()
    assert page["count"] == 4
    # Opening the group: that record's notices, and marking them all read.
    group = c.get("/api/v1/notifications/?source_object_type=FinancialEntity&source_object_id=fund-1").json()
    assert len(group) == 3
    r = c.post("/api/v1/notifications/read-all/", {"source_object_type": "FinancialEntity", "source_object_id": "fund-1"}, format="json")
    assert r.json()["marked"] == 3
    assert _titles(c, "?unread=true") == ["A task", "Welcome", "Welcome back"]


@pytest.mark.django_db
def test_a_restricted_group_shows_no_count_and_not_its_record(account, family_group):
    for i in range(2):
        create_notification(recipient=account, department="D07", title=f"Secret {i}", family_group=family_group,
                            source_object_type="NoSuchRecordType", source_object_id="s-1")
    rows = _client(account).get("/api/v1/notifications/?grouped=true").json()
    assert len(rows) == 1
    # Review finding: even how many notices exist about a restricted record stays private.
    assert rows[0]["restricted"] is True and rows[0]["group_count"] == 1
    assert rows[0]["source_object_id"] == "" and rows[0]["source_object_type"] == ""
    assert "Secret" not in rows[0]["title"]
    # It can't be muted by record either.
    n = Notification.objects.filter(source_object_id="s-1").first()
    r = _client(account).post("/api/v1/notifications/mutes/", {"notification_id": str(n.id), "scope": "record"}, format="json")
    assert r.status_code == 400


@pytest.mark.django_db
def test_review_fixes_restore_snooze_open_and_group_dismiss(account):
    from apps.platform.notifications.services import acknowledge_notification

    c = _client(account)
    # Undo keeps an acknowledged notice acknowledged.
    ask = create_notification(recipient=account, department="D13", title="Read this", requires_acknowledgement=True)
    acknowledge_notification(notification=ask, account=account)
    assert c.post(f"/api/v1/notifications/{ask.id}/dismiss/").status_code == 200
    c.post(f"/api/v1/notifications/{ask.id}/restore/")
    assert Notification.objects.get(id=ask.id).status == "acknowledged"
    # Emergencies, and notices still waiting for an answer, can't be snoozed.
    sos = create_notification(recipient=account, department="D15", title="Help", tag="emergencies")
    assert c.post(f"/api/v1/notifications/{sos.id}/snooze/", {"until": "1h"}, format="json").status_code == 400
    waiting = create_notification(recipient=account, department="D13", title="Answer", requires_acknowledgement=True)
    assert c.post(f"/api/v1/notifications/{waiting.id}/snooze/", {"until": "1h"}, format="json").status_code == 400
    # Opening a snoozed notice ends the snooze.
    later = create_notification(recipient=account, department="D09", title="Later")
    c.post(f"/api/v1/notifications/{later.id}/snooze/", {"until": "1h"}, format="json")
    c.get(f"/api/v1/notifications/{later.id}/")
    assert Notification.objects.get(id=later.id).snoozed_until is None
    # A group row stays new while an older notice in it is unread, and dismisses (and restores) as a whole.
    old = create_notification(recipient=account, department="D07", title="Fund 1", source_object_type="FinancialEntity", source_object_id="f-2")
    new = create_notification(recipient=account, department="D07", title="Fund 2", source_object_type="FinancialEntity", source_object_id="f-2")
    c.get(f"/api/v1/notifications/{new.id}/")  # newest read, oldest still unread
    row = next(r for r in c.get("/api/v1/notifications/?grouped=true").json() if r["title"] == "Fund 2")
    assert row["group_count"] == 2 and row["group_unread"] == 1
    r = c.post(f"/api/v1/notifications/{new.id}/dismiss/", {"group": True}, format="json")
    assert sorted(r.json()["ids"]) == sorted([str(old.id), str(new.id)])
    assert "Fund 1" not in _titles(c) and "Fund 2" not in _titles(c)
    back = c.post(f"/api/v1/notifications/{new.id}/restore/", {"ids": r.json()["ids"] + ["not-a-uuid"]}, format="json")
    assert back.status_code == 200 and len(back.json()["ids"]) == 2
    # Archived notices can't be dismissed back into view.
    gone = create_notification(recipient=account, department="D09", title="Old")
    Notification.objects.filter(id=gone.id).update(status="archived")
    assert c.post(f"/api/v1/notifications/{gone.id}/dismiss/").status_code in (400, 403, 404)
