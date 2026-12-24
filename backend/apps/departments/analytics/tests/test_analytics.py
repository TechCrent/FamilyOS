"""D19 Phase 1 (spec §2, §10, §19, §25 business rules)."""

import datetime

import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.departments.analytics import services as an
from apps.departments.analytics.models import DatasetRun
from apps.departments.analytics.sources import REGISTRY
from apps.platform.authn.services import login_with_password
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

PASSWORD = "CorrectHorseBattery1!"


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


def _rows(result):
    return {r["label"]: r["value"] for r in result["rows"]}


@pytest.fixture
def ama(family_group):
    return _member("ama", family_group)


@pytest.fixture
def kofi(family_group):
    return _member("kofi", family_group)


@pytest.mark.django_db
def test_aggregates_never_count_what_you_cannot_see(family_group, ama, kofi):
    """§2.2, rule 3: no private record leaks through a count, even to someone
    holding every analytics and family permission."""
    from apps.departments.tasks import services as tasks

    _grant(kofi, family_group, an.PERM_ADMIN, "d01.admin", "d09.tasks.view_collective", "d14.governance.administer")
    tasks.create_task(account=ama, family_group=family_group, title="Private errand")
    tasks.create_task(account=ama, family_group=family_group, title="Another private one")
    tasks.create_task(account=kofi, family_group=family_group, title="Kofi's own")
    assert an.run(account=ama, family_group=family_group, code="d09.tasks.by_status")["total"] == 2
    kofi_view = an.run(account=kofi, family_group=family_group, code="d09.tasks.by_status")
    assert kofi_view["total"] == 1 and kofi_view["provenance"]["records_considered"] == 1


@pytest.mark.django_db
def test_small_groups_are_suppressed_and_the_total_hidden(family_group, ama):
    """Rule 16: with 3 people in one group and 1 in another, the 1 is hidden,
    and so is the total (or it could be worked out by subtraction)."""
    from apps.departments.education.services import update_profile

    people = [_member(f"p{i}", family_group) for i in range(4)]
    for p in people[:3]:
        update_profile(account=p, person=p.person, family_group=family_group,
                       changes={"current_status": "tertiary", "family_visible_sections": ["current_study"]})
    update_profile(account=people[3], person=people[3].person, family_group=family_group,
                   changes={"current_status": "vocational", "family_visible_sections": ["current_study"]})
    result = an.run(account=ama, family_group=family_group, code="d16.education.current_status")
    rows = {r["label"]: r for r in result["rows"]}
    assert rows["Tertiary"]["value"] == 3 and not rows["Tertiary"]["suppressed"]
    # Hidden groups aren't even named: Vocational (1) and Ama's own
    # "Not stated" (1) are absent, and only their number is given.
    assert set(rows) == {"Tertiary"} and "Vocational" not in str(result)
    assert result["total"] is None and result["provenance"]["suppressed_groups"] == 2


@pytest.mark.django_db
def test_busy_only_events_are_counted_but_never_named(family_group, ama, kofi):
    from apps.departments.calendars import services as cal

    calendar = cal.create_calendar(account=ama, family_group=family_group, name="Ama", category="personal")
    cal.grant_calendar_access(account=ama, calendar=calendar, recipient=kofi, level="busy")
    from django.utils import timezone

    soon = timezone.now() + datetime.timedelta(days=2)
    cal.create_event(account=ama, calendar=calendar, title="Doctor about the lump", starts_at=soon, ends_at=soon + datetime.timedelta(hours=1))
    result = an.run(account=kofi, family_group=family_group, code="d08.events.next_8_weeks")
    assert sum(r["value"] for r in result["rows"]) == 1
    assert "Doctor" not in str(result)


@pytest.mark.django_db
def test_failures_show_as_failed_not_zero(family_group, ama, monkeypatch):
    """Rule 18: an incomplete source must not look like an empty one."""
    import dataclasses

    from apps.departments.analytics import sources

    def broken(account, family_group):
        raise RuntimeError("source down")

    monkeypatch.setitem(sources.REGISTRY, "d09.tasks.by_status",
                        dataclasses.replace(sources.REGISTRY["d09.tasks.by_status"], compute=broken))
    result = an.run(account=ama, family_group=family_group, code="d09.tasks.by_status")
    assert result["status"] == "failed" and result["total"] is None and result["provenance"]["error"] == "RuntimeError"


@pytest.mark.django_db
def test_provenance_cites_the_definition_version(family_group, ama):
    result = an.run(account=ama, family_group=family_group, code="d11.documents.by_category")
    run = DatasetRun.objects.get()
    assert result["provenance"]["definition_version"] == REGISTRY["d11.documents.by_category"].version == run.definition_version
    assert result["provenance"]["kind"] == "actual" and result["provenance"]["basis"] == "Only records you are allowed to see"


@pytest.mark.django_db
def test_switching_sources_is_for_administrators_and_grants_no_data(family_group, ama, kofi):
    with pytest.raises(PermissionDeniedError):
        an.set_enabled(account=kofi, family_group=family_group, code="d09.tasks.by_status", enabled=False)
    _grant(kofi, family_group, an.PERM_ADMIN)
    an.set_enabled(account=kofi, family_group=family_group, code="d09.tasks.by_status", enabled=False)
    with pytest.raises(ValidationPlatformError):
        an.run(account=ama, family_group=family_group, code="d09.tasks.by_status")
    an.set_enabled(account=kofi, family_group=family_group, code="d09.tasks.by_status", enabled=True)
    # Runs are personal: an administrator sees only their own run history.
    an.run(account=ama, family_group=family_group, code="d09.tasks.by_status")
    assert _client("kofi", family_group).get("/api/v1/analytics/runs/").json() == []


@pytest.mark.django_db
def test_every_registered_source_runs(family_group, ama):
    from apps.platform.common.exceptions import PermissionDeniedError

    for code, source in REGISTRY.items():
        if source.scope:  # a book's own reports run inside a book (tested in test_d19_phases_3_to_5)
            continue
        if code == "d07.family.in_out":  # family-wide totals: approvers and the family manager only
            with pytest.raises(PermissionDeniedError):
                an.run(account=ama, family_group=family_group, code=code)
            continue
        result = an.run(account=ama, family_group=family_group, code=code)
        assert result["status"] == "ok", (code, result["provenance"]["error"])


@pytest.mark.django_db
def test_d01_dashboards_show_d19_datasets(family_group, ama):
    from apps.departments.dashboards.models import WidgetDefinition
    from apps.departments.dashboards.widget_data import resolve_widget_data
    from apps.departments.tasks import services as tasks

    assert WidgetDefinition.objects.filter(code="d19.tasks_by_status", data_source="d09.tasks.by_status").exists()
    tasks.create_task(account=ama, family_group=family_group, title="One")
    data = resolve_widget_data(account=ama, family_group=family_group, data_source="d09.tasks.by_status")
    assert data["value"] == 1 and data["provenance"]["records_considered"] == 1


@pytest.mark.django_db
def test_reading_datasets_does_not_rewrite_definitions(family_group, ama, django_assert_num_queries):
    """Parallel dataset requests each
    rewrote every source definition and locked SQLite. Once in step, a sync
    is a single read."""
    an.sync_sources()
    with django_assert_num_queries(1):
        an.sync_sources()


@pytest.mark.django_db
def test_other_families_get_nothing(family_group, other_family, ama):
    outsider = _member("outsider", other_family)
    with pytest.raises(PermissionDeniedError):
        an.run(account=outsider, family_group=family_group, code="d09.tasks.by_status")


@pytest.mark.django_db
def test_api_flow(family_group, ama):
    c = _client("ama", family_group)
    catalogue = c.get("/api/v1/analytics/sources/").json()
    assert catalogue["can_administer"] is False
    assert {s["code"] for s in catalogue["sources"]} == set(REGISTRY)
    r = c.get("/api/v1/analytics/datasets/d18.applications.by_status/")
    assert r.status_code == 200 and r.json()["status"] == "ok"
    assert c.get("/api/v1/analytics/datasets/nope/").status_code == 400
    assert c.get("/api/v1/analytics/runs/").json()[0]["source"] == "d18.applications.by_status"


@pytest.mark.django_db
def test_console_spending_counts_family_funds_only_even_with_a_grant(family_group, ama, monkeypatch):
    """Never one person's private figures in the console's analytics."""
    import datetime as _dt

    from apps.departments.analytics.sources import REGISTRY
    from apps.departments.finance import ledger
    from apps.departments.finance import services as fin
    from apps.departments.finance.models import FinancialEntity
    from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

    console_person = Person.objects.create(legal_name="Console", date_of_birth=_dt.date(1975, 1, 1))
    console = UserAccount.objects.create_user(username="admin", password="CorrectHorseBattery1!", person=console_person,
                                              is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=console, steward=ama.person)
    personal = FinancialEntity.objects.create(family_group=family_group, name="Ama's savings",
                                              entity_type=FinancialEntity.EntityType.PERSON, owner_person=ama.person,
                                              created_by=ama)
    family = FinancialEntity.objects.create(family_group=family_group, name="Family fund",
                                            entity_type=FinancialEntity.EntityType.FAMILY_FUND, created_by=ama)
    # As if an emergency grant had opened Ama's personal fund to the console.
    monkeypatch.setattr(fin, "visible_entities", lambda **kw: [personal, family])
    seen = []
    monkeypatch.setattr(ledger, "balances", lambda entity, **kw: seen.append(entity.name) or {})
    _, considered = REGISTRY["d07.spending.this_month"].compute(console, family_group)
    assert seen == ["Family fund"] and considered == 1
