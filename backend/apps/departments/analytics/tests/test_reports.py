"""D19 Phase 2 (spec §5–§7, §19, §25): private reports, immutable runs, KPIs, CSV."""

import csv
import dataclasses
import datetime
import io

import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.departments.analytics import services as an
from apps.departments.analytics.models import ReportDefinition, ReportRun
from apps.departments.analytics.sources import REGISTRY
from apps.platform.authn.services import login_with_password
from apps.platform.common.exceptions import PermissionDeniedError

PASSWORD = "CorrectHorseBattery1!"
SECRET = "Ama private report"


def _member(username, family_group):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    person = Person.objects.create(legal_name=username.title(), date_of_birth=datetime.date(1985, 1, 1))
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _grant(account, family_group, *codes):
    from apps.platform.authz.models import Permission, Role, RoleAssignment

    role = Role.objects.create(family_group=family_group, code=f"r-{account.username}-{codes[0]}", name="r", department="D19")
    for code in codes:
        role.permissions.add(Permission.objects.get_or_create(code=code, defaults={"name": code, "department": "D19"})[0])
    RoleAssignment.objects.create(account=account, family_group=family_group, role=role)


def _client(username, family_group):
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(request=request, username=username, password=PASSWORD,
                                   device_fingerprint=f"{username}-d", family_group_id=str(family_group.id))
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return c


def _patch_compute(monkeypatch, code, fn):
    from apps.departments.analytics import sources

    monkeypatch.setitem(sources.REGISTRY, code, dataclasses.replace(sources.REGISTRY[code], compute=fn))


def _hidden(response, secret=SECRET):
    assert response.status_code == 404
    assert secret not in response.content.decode()


@pytest.fixture
def ama(family_group):
    return _member("ama", family_group)


@pytest.fixture
def kofi(family_group):
    return _member("kofi", family_group)


@pytest.mark.django_db
def test_templates_copy_existing_sources(family_group, ama):
    c = _client("ama", family_group)
    listed = c.get("/api/v1/analytics/templates/").json()
    by_code = {item["code"]: item for item in listed}
    assert "operational" in by_code and "education_status" in by_code
    for item in listed:
        assert item["source_codes"]
        assert set(item["source_codes"]) <= set(REGISTRY)
    created = c.post("/api/v1/analytics/reports/", {"template": "operational"}, format="json")
    assert created.status_code == 201
    body = created.json()
    assert body["title"] == "Operational snapshot"
    assert body["source_codes"] == ["d09.tasks.by_status", "d09.tasks.overdue", "d08.events.next_8_weeks"]
    assert c.post("/api/v1/analytics/reports/", {"template": "no-such-template"}, format="json").status_code == 400
    assert c.post("/api/v1/analytics/reports/", {"title": "X", "source_codes": ["not.a.source"]}, format="json").status_code == 400


@pytest.mark.django_db
def test_report_run_is_invisible_to_another_member(family_group, ama, kofi):
    """A run is private. User B gets 404, including on export, and the title is not echoed."""
    ama_c = _client("ama", family_group)
    created = ama_c.post("/api/v1/analytics/reports/", {"title": SECRET, "source_codes": ["d09.tasks.by_status"]}, format="json")
    report_id = created.json()["id"]
    run_id = ama_c.post(f"/api/v1/analytics/reports/{report_id}/run/").json()["id"]
    kofi_c = _client("kofi", family_group)
    assert SECRET not in kofi_c.get("/api/v1/analytics/reports/").content.decode()
    _hidden(kofi_c.get(f"/api/v1/analytics/reports/{report_id}/"))
    _hidden(kofi_c.get(f"/api/v1/analytics/reports/{report_id}/runs/"))
    _hidden(kofi_c.post(f"/api/v1/analytics/reports/{report_id}/run/"))
    _hidden(kofi_c.get(f"/api/v1/analytics/runs/{run_id}/"))
    _hidden(kofi_c.get(f"/api/v1/analytics/runs/{run_id}/export/"))


@pytest.mark.django_db
def test_failed_source_is_not_shown_as_zero(family_group, ama, monkeypatch):
    """A source that raises is failed, with empty rows. It is not a zero and not a missed target."""

    def broken(account, family_group):
        raise RuntimeError("source down")

    c = _client("ama", family_group)
    created = c.post(
        "/api/v1/analytics/reports/",
        {"title": "Broken", "source_codes": ["d09.tasks.by_status", "d11.documents.by_category"]},
        format="json",
    )
    _patch_compute(monkeypatch, "d09.tasks.by_status", broken)
    run = c.post(f"/api/v1/analytics/reports/{created.json()['id']}/run/").json()
    assert run["status"] == "partial"
    by_source = {row["source"]: row for row in run["results"]}
    failed = by_source["d09.tasks.by_status"]
    assert failed["status"] == "failed" and failed["rows"] == [] and failed["error"] == "RuntimeError"
    assert failed["total"] is None
    assert by_source["d11.documents.by_category"]["status"] == "ok"
    exported = c.get(f"/api/v1/analytics/runs/{run['id']}/export/").json()["csv"]
    table = list(csv.reader(io.StringIO(exported)))
    failed_row = next(row for row in table if row and row[0] == "d09.tasks.by_status")
    assert failed_row[1] == "failed" and failed_row[3] == ""

    alone = c.post("/api/v1/analytics/reports/", {"title": "Only broken", "source_codes": ["d09.tasks.by_status"]}, format="json")
    assert c.post(f"/api/v1/analytics/reports/{alone.json()['id']}/run/").json()["status"] == "failed"

    kpi = c.post(
        "/api/v1/analytics/kpis/",
        {"title": "Tasks", "source_code": "d09.tasks.by_status", "target": "1", "direction": "at_least"},
        format="json",
    )
    judged = c.post(f"/api/v1/analytics/kpis/{kpi.json()['id']}/evaluate/").json()
    assert judged["status"] == "failed" and judged["value"] is None and judged["met"] is None
    assert judged["decides"] is False and judged["status"] != "missed"


@pytest.mark.django_db
def test_suppressed_sensitive_data_is_not_a_target_miss(family_group, ama):
    """Rule 16: with a hidden group, the target is not judged. A partial sum is not a miss."""
    from apps.departments.education.services import update_profile

    people = [_member(f"p{i}", family_group) for i in range(4)]
    for person in people[:3]:
        update_profile(account=person, person=person.person, family_group=family_group,
                       changes={"current_status": "tertiary", "family_visible_sections": ["current_study"]})
    update_profile(account=people[3], person=people[3].person, family_group=family_group,
                   changes={"current_status": "vocational", "family_visible_sections": ["current_study"]})
    c = _client("ama", family_group)
    # 100 is above the visible group of 3. Comparing that partial sum would say "missed".
    kpi = c.post(
        "/api/v1/analytics/kpis/",
        {"title": "Studying", "source_code": "d16.education.current_status", "target": "100", "direction": "at_least"},
        format="json",
    )
    judged = c.post(f"/api/v1/analytics/kpis/{kpi.json()['id']}/evaluate/").json()
    assert judged["status"] == "unavailable"
    assert judged["met"] is None and judged["value"] is None
    assert judged["suppressed_groups"] > 0 and judged["decides"] is False
    assert judged["status"] != "missed"


@pytest.mark.django_db
def test_missing_a_target_creates_nothing(family_group, ama):
    from apps.departments.tasks.models import Task

    before = Task.objects.count()
    c = _client("ama", family_group)
    kpi = c.post(
        "/api/v1/analytics/kpis/",
        {"title": "No overdue work", "source_code": "d09.tasks.overdue", "target": "1", "direction": "at_least"},
        format="json",
    )
    judged = c.post(f"/api/v1/analytics/kpis/{kpi.json()['id']}/evaluate/").json()
    assert judged["status"] == "missed" and judged["met"] is False and judged["value"] == 0
    assert judged["decides"] is False
    assert Task.objects.count() == before


@pytest.mark.django_db
def test_csv_prefixes_formula_cells(family_group, ama, monkeypatch):
    def labelled(account, family_group):
        return [("=HYPERLINK()", 1), ("+cmd", 2), ("-1", 3), ("@sum", 4), ("Open", 5), ("Refund", -2)], 6

    c = _client("ama", family_group)
    created = c.post("/api/v1/analytics/reports/", {"title": "Formula", "source_codes": ["d09.tasks.by_status"]}, format="json")
    _patch_compute(monkeypatch, "d09.tasks.by_status", labelled)
    run = c.post(f"/api/v1/analytics/reports/{created.json()['id']}/run/").json()
    text = c.get(f"/api/v1/analytics/runs/{run['id']}/export/").json()["csv"]
    rows = list(csv.reader(io.StringIO(text)))
    header = {row[0]: row[1] for row in rows if len(row) >= 2 and row[0] in {"title", "generated_at", "definition_versions", "notice"}}
    assert header["notice"] == "Derived figures. Not an authoritative record."
    assert header["title"] == "Formula" and header["generated_at"]
    assert "d09.tasks.by_status v" in header["definition_versions"]
    labels = {row[2]: row for row in rows if row and row[0] == "d09.tasks.by_status" and row[1] == "ok"}
    assert labels["'=HYPERLINK()"][3] == "1"
    assert labels["'+cmd"][3] == "2"
    assert labels["'-1"][3] == "3"
    assert labels["'@sum"][3] == "4"
    assert labels["Open"][3] == "5"
    assert labels["Refund"][3] == "'-2"


@pytest.mark.django_db
def test_editing_definition_does_not_change_an_old_run(family_group, ama):
    c = _client("ama", family_group)
    created = c.post("/api/v1/analytics/reports/", {"title": "Before", "source_codes": ["d09.tasks.by_status"]}, format="json")
    report_id = created.json()["id"]
    first = c.post(f"/api/v1/analytics/reports/{report_id}/run/").json()
    edited = c.patch(
        f"/api/v1/analytics/reports/{report_id}/",
        {"title": "After", "source_codes": ["d11.documents.by_category"]},
        format="json",
    )
    assert edited.status_code == 200 and edited.json()["title"] == "After"
    second = c.post(f"/api/v1/analytics/reports/{report_id}/run/").json()
    listed = c.get(f"/api/v1/analytics/reports/{report_id}/runs/").json()
    assert [item["id"] for item in listed] == [second["id"], first["id"]]
    kept = c.get(f"/api/v1/analytics/runs/{first['id']}/").json()
    assert kept["snapshot"]["title"] == "Before"
    assert kept["snapshot"]["source_codes"] == ["d09.tasks.by_status"]
    assert kept["snapshot"]["definition_versions"]["d09.tasks.by_status"] == REGISTRY["d09.tasks.by_status"].version
    assert second["snapshot"]["title"] == "After"
    assert second["snapshot"]["source_codes"] == ["d11.documents.by_category"]
    stored = ReportRun.objects.get(id=first["id"])
    assert stored.snapshot["title"] == "Before" and stored.snapshot["source_codes"] == ["d09.tasks.by_status"]

    ReportDefinition.objects.get(id=report_id).delete()
    stored.refresh_from_db()
    assert stored.definition_id is None and stored.snapshot["title"] == "Before"
    assert c.get(f"/api/v1/analytics/reports/{report_id}/runs/").status_code == 404
    assert c.get(f"/api/v1/analytics/runs/{first['id']}/").json()["snapshot"]["title"] == "Before"


@pytest.mark.django_db
def test_analytics_admin_does_not_see_another_users_report(family_group, ama, kofi):
    """d19.analytics.administer switches sources. It does not open someone else's report or KPI."""
    ama_c = _client("ama", family_group)
    created = ama_c.post("/api/v1/analytics/reports/", {"title": SECRET, "source_codes": ["d09.tasks.overdue"]}, format="json")
    report_id = created.json()["id"]
    run_id = ama_c.post(f"/api/v1/analytics/reports/{report_id}/run/").json()["id"]
    kpi = ama_c.post(
        "/api/v1/analytics/kpis/",
        {"title": SECRET, "source_code": "d09.tasks.overdue", "target": "1", "direction": "at_most"},
        format="json",
    ).json()
    _grant(kofi, family_group, an.PERM_ADMIN)
    kofi_c = _client("kofi", family_group)
    assert kofi_c.get("/api/v1/analytics/reports/").json() == []
    assert kofi_c.get("/api/v1/analytics/kpis/").json() == []
    _hidden(kofi_c.get(f"/api/v1/analytics/reports/{report_id}/"))
    _hidden(kofi_c.patch(f"/api/v1/analytics/reports/{report_id}/", {"title": "Taken"}, format="json"))
    _hidden(kofi_c.get(f"/api/v1/analytics/reports/{report_id}/runs/"))
    _hidden(kofi_c.get(f"/api/v1/analytics/runs/{run_id}/"))
    _hidden(kofi_c.get(f"/api/v1/analytics/runs/{run_id}/export/"))
    _hidden(kofi_c.post(f"/api/v1/analytics/kpis/{kpi['id']}/evaluate/"))


@pytest.mark.django_db
def test_disabled_source_is_skipped(family_group, ama, kofi, monkeypatch):
    def boom(account, family_group):
        raise RuntimeError("should not run")

    _grant(kofi, family_group, an.PERM_ADMIN)
    an.set_enabled(account=kofi, family_group=family_group, code="d09.tasks.by_status", enabled=False)
    _patch_compute(monkeypatch, "d09.tasks.by_status", boom)
    c = _client("ama", family_group)
    created = c.post(
        "/api/v1/analytics/reports/",
        {"title": "Mixed", "source_codes": ["d09.tasks.by_status", "d11.documents.by_category"]},
        format="json",
    )
    run = c.post(f"/api/v1/analytics/reports/{created.json()['id']}/run/").json()
    by_source = {row["source"]: row for row in run["results"]}
    skipped = by_source["d09.tasks.by_status"]
    assert run["status"] == "ok"
    assert skipped["status"] == "skipped" and skipped["rows"] == [] and skipped["total"] is None
    assert skipped["error"] is None
    assert by_source["d11.documents.by_category"]["status"] == "ok"

    kpi = c.post(
        "/api/v1/analytics/kpis/",
        {"title": "Off", "source_code": "d09.tasks.by_status", "target": "0", "direction": "at_least"},
        format="json",
    )
    judged = c.post(f"/api/v1/analytics/kpis/{kpi.json()['id']}/evaluate/").json()
    assert judged["status"] == "unavailable" and judged["met"] is None and judged["value"] is None


@pytest.mark.django_db
def test_same_sources_recompute_for_each_viewer(family_group, ama, kofi):
    """The same template is not a shared snapshot. Each owner gets their own rows."""
    from apps.departments.tasks import services as tasks

    tasks.create_task(account=ama, family_group=family_group, title="Ama one")
    tasks.create_task(account=ama, family_group=family_group, title="Ama two")
    tasks.create_task(account=kofi, family_group=family_group, title="Kofi one")

    def total_for(username):
        client = _client(username, family_group)
        created = client.post("/api/v1/analytics/reports/", {"template": "tasks_by_status"}, format="json")
        run = client.post(f"/api/v1/analytics/reports/{created.json()['id']}/run/").json()
        return run["results"][0]["total"]

    assert total_for("ama") == 2
    assert total_for("kofi") == 1


@pytest.mark.django_db
def test_other_families_get_nothing(family_group, other_family, ama):
    outsider = _member("outsider", other_family)
    c = _client("ama", family_group)
    created = c.post("/api/v1/analytics/reports/", {"title": SECRET, "source_codes": ["d18.applications.by_status"]}, format="json")
    report_id = created.json()["id"]
    run_id = c.post(f"/api/v1/analytics/reports/{report_id}/run/").json()["id"]
    other = _client("outsider", other_family)
    _hidden(other.get(f"/api/v1/analytics/runs/{run_id}/"))
    _hidden(other.get(f"/api/v1/analytics/runs/{run_id}/export/"))
    _hidden(other.get(f"/api/v1/analytics/reports/{report_id}/"))
    from apps.departments.analytics import reports as report_services

    with pytest.raises(PermissionDeniedError):
        report_services.run_report(account=outsider, family_group=family_group, definition_id=report_id)
