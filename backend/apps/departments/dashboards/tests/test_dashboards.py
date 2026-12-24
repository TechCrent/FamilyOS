import pytest

from apps.platform.common.exceptions import PermissionDeniedError
from apps.departments.dashboards.models import WidgetDefinition
from apps.departments.dashboards.services import (
    add_widget,
    build_family_overview,
    create_dashboard,
    rearrange_widget,
    remove_widget,
)


@pytest.mark.django_db
def test_private_dashboard_crud(account, other_account, family_group, membership):
    WidgetDefinition.objects.create(
        code="d02.member_count",
        title="Member count",
        department="D02",
        data_source="d02.members.count",
        required_permissions=["d02.members.view"],
    )
    dashboard = create_dashboard(owner=account, title="Personal", is_default=True)
    placement = add_widget(
        dashboard=dashboard, actor=account, widget_code="d02.member_count"
    )
    rearrange_widget(
        dashboard=dashboard,
        actor=account,
        widget_placement_id=placement.id,
        position_x=1,
        position_y=2,
        width=4,
        height=2,
    )
    with pytest.raises(PermissionDeniedError):
        add_widget(
            dashboard=dashboard, actor=other_account, widget_code="d02.member_count"
        )
    remove_widget(
        dashboard=dashboard, actor=account, widget_placement_id=placement.id
    )
    assert dashboard.widgets.count() == 0


@pytest.mark.django_db
def test_family_overview_uses_available_d02_only(
    account, family_group, membership, role_assignment
):
    snapshot = build_family_overview(account=account, family_group=family_group)
    assert snapshot.hierarchy["active_member_count"] == 1
    assert "D02" in snapshot.department_summaries
    assert "D07" not in snapshot.department_summaries
