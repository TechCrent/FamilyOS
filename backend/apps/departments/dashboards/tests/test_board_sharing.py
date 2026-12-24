"""Batch 15, G4: sharing a board. Viewers read it with their own figures; only the owner edits; Home isn't shared."""

import pytest

from apps.departments.analytics import reports as rep
from apps.departments.dashboards import services
from apps.departments.dashboards.models import Dashboard, DashboardWidget, WidgetDefinition
from apps.departments.finance.tests.test_finance_phase2 import _client, _grant_perm, _member
from apps.platform.notifications.models import Notification


@pytest.fixture
def people(family_group):
    return {n: _member(n, family_group) for n in ("ama", "kofi", "esi")}


def _board(owner, family_group):
    board = services.create_dashboard(owner=owner, title="Money this month", family_context=family_group)
    WidgetDefinition.objects.get_or_create(
        code="d02.member_count",
        defaults={"title": "Members", "department": "D02", "data_source": "d02.members.count",
                  "required_permissions": ["d02.members.view"]},
    )
    members = services.add_widget(dashboard=board, actor=owner, widget_code="d02.member_count")
    report = rep.create_definition(account=owner, family_group=family_group, title="Kofi's tasks",
                                   source_codes=["d09.tasks.by_status"])
    private = services.add_widget(dashboard=board, actor=owner, widget_code="d19.saved_report",
                                  config={"report_id": str(report.id)})
    return board, members, private


@pytest.mark.django_db
def test_sharing_gives_read_only_access_with_the_viewers_own_figures(family_group, people):
    kofi, ama = people["kofi"], people["ama"]
    _grant_perm(kofi, family_group, "d02.members.view")
    board, members, private = _board(kofi, family_group)
    k, a = _client("kofi", family_group), _client("ama", family_group)

    # Before sharing, Ama can't open it.
    assert a.get(f"/api/v1/dashboards/{board.id}/").status_code == 403
    r = k.post(f"/api/v1/dashboards/{board.id}/shares/", {"username": "ama"}, format="json")
    assert r.status_code == 201, r.content
    assert [s["username"] for s in r.json()] == ["ama"]
    assert Notification.objects.filter(recipient=ama, title__contains="shared a board").count() == 1

    shared = a.get("/api/v1/dashboards/?shared=true").json()
    assert [b["title"] for b in shared] == ["Money this month"] and shared[0]["is_owner"] is False
    detail = a.get(f"/api/v1/dashboards/{board.id}/")
    assert detail.status_code == 200 and detail.json()["is_owner"] is False

    # Kofi sees his figures; Ama, without the members permission or the private report, sees "not available".
    assert k.get(f"/api/v1/dashboards/{board.id}/widgets/{members.id}/data/").json()["data"]["value"] is not None
    for placement in (members, private):
        data = a.get(f"/api/v1/dashboards/{board.id}/widgets/{placement.id}/data/").json()["data"]
        assert data["status"] == "not_available" and data["value"] is None
    # ...and the widgets stay on Kofi's board.
    assert DashboardWidget.objects.filter(dashboard=board).count() == 2

    # Ama can't edit, rename, delete or reshare it.
    assert a.patch(f"/api/v1/dashboards/{board.id}/", {"title": "Mine"}, format="json").status_code == 403
    assert a.delete(f"/api/v1/dashboards/{board.id}/").status_code == 403
    assert a.post(f"/api/v1/dashboards/{board.id}/widgets/", {"widget_code": "d02.member_count"}, format="json").status_code == 403
    assert a.delete(f"/api/v1/dashboards/{board.id}/widgets/{members.id}/").status_code == 403
    assert a.post(f"/api/v1/dashboards/{board.id}/shares/", {"username": "esi"}, format="json").status_code == 403
    board.refresh_from_db()
    assert board.title == "Money this month" and not board.is_archived

    # Unsharing removes access.
    assert k.delete(f"/api/v1/dashboards/{board.id}/shares/?username=ama").json() == []
    assert a.get(f"/api/v1/dashboards/{board.id}/").status_code == 403
    assert a.get(f"/api/v1/dashboards/{board.id}/widgets/{members.id}/data/").status_code == 403


@pytest.mark.django_db
def test_only_active_family_members_and_never_home(family_group, other_family, people):
    from apps.departments.families.models import FamilyMembership

    kofi = people["kofi"]
    board, _, _ = _board(kofi, family_group)
    k = _client("kofi", family_group)
    outsider = _member("yaw", other_family)
    assert k.post(f"/api/v1/dashboards/{board.id}/shares/", {"username": outsider.username}, format="json").status_code == 400
    assert k.post(f"/api/v1/dashboards/{board.id}/shares/", {"username": "kofi"}, format="json").status_code == 400
    assert k.post(f"/api/v1/dashboards/{board.id}/shares/", {"username": "nobody"}, format="json").status_code == 400
    home = Dashboard.objects.create(owner=kofi, family_context=family_group, title="Home", layout={"columns": 12, "home": True})
    assert k.post(f"/api/v1/dashboards/{home.id}/shares/", {"username": "ama"}, format="json").status_code == 400

    # A member who leaves the family loses the board even though the share is still there.
    assert k.post(f"/api/v1/dashboards/{board.id}/shares/", {"username": "esi"}, format="json").status_code == 201
    e = _client("esi", family_group)
    assert e.get(f"/api/v1/dashboards/{board.id}/").status_code == 200
    FamilyMembership.objects.filter(person=people["esi"].person).update(status=FamilyMembership.MembershipStatus.INACTIVE)
    assert services.shared_with(account=people["esi"]) == []
    with pytest.raises(Exception):
        services.board_for(dashboard_id=board.id, account=people["esi"])


@pytest.mark.django_db
def test_review_fixes_viewer_family_config_and_home_flag(family_group, other_family, people):
    from apps.departments.families.models import FamilyMembership

    kofi, ama = people["kofi"], people["ama"]
    board, members, private = _board(kofi, family_group)
    k = _client("kofi", family_group)
    k.post(f"/api/v1/dashboards/{board.id}/shares/", {"username": "ama"}, format="json")
    # Ama also belongs to another family and has that one active: the board still shows in its own family.
    FamilyMembership.objects.create(family_group=other_family, person=ama.person, status=FamilyMembership.MembershipStatus.ACTIVE)
    a_other = _client("ama", other_family)
    r = a_other.get(f"/api/v1/dashboards/{board.id}/widgets/{private.id}/data/")
    assert r.status_code == 200 and r.json()["data"]["status"] == "not_available"
    # Viewers never get the owner's widget settings.
    detail = a_other.get(f"/api/v1/dashboards/{board.id}/").json()
    assert all("config" not in w for w in detail["widgets"])
    assert any("config" in w for w in k.get(f"/api/v1/dashboards/{board.id}/").json()["widgets"])
    # A shared board can't be turned into Home.
    k.patch(f"/api/v1/dashboards/{board.id}/", {"layout": {"columns": 12, "home": True}}, format="json")
    board.refresh_from_db()
    assert not board.layout.get("home") and board.layout.get("columns") == 12
    # The owner, with another family active, is told to switch rather than shown the wrong family's figures.
    _grant_perm(kofi, other_family, "d02.members.view")
    FamilyMembership.objects.create(family_group=other_family, person=kofi.person, status=FamilyMembership.MembershipStatus.ACTIVE)
    assert _client("kofi", other_family).get(f"/api/v1/dashboards/{board.id}/widgets/{members.id}/data/").status_code == 403
