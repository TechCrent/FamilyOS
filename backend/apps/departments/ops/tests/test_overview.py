"""Operations overview stage 3: GET /ops/overview/ puts the status bar, the service cards with 7-day uptime, plans
and costs, and the issues list in one reply."""

import datetime
import json

import pytest
from django.utils import timezone

from apps.departments.ops import checks, costs, jobs, overview
from apps.departments.ops.models import (
    BackupRun,
    HealthSnapshot,
    JobRun,
    TechnicalIncident,
)

from .test_ops import _account, _client

URL = "/api/v1/ops/overview/"
CARD_KEYS = ["server", "database", "redis", "worker", "storage", "email", "push", "familyai", "console"]
ALL_KEYS = ["application", "runtime", "platform-keys", "database", "redis", "celery-workers", "file-storage",
            "email", "push", "familyai", "console"]

def _snap(key, status="ok", minutes_ago=1, detail=None, latency=3.0):
    snap = HealthSnapshot.objects.create(component_key=key, status=status, latency_ms=latency, detail=detail or {},
                                         environment="testing")
    HealthSnapshot.objects.filter(id=snap.id).update(created_at=timezone.now() - datetime.timedelta(minutes=minutes_ago))
    return snap


def _all_well(minutes_ago=1):
    for key in ALL_KEYS:
        _snap(key, minutes_ago=minutes_ago)


def _verified_backup(days_ago=1):
    started = timezone.now() - datetime.timedelta(days=days_ago)
    BackupRun.objects.create(kind="database", location="nightly", started_at=started, finished_at=started,
                             status="verified")


@pytest.fixture
def providers(monkeypatch, settings):
    """A family that pays for two things and has spent a little on FamilyAI."""
    settings.MONTHLY_COSTS = "Small server=6, Domain=1.25"
    settings.LOCAL_CURRENCY_RATE = ""
    monkeypatch.setattr(costs, "ai_spend", lambda: {"spent_usd": 1.84, "questions": 40, "month_end_estimate_usd": 4.1})


def _issue_keys(body):
    return [issue["key"] for issue in body["issues"]]


# ---- access ------------------------------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.phones_already_approved
def test_only_technical_operators_see_the_overview(family_group, providers):
    _all_well()
    _account("ada", family_group)
    _account("tech", family_group, staff=True)
    assert _client("ada", family_group).get(URL).status_code == 403
    r = _client("tech", family_group).get(URL)
    assert r.status_code == 200
    assert set(r.json()) == {"status", "cards", "plans", "issues"}


# ---- status bar and cards -------------------------------------------------------------------------


@pytest.mark.django_db
def test_recent_snapshots_are_used_without_running_checks(providers, monkeypatch):
    _all_well(minutes_ago=2)
    monkeypatch.setattr(checks, "run_all", lambda: pytest.fail("recent results must be reused"))
    body = overview.build()
    assert [c["key"] for c in body["cards"]] == CARD_KEYS
    assert body["status"]["overall"] == "ok"
    assert body["status"]["deployment"]["label"]
    assert body["status"]["checked_at"]


@pytest.mark.django_db
def test_without_recent_results_the_checks_run_and_are_recorded(providers, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    _all_well(minutes_ago=60)
    before = HealthSnapshot.objects.count()
    overview.build()
    assert HealthSnapshot.objects.count() > before


@pytest.mark.django_db
def test_a_card_shows_its_worst_part(providers):
    _all_well()
    _snap("platform-keys", "degraded", minutes_ago=0)
    cards = {c["key"]: c for c in overview.build()["cards"]}
    assert cards["server"]["status"] == "degraded"
    assert cards["database"]["status"] == "ok"


@pytest.mark.django_db
def test_skipped_parts_do_not_count_against_a_card_or_the_whole(providers):
    _all_well()
    _snap("redis", "skipped", minutes_ago=0)
    body = overview.build()
    cards = {c["key"]: c for c in body["cards"]}
    assert cards["redis"]["status"] == "skipped"
    assert body["status"]["overall"] == "ok"


@pytest.mark.django_db
def test_the_whole_is_the_worst_card(providers):
    _all_well()
    _snap("database", "down", minutes_ago=0)
    body = overview.build()
    assert body["status"]["overall"] == "down"
    assert body["status"]["attention"] >= 1


@pytest.mark.django_db
def test_uptime_has_one_slot_per_hour_for_seven_days(providers):
    _all_well()
    _snap("database", "down", minutes_ago=150)
    _snap("database", "ok", minutes_ago=200)
    card = next(c for c in overview.build()["cards"] if c["key"] == "database")
    slots = card["uptime"]["hours"]
    assert len(slots) == overview.UPTIME_HOURS == 7 * 24
    assert slots[-1]["status"] == "ok"
    assert "down" in {s["status"] for s in slots[-4:-1]}
    assert slots[0]["status"] is None  # no data a week ago
    assert 0 < card["uptime"]["percent"] < 100


# ---- plans and costs ----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_costs_are_the_family_s_own_list_and_what_familyai_spent(providers):
    _all_well()
    plans = overview.build()["plans"]
    assert [(r["name"], r["spent_usd"]) for r in plans["rows"]] == [("Small server", 6.0), ("Domain", 1.25), ("FamilyAI", 1.84)]
    assert plans["totals"]["spent_usd"] == 9.09 and plans["totals"]["month_end_estimate_usd"] == 11.35
    assert plans["local_currency"] is None and plans["totals"]["spent_local"] is None


@pytest.mark.django_db
def test_a_rate_adds_the_family_s_own_currency(providers, settings):
    settings.HOME_CURRENCY, settings.LOCAL_CURRENCY_RATE = "KES", "130"
    plans = overview.build()["plans"]
    assert plans["local_currency"] == "KES" and plans["rows"][0]["spent_local"] == 780.0


# ---- issues -------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_all_well_means_no_issues(providers):
    _all_well()
    _verified_backup()
    assert overview.build()["issues"] == []


@pytest.mark.django_db
def test_a_down_service_is_the_first_issue(providers):
    _all_well()
    _verified_backup()
    _snap("redis", "down", minutes_ago=0)
    issues = overview.build()["issues"]
    assert issues[0]["key"] == "card:redis" and issues[0]["severity"] == "down"
    assert "Redis" in issues[0]["title"]


@pytest.mark.django_db
def test_a_recent_outage_that_ended_is_reported_as_resolved(providers):
    _all_well()
    _verified_backup()
    _snap("database", "ok", minutes_ago=200)
    _snap("database", "down", minutes_ago=180)
    _snap("database", "down", minutes_ago=175)
    _snap("database", "ok", minutes_ago=168)
    issue = next(i for i in overview.build()["issues"] if i["key"].startswith("outage:database"))
    assert issue["severity"] == "resolved"
    assert issue["title"] == "Database was down for about 12 minutes"
    assert issue["body"] == "Working again."


@pytest.mark.django_db
def test_failed_emails_and_waiting_database_changes_are_named(providers):
    _all_well()
    _verified_backup()
    _snap("email", "degraded", minutes_ago=0, detail={"sender": "resend", "sent_24h": 39, "failed_24h": 2, "last_failed": True,
                                                      "address_refused": True})
    _snap("database", "degraded", minutes_ago=0, detail={"pending_migrations": 3})
    issues = overview.build()["issues"]
    titles = {i["key"]: i["title"] for i in issues}
    assert titles["card:email"] == "The last email didn't send"
    assert "refusing" in next(i["body"] for i in issues if i["key"] == "card:email")
    assert titles["card:database"] == "3 database changes are waiting to be applied"


@pytest.mark.django_db
def test_failed_background_jobs(providers):
    _all_well()
    _verified_backup()
    now = timezone.now()
    JobRun.objects.create(task_name="apps.x.tasks.send", status="failed", started_at=now - datetime.timedelta(hours=2))
    issue = next(i for i in overview.build()["issues"] if i["key"] == "jobs")
    assert issue["title"] == "1 background job failed last time"
    JobRun.objects.create(task_name="apps.x.tasks.send", status="succeeded", started_at=now)
    assert "jobs" not in _issue_keys(overview.build())  # it has worked since


@pytest.mark.django_db
def test_a_cost_that_cannot_be_read_is_pointed_out_and_left_out(providers, settings):
    settings.MONTHLY_COSTS = "Server=6, Domain: 1, Odd=nan, Refund=-4"
    _all_well()
    _verified_backup()
    body = overview.build()
    rows = body["plans"]["rows"]
    assert [(r["name"], r["spent_usd"], bool(r["why"])) for r in rows] == [
        ("Server", 6, False), ("Domain: 1", None, True), ("Odd=nan", None, True), ("Refund=-4", None, True), ("FamilyAI", 1.84, False)]
    assert body["plans"]["totals"]["spent_usd"] == 7.84 and body["plans"]["totals"]["at_least"] is True
    issue = next(i for i in body["issues"] if i["key"] == "costs")
    assert "Domain: 1; Odd=nan; Refund=-4" in issue["body"]


def test_a_bill_can_name_its_plan_and_a_monthly_minimum(settings):
    settings.MONTHLY_COSTS = "Server (Pro)=20+, Domain=1, (odd)=3"
    rows, unread = costs.monthly_costs()
    assert rows == [{"name": "Server", "plan": "Pro", "usd": 20.0, "at_least": True},
                    {"name": "Domain", "plan": "", "usd": 1.0, "at_least": False},
                    {"name": "(odd)", "plan": "", "usd": 3.0, "at_least": False}]
    assert unread == []


@pytest.mark.django_db
def test_one_missing_figure_hides_nothing_else(providers, settings, monkeypatch):
    def fails():
        raise RuntimeError("no such table")

    monkeypatch.setattr(costs, "ai_spend", fails)
    settings.LOCAL_CURRENCY_RATE = "130"
    found = costs.plans()
    ai = found["rows"][-1]
    assert ai["spent_usd"] is None and ai["spent_local"] is None and "couldn't be counted" in ai["why"]
    assert found["totals"]["spent_usd"] == 7.25 and found["totals"]["at_least"] is True


@pytest.mark.django_db
def test_no_verified_backup_in_a_week(providers):
    _all_well()
    assert "backups" in _issue_keys(overview.build())
    _verified_backup(days_ago=10)
    assert "backups" in _issue_keys(overview.build())
    _verified_backup(days_ago=2)
    assert "backups" not in _issue_keys(overview.build())


@pytest.mark.django_db
def test_open_incidents_only(providers):
    _all_well()
    _verified_backup()
    TechnicalIncident.objects.create(reference="INC-1", summary="Slow uploads", severity="high", status="investigating")
    TechnicalIncident.objects.create(reference="INC-2", summary="Fixed thing", severity="low", status="resolved")
    issues = [i for i in overview.build()["issues"] if i["key"].startswith("incident:")]
    assert [i["key"] for i in issues] == ["incident:INC-1"]
    assert issues[0]["severity"] == "down"


@pytest.mark.django_db
def test_the_reply_never_carries_keys(providers, settings, family_group):
    settings.ANYMAIL = {"BREVO_API_KEY": "xkeysib-secret-value"}
    settings.EMAIL_PROVIDER = "brevo"
    _all_well()
    _account("tech", family_group, staff=True)
    text = json.dumps(_client("tech", family_group).get(URL).json())
    assert "xkeysib" not in text


@pytest.mark.django_db
def test_checked_time_is_the_oldest_card_so_one_check_does_not_make_all_look_fresh(providers):
    _all_well(minutes_ago=6)
    _snap("email", minutes_ago=0)
    body = overview.build()
    cards = {c["key"]: c["checked_at"] for c in body["cards"]}
    assert body["status"]["checked_at"] == min(cards.values()) < cards["email"]


@pytest.mark.django_db
def test_only_the_old_results_are_checked_again(providers, monkeypatch):
    _all_well(minutes_ago=60)
    for key in ALL_KEYS[1:]:
        _snap(key)
    asked = []
    monkeypatch.setattr(checks, "run", lambda keys: asked.extend(keys) or [])
    overview.build()
    assert asked == ["application"]


@pytest.mark.django_db
def test_jobs_in_plain_words_with_what_is_late_or_never_ran(family_group):
    now = timezone.now()
    ago = datetime.timedelta
    health, emails = "apps.departments.ops.tasks.record_health_snapshot_task", "apps.platform.notifications.tasks.send_external_delivery"
    JobRun.objects.create(task_name=health, status="succeeded", started_at=now - ago(days=3))
    JobRun.objects.create(task_name=health, status="succeeded", started_at=now - ago(hours=1))
    JobRun.objects.create(task_name=emails, status="failed", error="TimeoutError", started_at=now - ago(minutes=2))
    JobRun.objects.create(task_name=emails, status="started", started_at=now - ago(hours=5), celery_id="cut")
    _account("tech", family_group, staff=True)
    tech = _client("tech", family_group)
    body = tech.get("/api/v1/ops/records-summary/").json()
    rows = {r["task"]: r for r in body["jobs"]}
    assert body["jobs"][0]["task"] == emails and rows[emails]["state"] == "failed" and rows[emails]["error"] == "TimeoutError"
    assert rows[health]["name"] == "Service checks" and rows[health]["state"] == "late"
    assert rows["apps.platform.notifications.tasks.archive_old_notifications"]["state"] == "never"
    assert body["database"]["waiting"] == [] and body["deployment"]["label"]
    runs = tech.get("/api/v1/ops/jobs/", {"task": emails}).json()
    assert {r["status"] for r in runs} == {"failed", "cut_off"}


@pytest.mark.django_db
def test_every_background_job_has_a_plain_name():
    from config.celery import app

    app.loader.import_default_modules()
    ours = {name.rsplit(".", 1)[-1] for name in app.tasks if name.startswith("apps.") and ".tests." not in name}
    assert ours - set(jobs.NAMES) == set()


def test_jobs_that_run_less_than_hourly_have_set_times(settings):
    """A plain wait starts again whenever the worker restarts, so daily jobs never ran between updates."""
    waits = {name for name, entry in settings.CELERY_BEAT_SCHEDULE.items()
             if isinstance(entry["schedule"], (int, float)) and entry["schedule"] > 60 * 60}
    assert waits == set()
    every = jobs._schedule()
    assert every["apps.platform.notifications.tasks.archive_old_notifications"] == datetime.timedelta(days=1)
    assert every["apps.departments.properties.tasks.property_daily_task"] == datetime.timedelta(hours=6)
    assert every["apps.departments.households.tasks.households_daily_task"] == datetime.timedelta(hours=3)
