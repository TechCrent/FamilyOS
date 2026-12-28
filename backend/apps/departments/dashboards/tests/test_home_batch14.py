"""Batch 14: D19 reports and KPIs as Home widgets, and plain-rule
suggestions on Home that say why they're shown and can be dismissed."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.analytics import reports as rep
from apps.departments.calendars import services as cal
from apps.departments.dashboards import home
from apps.departments.finance.tests.test_finance_phase2 import _client, _member
from apps.departments.tasks import services as tasks
from apps.departments.welfare.models import EmergencyContact


@pytest.fixture
def people(family_group):
    return {n: _member(n, family_group) for n in ("ama", "kofi")}


def _report(account, family_group, title="Tasks"):
    return rep.create_definition(account=account, family_group=family_group, title=title, source_codes=["d09.tasks.by_status"])


def _keys(account, family_group):
    return [s["key"] for s in home.suggestions(account=account, family_group=family_group)]


@pytest.mark.django_db
def test_a_saved_report_on_home_shows_its_latest_run_and_opens_the_report(family_group, people):
    ama, kofi = people["ama"], people["kofi"]
    d = _report(ama, family_group)
    c = _client("ama", family_group)
    r = c.post("/api/v1/dashboards/home/widgets/", {"kind": "report", "id": str(d.id)}, format="json")
    assert r.status_code == 201, r.content
    c.post("/api/v1/dashboards/home/widgets/", {"kind": "report", "id": str(d.id)}, format="json")  # twice is still once
    rows = c.get("/api/v1/dashboards/home/widgets/").json()
    assert len(rows) == 1 and rows[0]["data"]["status"] == "not_run"
    assert rows[0]["data"]["open"] == {"kind": "report", "id": str(d.id)}
    rep.run_report(account=ama, family_group=family_group, definition_id=d.id)
    data = c.get("/api/v1/dashboards/home/widgets/").json()[0]["data"]
    assert data["status"] == "ok" and data["figures"][0]["title"] and data["ran_at"]
    # Someone else can't put Ama's report on their Home.
    k = _client("kofi", family_group).post("/api/v1/dashboards/home/widgets/", {"kind": "report", "id": str(d.id)}, format="json")
    assert k.status_code == 404
    assert home.home_widgets(account=kofi, family_group=family_group) == []
    # Deleting the report takes it off Home.
    rep.delete_definition(account=ama, family_group=family_group, definition_id=d.id)
    assert c.get("/api/v1/dashboards/home/widgets/").json() == []


@pytest.mark.django_db
def test_a_kpi_on_home_is_judged_by_d19_and_can_be_taken_off(family_group, people):
    ama = people["ama"]
    kpi = rep.create_kpi(account=ama, family_group=family_group, title="Few open tasks", source_code="d09.tasks.by_status",
                         target="10", direction="at_most")
    home.add_home_widget(account=ama, family_group=family_group, kind="kpi", item_id=kpi.id)
    [row] = home.home_widgets(account=ama, family_group=family_group)
    assert row["kind"] == "kpi" and row["data"]["status"] in {"met", "missed", "unavailable"} and row["data"]["target"] == "10.0000"
    c = _client("ama", family_group)
    assert c.delete(f"/api/v1/dashboards/home/widgets/?kind=kpi&id={kpi.id}").status_code == 204
    assert home.home_widgets(account=ama, family_group=family_group) == []


@pytest.mark.django_db
def test_your_late_task_is_suggested_with_why_and_stays_dismissed_until_the_date_changes(family_group, people):
    ama, kofi = people["ama"], people["kofi"]
    today = timezone.localdate()
    t = tasks.create_task(account=ama, family_group=family_group, title="Renew the car tax", assignee=ama,
                          due_date=today - datetime.timedelta(days=1))
    tasks.create_task(account=kofi, family_group=family_group, title="Kofi's own", assignee=kofi, due_date=today)
    found = [s for s in home.suggestions(account=ama, family_group=family_group) if s["kind"] == "deadline"]
    assert [s["title"] for s in found] == ["Renew the car tax"]  # never someone else's task
    assert found[0]["why"] == "Accepted, was due yesterday." and found[0]["open"] == {"kind": "task", "id": str(t.id)}
    c = _client("ama", family_group)
    assert c.post("/api/v1/dashboards/home/suggestions/dismiss/", {"key": found[0]["key"]}, format="json").status_code == 204
    assert found[0]["key"] not in _keys(ama, family_group)
    t.due_date = today + datetime.timedelta(days=1)  # a new due date is a new reminder
    t.save(update_fields=["due_date"])
    again = [s for s in c.get("/api/v1/dashboards/home/suggestions/").json() if s["kind"] == "deadline"]
    assert again and again[0]["why"] == "Accepted, due tomorrow."


@pytest.mark.django_db
def test_a_missing_emergency_contact_is_suggested_until_one_is_added(family_group, people):
    ama = people["ama"]
    assert "missing:emergency-contact" in _keys(ama, family_group)
    EmergencyContact.objects.create(person=ama.person, name="Kofi", phone="+233200000000")
    assert "missing:emergency-contact" not in _keys(ama, family_group)


@pytest.mark.django_db
def test_two_of_your_events_overlapping_are_suggested_as_a_clash(family_group, people):
    ama = people["ama"]
    mine = cal.create_calendar(account=ama, family_group=family_group, name="Mine", category="personal")
    start = timezone.now().replace(microsecond=0) + datetime.timedelta(days=2)
    cal.create_event(account=ama, calendar=mine, title="Dentist", starts_at=start, ends_at=start + datetime.timedelta(hours=1))
    cal.create_event(account=ama, calendar=mine, title="School run", starts_at=start + datetime.timedelta(minutes=30),
                     ends_at=start + datetime.timedelta(hours=2))
    cal.create_event(account=ama, calendar=mine, title="Later", starts_at=start + datetime.timedelta(hours=3),
                     ends_at=start + datetime.timedelta(hours=4))
    clashes = [s for s in home.suggestions(account=ama, family_group=family_group) if s["kind"] == "clash"]
    assert [s["title"] for s in clashes] == ["Dentist and School run overlap"]
    assert clashes[0]["why"].startswith("Both are in your calendar")
    assert home.suggestions(account=people["kofi"], family_group=family_group) == [
        s for s in home.suggestions(account=people["kofi"], family_group=family_group) if s["kind"] != "clash"]


@pytest.mark.django_db
def test_home_is_for_family_members_only(family_group, people):
    from apps.platform.common.exceptions import PermissionDeniedError
    from apps.platform.identity.models import Person, UserAccount

    stranger = UserAccount.objects.create_user(username="stranger", password="x-Long-Passw0rd!",
                                               person=Person.objects.create(legal_name="S", date_of_birth=datetime.date(1990, 1, 1)))
    with pytest.raises(PermissionDeniedError):
        home.suggestions(account=stranger, family_group=family_group)
    with pytest.raises(PermissionDeniedError):
        home.home_widgets(account=stranger, family_group=family_group)


def _shown(account, family_group, task):
    row = next((s for s in home.suggestions(account=account, family_group=family_group) if s["open"].get("id") == str(task.id)), None)
    return (row["tone"], row["why"]) if row else None


@pytest.mark.django_db
def test_a_tasks_colour_and_words_follow_its_status(family_group, people):
    from apps.departments.tasks.models import Task

    ama, kofi = people["ama"], people["kofi"]
    today = timezone.localdate()
    tomorrow = today + datetime.timedelta(days=1)
    t = tasks.create_task(account=kofi, family_group=family_group, title="Paint the gate", assignee=ama, due_date=tomorrow)
    see = lambda: _shown(ama, family_group, t)  # noqa: E731
    assert see() == ("neutral", "Waiting for you to accept, due tomorrow.")
    tasks.perform_action(account=ama, task=t, action="accept")
    assert see() == ("warning", "Accepted, due tomorrow.")
    for status, words in (("in_progress", "In progress"), ("on_hold", "On hold"), ("blocked", "Blocked"), ("under_review", "Waiting for review")):
        Task.objects.filter(id=t.id).update(status=status)
        assert see() == ("warning", f"{words}, due tomorrow.")
    # Overdue is red whatever the status.
    yesterday = today - datetime.timedelta(days=1)
    for status in ("assigned", "on_hold", "under_review"):
        Task.objects.filter(id=t.id).update(status=status, due_date=yesterday)
        assert see()[0] == "danger" and see()[1].endswith(", was due yesterday.")
    # Finished: green until the end of that day.
    Task.objects.filter(id=t.id).update(status="completed", completed_at=timezone.now())
    assert see() == ("success", "Finished today.")
    Task.objects.filter(id=t.id).update(completed_at=timezone.now() - datetime.timedelta(days=1))
    assert see() is None


@pytest.mark.django_db
def test_old_late_tasks_dont_crowd_out_new_deadlines_and_rejected_ones_are_left_out(family_group, people):
    from apps.departments.tasks.models import Task

    ama = people["ama"]
    today = timezone.localdate()
    for n in range(5):
        tasks.create_task(account=ama, family_group=family_group, title=f"Old {n}", assignee=ama,
                          due_date=today - datetime.timedelta(days=30 + n))
    tasks.create_task(account=ama, family_group=family_group, title="Due today", assignee=ama, due_date=today)
    gone = tasks.create_task(account=ama, family_group=family_group, title="Rejected one", assignee=ama, due_date=today)
    Task.objects.filter(id=gone.id).update(status="rejected")
    titles = [s["title"] for s in home.suggestions(account=ama, family_group=family_group) if s["kind"] == "deadline"]
    assert "Due today" in titles and "Rejected one" not in titles and len(titles) == 4  # 3 late + 1 due


@pytest.mark.django_db
def test_only_suggestion_keys_can_be_dismissed(family_group, people):
    from apps.platform.common.exceptions import ValidationPlatformError

    with pytest.raises(ValidationPlatformError):
        home.dismiss(account=people["ama"], family_group=family_group, key="anything-at-all")
    home.dismiss(account=people["ama"], family_group=family_group, key="missing:emergency-contact")
    assert "missing:emergency-contact" not in _keys(people["ama"], family_group)
