"""Personal dashboard and family overview foundations."""

from __future__ import annotations

from apps.platform.authz.services import has_active_membership, has_permission, user_permission_codes
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.departments.families.models import FamilyBranch, FamilyMembership

from .models import (
    Dashboard,
    DashboardSection,
    DashboardShare,
    DashboardTemplate,
    DashboardWidget,
    FamilyOverviewSnapshot,
    WidgetDefinition,
)


def create_dashboard(*, owner, title: str, is_default: bool = False, family_context=None) -> Dashboard:
    if is_default:
        Dashboard.objects.filter(owner=owner, is_default=True).update(is_default=False)
    return Dashboard.objects.create(
        owner=owner,
        title=title,
        is_default=is_default,
        family_context=family_context,
        layout={"columns": 12},
    )


def ensure_owner(*, dashboard: Dashboard, actor) -> None:
    if dashboard.owner_id != actor.id:
        raise PermissionDeniedError("Dashboards are private to their creator.")


def _still_member(account, family_group) -> bool:
    return bool(
        family_group is not None
        and getattr(account, "person_id", None)
        and has_active_membership(person=account.person, family_group=family_group)
    )


def board_for(*, dashboard_id, account, edit: bool = False) -> tuple[Dashboard, bool]:
    """The board and whether this person owns it. Owners may edit; someone it's shared with may only read, and
    only while they're still an active member of the board's family (Batch 15, G4)."""
    board = Dashboard.objects.filter(id=dashboard_id, is_archived=False).select_related("family_context").first()
    if board is not None and board.owner_id == account.id:
        return board, True
    if (
        board is not None
        and not edit
        and DashboardShare.objects.filter(dashboard=board, account=account).exists()
        and _still_member(account, board.family_context)
    ):
        return board, False
    raise PermissionDeniedError("Dashboard not found.")


def shared_with(*, account):
    """Boards other people have shared with this person, in families they still belong to."""
    boards = Dashboard.objects.filter(shares__account=account, is_archived=False).exclude(owner=account) \
        .select_related("owner", "family_context").distinct()
    return [b for b in boards if _still_member(account, b.family_context)]


def share_board(*, dashboard: Dashboard, actor, username: str) -> DashboardShare:
    from django.contrib.auth import get_user_model

    from apps.platform.notifications.services import create_notification
    from apps.surfaces.console import actor_label

    ensure_owner(dashboard=dashboard, actor=actor)
    if (dashboard.layout or {}).get("home"):
        raise ValidationPlatformError("Home is yours alone. Share another board.")
    if dashboard.family_context is None:
        raise ValidationPlatformError("Only a family board can be shared.")
    person = get_user_model().objects.filter(username=(username or "").strip()).select_related("person").first()
    if person is None or person.id == actor.id or not _still_member(person, dashboard.family_context):
        raise ValidationPlatformError("Boards can only be shared with active members of the family.")
    share, created = DashboardShare.objects.get_or_create(dashboard=dashboard, account=person)
    if created:
        create_notification(
            recipient=person,
            department="D01",
            title=f"{actor_label(actor)} shared a board with you: {dashboard.title}",
            body="It shows figures from what you can see. Find it under More > Boards.",
            family_group=dashboard.family_context,
            locked_preview="A board was shared with you",
            source_object_type="Dashboard",
            source_object_id=str(dashboard.id),
        )
    return share


def unshare_board(*, dashboard: Dashboard, actor, username: str) -> None:
    from django.contrib.auth import get_user_model

    ensure_owner(dashboard=dashboard, actor=actor)
    people = get_user_model().objects.filter(username=username)
    DashboardShare.objects.filter(dashboard=dashboard, account__in=people).delete()


def permitted_widget_catalog(*, account, family_group):
    """Return enabled widgets the account may use in this family context."""
    codes = user_permission_codes(account=account, family_group=family_group)
    visible = []
    for widget in WidgetDefinition.objects.filter(is_enabled=True, is_archived=False):
        required = widget.required_permissions or []
        if required and not all(code in codes for code in required):
            continue
        visible.append(widget)
    return visible


def add_section(*, dashboard: Dashboard, actor, title: str = "", position: int | None = None) -> DashboardSection:
    ensure_owner(dashboard=dashboard, actor=actor)
    if position is None:
        position = dashboard.sections.count()
    return DashboardSection.objects.create(
        dashboard=dashboard, title=(title or "").strip(), position=position
    )


def apply_template(
    *,
    owner,
    template_code: str,
    family_context=None,
    title: str | None = None,
    is_default: bool = False,
) -> Dashboard:
    """Create a private dashboard from a system/family template.

    Sharing remains deferred; the resulting dashboard is always owned by the caller.
    """
    try:
        template = DashboardTemplate.objects.get(code=template_code, is_archived=False)
    except DashboardTemplate.DoesNotExist as exc:
        raise ValidationPlatformError("Dashboard template not found.") from exc
    if template.family_group_id and (
        family_context is None or template.family_group_id != family_context.id
    ):
        raise PermissionDeniedError("Family template is not available in this context.")

    dashboard = create_dashboard(
        owner=owner,
        title=title or template.title,
        is_default=is_default,
        family_context=family_context,
    )
    dashboard.template = template
    dashboard.layout = template.layout or {"columns": 12}
    dashboard.save(update_fields=["template", "layout", "updated_at"])

    widget_codes = []
    layout = template.layout or {}
    if isinstance(layout.get("widgets"), list):
        widget_codes = [str(code) for code in layout["widgets"]]
    for index, code in enumerate(widget_codes):
        try:
            add_widget(
                dashboard=dashboard,
                actor=owner,
                widget_code=code,
                position_x=(index * 4) % 12,
                position_y=(index // 3) * 2,
            )
        except WidgetDefinition.DoesNotExist:
            continue
        except PermissionDeniedError:
            continue
    return dashboard


def add_widget(
    *,
    dashboard: Dashboard,
    actor,
    widget_code: str,
    position_x: int = 0,
    position_y: int = 0,
    width: int | None = None,
    height: int | None = None,
    config: dict | None = None,
) -> DashboardWidget:
    if dashboard.owner_id != actor.id:
        raise PermissionDeniedError("Dashboards are private to their creator.")
    widget = WidgetDefinition.objects.get(code=widget_code, is_enabled=True, is_archived=False)
    return DashboardWidget.objects.create(
        dashboard=dashboard,
        widget=widget,
        position_x=position_x,
        position_y=position_y,
        width=width or widget.default_width,
        height=height or widget.default_height,
        config=config or {},
    )


def remove_widget(*, dashboard: Dashboard, actor, widget_placement_id) -> None:
    if dashboard.owner_id != actor.id:
        raise PermissionDeniedError("Dashboards are private to their creator.")
    DashboardWidget.objects.filter(dashboard=dashboard, id=widget_placement_id).delete()


def rearrange_widget(
    *,
    dashboard: Dashboard,
    actor,
    widget_placement_id,
    position_x: int,
    position_y: int,
    width: int,
    height: int,
) -> DashboardWidget:
    if dashboard.owner_id != actor.id:
        raise PermissionDeniedError("Dashboards are private to their creator.")
    placement = DashboardWidget.objects.select_related("widget").get(
        dashboard=dashboard, id=widget_placement_id
    )
    wdef = placement.widget
    if width < wdef.min_width or width > wdef.max_width:
        raise ValidationPlatformError("Widget width outside allowed bounds.")
    if height < wdef.min_height or height > wdef.max_height:
        raise ValidationPlatformError("Widget height outside allowed bounds.")
    placement.position_x = position_x
    placement.position_y = position_y
    placement.width = width
    placement.height = height
    placement.save()
    return placement


def widget_data_allowed(*, account, family_group, widget: WidgetDefinition) -> bool:
    required = widget.required_permissions or []
    if not required:
        return True
    return all(
        has_permission(account=account, family_group=family_group, permission_code=code)
        for code in required
    )


def build_family_overview(*, account, family_group) -> FamilyOverviewSnapshot:
    """Permission-aware hierarchical overview from available departmental counts.

    Derived summaries only. No certainty scoring (deferred). No sensitive fields.
    """
    memberships = FamilyMembership.objects.filter(
        family_group=family_group,
        status=FamilyMembership.MembershipStatus.ACTIVE,
        is_archived=False,
    ).select_related("person", "branch")
    branches = FamilyBranch.objects.filter(family_group=family_group, is_archived=False)

    can_view_members = has_permission(
        account=account, family_group=family_group, permission_code="d02.members.view"
    )
    if not can_view_members:
        # Member and branch details are D02 information; without D02 access
        # the overview shows only the family itself (D01 v1.0 §4.4).
        hierarchy = {"family": {"id": str(family_group.id), "name": family_group.name}}
        department_summaries = {}
        return _save_overview(account, family_group, hierarchy, department_summaries)

    hierarchy = {
        "family": {"id": str(family_group.id), "name": family_group.name},
        "branches": [
            {
                "id": str(branch.id),
                "name": branch.name,
                "member_count": memberships.filter(branch=branch).count(),
            }
            for branch in branches
        ],
        "unassigned_member_count": memberships.filter(branch__isnull=True).count(),
        "active_member_count": memberships.count(),
    }
    department_summaries = {
        "D02": {
            "label": "Family and Members Management",
            "active_members": memberships.count(),
            "branches": branches.count(),
            "source": "derived_summary",
        }
    }

    # Optional authorised derived counts from implemented foundations.
    if has_permission(
        account=account, family_group=family_group, permission_code="d01.approvals.act"
    ):
        from apps.platform.approvals.services import open_queue_for

        pending = open_queue_for(account=account, family_group=family_group).count()
        department_summaries["D01"] = {
            "label": "Command Centre",
            "pending_approvals": pending,
            "source": "derived_summary",
        }

    if has_permission(
        account=account, family_group=family_group, permission_code="d05.properties.view"
    ):
        from apps.departments.properties.services import visible_properties

        department_summaries["D05"] = {
            "label": "Estate and Property Management",
            "property_count": len(visible_properties(account=account, family_group=family_group)),
            "source": "derived_summary",
        }

    from apps.departments.contacts.services import visible_contact_records
    from apps.departments.social.services import visible_relationships

    # Counts include only records this user may see under D04's and D03's own
    # rules, so a count never reveals records the user cannot open.
    department_summaries["D04"] = {
        "label": "Contacts Directory",
        "contact_count": visible_contact_records(account=account, family_group=family_group)
        .filter(family_group=family_group)
        .count(),
        "source": "derived_summary",
    }
    department_summaries["D03"] = {
        "label": "Relationships and Social Connections",
        "relationship_count": visible_relationships(account=account)
        .filter(family_group=family_group)
        .count(),
        "source": "derived_summary",
    }

    return _save_overview(account, family_group, hierarchy, department_summaries)


def _save_overview(account, family_group, hierarchy, department_summaries) -> FamilyOverviewSnapshot:
    """Keep one current snapshot per user and family instead of a new row on
    every page load."""
    FamilyOverviewSnapshot.objects.filter(
        family_group=family_group, generated_for=account
    ).delete()
    return FamilyOverviewSnapshot.objects.create(
        family_group=family_group,
        generated_for=account,
        hierarchy=hierarchy,
        department_summaries=department_summaries,
    )
