import pytest

from apps.platform.activity.services import publish_activity_event
from apps.platform.common.text import TITLE_MAX, shortened
from apps.platform.notifications.services import create_notification


def test_only_what_is_too_long_is_cut():
    assert shortened("Roof") == "Roof" and shortened("") == "" and shortened("a" * TITLE_MAX) == "a" * TITLE_MAX
    assert len(shortened("a" * 300)) == TITLE_MAX and shortened("a" * 300).endswith("…")


@pytest.mark.django_db
def test_a_long_name_never_stops_the_activity_or_the_notice(account, family_group, membership):
    title = "New event: " + "T" * 255
    event = publish_activity_event(family_group=family_group, department="D04", event_type="event.created", title=title)
    notice = create_notification(recipient=account, family_group=family_group, department="D04", title=title, locked_preview=title)
    assert {len(event.title), len(notice.title), len(notice.locked_preview)} == {TITLE_MAX}
