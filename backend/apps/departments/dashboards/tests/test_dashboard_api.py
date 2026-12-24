import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.departments.dashboards.models import WidgetDefinition


@pytest.fixture
def api_client(account, membership, family_group, role_assignment):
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
def test_dashboard_api_crud(api_client, family_group):
    WidgetDefinition.objects.create(
        code="d02.member_count",
        title="Members",
        department="D02",
        data_source="d02.members.count",
    )
    created = api_client.post(
        "/api/v1/dashboards/",
        {"title": "Personal", "is_default": True, "family_group_id": str(family_group.id)},
        format="json",
    )
    assert created.status_code == 201
    dashboard_id = created.json()["id"]

    add = api_client.post(
        f"/api/v1/dashboards/{dashboard_id}/widgets/",
        {"widget_code": "d02.member_count", "position_x": 0, "position_y": 0},
        format="json",
    )
    assert add.status_code == 201
    widget_id = add.json()["id"]

    move = api_client.patch(
        f"/api/v1/dashboards/{dashboard_id}/widgets/{widget_id}/",
        {"position_x": 2, "position_y": 1, "width": 4, "height": 2},
        format="json",
    )
    assert move.status_code == 200
    assert move.json()["position_x"] == 2

    overview = api_client.get("/api/v1/dashboards/family-overview/")
    assert overview.status_code == 200
    assert overview.json()["hierarchy"]["active_member_count"] >= 1


@pytest.mark.django_db
def test_search_and_commands_api(api_client, family_group, account, role_assignment):
    from apps.platform.commands.models import CommandDefinition
    from apps.platform.search.services import upsert_index_entry

    upsert_index_entry(
        family_group=family_group,
        department="D02",
        object_type="person",
        object_id=str(account.person_id),
        title="Ada Appiah",
        body="member",
        required_permissions=["d02.members.view"],
    )
    CommandDefinition.objects.create(
        code="d02.open_members",
        title="Open members",
        department="D02",
        required_permissions=["d02.members.view"],
    )
    search = api_client.get("/api/v1/search/?q=Ada")
    assert search.status_code == 200
    assert search.json()["result_count"] == 1

    commands = api_client.get("/api/v1/commands/discover/")
    assert commands.status_code == 200
    assert any(c["code"] == "d02.open_members" for c in commands.json())
