"""Batch 15, G5: corrections and withdrawals link to the original, undone records leave the feed, and the feed
can be searched by words."""

import uuid
from types import SimpleNamespace

import pytest
from rest_framework.test import APIClient

from apps.platform.activity.models import ActivityEvent
from apps.platform.activity.services import hide_events_for, publish_activity_event


def _feed(account, family_group, query=""):
    client = APIClient()
    client.force_authenticate(account)
    r = client.get(f"/api/v1/activity/feed/{query}", HTTP_X_FAMILY_GROUP_ID=str(family_group.id))
    assert r.status_code == 200, r.content
    return {row["title"]: row for row in r.json()}


def _request(account, family_group):
    from apps.platform.approvals.models import ApprovalRequest

    # Events about a record need a real record the person may see (ADR 0001).
    return ApprovalRequest.objects.create(family_group=family_group, department="D01", title="Roof", requester=account)


def _event(family_group, req, title, **extra):
    return publish_activity_event(
        family_group=family_group, department="D01", event_type=extra.pop("event_type", "approval.note"),
        title=title, source_object_type="ApprovalRequest", source_object_id=str(req.id), **extra,
    )


@pytest.mark.django_db
def test_a_correction_links_both_ways(account, family_group, membership, role_assignment):
    req = _request(account, family_group)
    first = _event(family_group, req, "Meeting at 10")
    _event(family_group, req, "Meeting moved to 11", corrects=first, correction="corrected")
    rows = _feed(account, family_group)
    assert rows["Meeting at 10"]["corrected_later"]["kind"] == "corrected"
    assert rows["Meeting moved to 11"]["correction"] == "corrected"
    assert rows["Meeting moved to 11"]["corrects_id"] == str(first.id)
    # The original is never edited.
    first.refresh_from_db()
    assert first.title == "Meeting at 10" and first.correction == ""


@pytest.mark.django_db
def test_a_correction_you_cannot_see_does_not_flag_the_original(
    account, other_account, family_group, membership, role_assignment
):
    req = _request(account, family_group)
    first = _event(family_group, req, "Budget agreed")
    _event(family_group, req, "Budget withdrawn", corrects=first, correction="withdrawn", audience=[other_account])
    rows = _feed(account, family_group)
    assert "Budget withdrawn" not in rows
    assert rows["Budget agreed"]["corrected_later"] is None


@pytest.mark.django_db
def test_tasks_and_events_link_their_corrections(account, family_group, membership, role_assignment):
    from apps.departments.calendars import services as calendars
    from apps.departments.tasks import services as tasks

    task = SimpleNamespace(family_group=family_group, id=uuid.uuid4(), title="Fix gate")
    tasks._activity(task, account, "created")
    tasks._activity(task, account, "completed")
    tasks._activity(task, account, "reopened")
    reopened = ActivityEvent.objects.get(event_type="task.reopened")
    assert reopened.correction == "corrected" and reopened.corrects.event_type == "task.completed"
    tasks._activity(task, account, "cancelled")
    cancelled_task = ActivityEvent.objects.get(event_type="task.cancelled")
    assert cancelled_task.correction == "withdrawn" and cancelled_task.corrects.event_type == "task.created"

    event = SimpleNamespace(family_group=family_group, id=uuid.uuid4(), title="Picnic", details_private=False)
    calendars._activity(event, account, "added")
    calendars._activity(event, account, "rescheduled")
    moved = ActivityEvent.objects.get(event_type="event.rescheduled")
    assert moved.correction == "corrected" and moved.corrects.event_type == "event.added"
    calendars._activity(event, account, "cancelled")
    cancelled = ActivityEvent.objects.get(event_type="event.cancelled")
    # A cancellation withdraws the newest announcement: the reschedule.
    assert cancelled.correction == "withdrawn" and cancelled.corrects_id == moved.id
    # Nothing to correct: no link, no label.
    lone = SimpleNamespace(family_group=family_group, id=uuid.uuid4(), title="Lone", details_private=False)
    calendars._activity(lone, account, "cancelled")
    assert ActivityEvent.objects.get(source_object_id=str(lone.id)).correction == ""


@pytest.mark.django_db
def test_undone_records_leave_the_feed_and_words_search_it(account, family_group, membership, role_assignment):
    req = _request(account, family_group)
    _event(family_group, req, "Plumber booked", summary="Thursday morning")
    _event(family_group, req, "Gate painted")
    assert set(_feed(account, family_group, "?q=thursday")) == {"Plumber booked"}
    assert set(_feed(account, family_group, "?q=gate")) == {"Gate painted"}
    hide_events_for(source_object_type="ApprovalRequest", source_object_id=req.id)
    assert _feed(account, family_group) == {}
