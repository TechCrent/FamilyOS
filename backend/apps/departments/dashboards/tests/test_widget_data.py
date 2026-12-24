import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.platform.authn.services import login_with_password
from apps.departments.dashboards.models import WidgetDefinition
from apps.departments.dashboards.services import add_widget, create_dashboard


@pytest.mark.django_db
def test_widget_data_endpoint(
    account, membership, family_group, role_assignment
):
    widget = WidgetDefinition.objects.create(
        code="d02.member_count",
        title="Members",
        department="D02",
        data_source="d02.members.count",
        required_permissions=["d02.members.view"],
    )
    dashboard = create_dashboard(owner=account, title="Ops", family_context=family_group)
    placement = add_widget(
        dashboard=dashboard, actor=account, widget_code=widget.code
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

    response = client.get(
        f"/api/v1/dashboards/{dashboard.id}/widgets/{placement.id}/data/"
    )
    assert response.status_code == 200
    assert response.json()["data"]["value"] >= 1
    assert response.json()["data"]["source"] == "d02.members.count"
