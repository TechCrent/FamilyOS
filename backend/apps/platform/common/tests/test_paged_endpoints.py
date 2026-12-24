"""The long lists that now come in pages."""

import pytest

from apps.departments.tasks.tests.test_tasks import _client, _member
from apps.platform.notifications.models import Notification


@pytest.mark.django_db
def test_notifications_come_in_pages_and_only_your_own(family_group):
    ada = _member("ada", family_group)
    kofi = _member("kofi", family_group)
    for i in range(23):
        Notification.objects.create(recipient=ada, family_group=family_group, department="D09", title=f"Note {i}")
    Notification.objects.create(recipient=kofi, family_group=family_group, department="D09", title="Not Ada's")
    c = _client("ada", family_group)
    one = c.get("/api/v1/notifications/", {"page": 1}).json()
    three = c.get("/api/v1/notifications/", {"page": 3}).json()
    assert one["count"] == 23 and one["pages"] == 3 and len(one["results"]) == 10
    assert len(three["results"]) == 3
    seen = {n["id"] for n in one["results"]} | {n["id"] for n in three["results"]}
    assert len(seen) == 13, "no notification on two pages"
    assert "Not Ada's" not in {n["title"] for n in one["results"] + three["results"]}
    assert isinstance(c.get("/api/v1/notifications/").json(), list), "no page asked: the old answer"


@pytest.mark.django_db
def test_the_family_directory_comes_in_pages(family_group):
    for i in range(12):
        _member(f"member{i:02}", family_group)
    c = _client("member00", family_group)
    whole = c.get("/api/v1/families/members/").json()
    one = c.get("/api/v1/families/members/", {"page": 1}).json()
    two = c.get("/api/v1/families/members/", {"page": 2}).json()
    assert one["count"] == len(whole) >= 12
    by_name = sorted(whole, key=lambda m: (m["display_name"].lower(), str(m["membership_id"])))
    assert one["results"] + two["results"] == by_name[:20], "by name, no repeats"


@pytest.mark.django_db
def test_the_family_log_counts_only_what_you_may_read(family_group):
    ada = _member("ada", family_group)
    c = _client("ada", family_group)
    whole = c.get("/api/v1/audit/").json()
    paged = c.get("/api/v1/audit/", {"page": 1}).json()
    assert paged["count"] >= len(whole[:200]) and paged["results"] == whole[:10]
    assert ada  # the reader exists in the family


@pytest.mark.django_db
def test_conversations_and_documents_answer_pages(family_group):
    _member("ada", family_group)
    c = _client("ada", family_group)
    for path in ("/api/v1/messages/conversations/", "/api/v1/documents/"):
        data = c.get(path, {"page": 1}).json()
        assert set(data) == {"results", "count", "page", "pages", "page_size"}, path
        assert data["page"] == 1 and data["pages"] >= 1
