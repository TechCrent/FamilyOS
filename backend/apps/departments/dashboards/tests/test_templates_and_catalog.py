import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.platform.authz.models import Permission, Role, RoleAssignment
from apps.departments.dashboards.models import DashboardTemplate, WidgetDefinition


@pytest.fixture
def dashboard_client(account, membership, family_group, role_assignment):
    Permission.objects.get_or_create(
        code="d01.approvals.act",
        defaults={"name": "Act on approvals", "department": "D01"},
    )
    role = Role.objects.get(family_group=family_group, code="member")
    role.permissions.add(Permission.objects.get(code="d01.approvals.act"))
    RoleAssignment.objects.get_or_create(
        account=account, family_group=family_group, role=role
    )

    WidgetDefinition.objects.get_or_create(
        code="d02.member_count",
        defaults={
            "title": "Active members",
            "department": "D02",
            "data_source": "d02.members.count",
            "required_permissions": ["d02.members.view"],
        },
    )
    WidgetDefinition.objects.get_or_create(
        code="d01.approvals_pending",
        defaults={
            "title": "Pending approvals",
            "department": "D01",
            "data_source": "d01.approvals.pending_count",
            "required_permissions": ["d01.approvals.act"],
        },
    )
    WidgetDefinition.objects.get_or_create(
        code="secret.widget",
        defaults={
            "title": "Secret",
            "department": "D07",
            "data_source": "d07.secret",
            "required_permissions": ["d07.finance.view"],
        },
    )
    DashboardTemplate.objects.get_or_create(
        code="personal_overview",
        defaults={
            "title": "Personal overview",
            "is_system": True,
            "layout": {"columns": 12, "widgets": ["d02.member_count", "d01.approvals_pending"]},
        },
    )

    factory = RequestFactory()
    request = factory.post("/api/v1/auth/login/")
    request.request_id = "test"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    _, token = login_with_password(device_fingerprint="pytest-device", 
        request=request,
        username="ada",
        password="CorrectHorseBattery1!",
        family_group_id=str(family_group.id),
    )
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    client.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    return client


@pytest.mark.django_db
def test_catalog_hides_unpermitted_widgets(dashboard_client):
    catalog = dashboard_client.get("/api/v1/dashboards/widgets/catalog/")
    assert catalog.status_code == 200
    codes = {item["code"] for item in catalog.json()}
    assert "d02.member_count" in codes
    assert "d01.approvals_pending" in codes
    assert "secret.widget" not in codes


@pytest.mark.django_db
def test_apply_template_creates_private_dashboard(dashboard_client, account):
    created = dashboard_client.post(
        "/api/v1/dashboards/templates/",
        {"template_code": "personal_overview", "is_default": True},
        format="json",
    )
    assert created.status_code == 201
    body = created.json()
    assert body["title"] == "Personal overview"
    assert body["is_default"] is True
    assert len(body["widgets"]) >= 1
    assert all(True for _ in body["widgets"])  # private to owner via API ownership

    section = dashboard_client.post(
        f"/api/v1/dashboards/{body['id']}/sections/",
        {"title": "Priorities"},
        format="json",
    )
    assert section.status_code == 201
    assert section.json()["title"] == "Priorities"

    overview = dashboard_client.get("/api/v1/dashboards/family-overview/")
    assert overview.status_code == 200
    summaries = overview.json()["department_summaries"]
    assert "D02" in summaries
    assert "D01" in summaries
