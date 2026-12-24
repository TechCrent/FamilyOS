import pytest

from apps.platform.activity.models import ActivityEvent
from apps.platform.activity.services import publish_activity_event
from apps.platform.audit.models import AuditRecord
from apps.platform.notifications.models import Notification
from apps.platform.notifications.services import create_notification


@pytest.mark.django_db
def test_activity_audit_and_notifications_are_distinct(
    account, family_group, membership
):
    event = publish_activity_event(
        family_group=family_group,
        department="D02",
        event_type="member.added",
        title="Member added",
        actor=account,
        create_audit=True,
    )
    notification = create_notification(
        recipient=account,
        department="D02",
        title="Member added",
        family_group=family_group,
        activity_event=event,
    )
    assert ActivityEvent.objects.count() == 1
    assert AuditRecord.objects.count() >= 1
    assert Notification.objects.count() == 1
    assert notification.activity_event_id == event.id
    assert event.audit_record_id is not None
    assert event.id != event.audit_record_id != notification.id
