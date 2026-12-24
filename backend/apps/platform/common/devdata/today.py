"""Home, approvals, tasks, calendar, messages and notifications."""

import datetime

from django.utils import timezone

from apps.platform.approvals.models import ApprovalAssignment, ApprovalRequest
from apps.platform.approvals.services import submit_request
from apps.departments.calendars.models import Calendar, Event
from apps.departments.calendars.services import create_calendar, create_event
from apps.platform.commands.models import CommandDefinition
from apps.departments.dashboards.models import Dashboard, DashboardTemplate, WidgetDefinition
from apps.departments.dashboards.services import add_widget, apply_template
from apps.departments.messaging.models import Conversation, ConversationMember, Message
from apps.platform.notifications.models import Notification
from apps.departments.messaging.services import create_group, direct_conversation, send_message
from apps.platform.notifications.services import create_notification
from apps.departments.tasks.models import Task
from apps.departments.tasks.services import create_task, perform_action
from apps.platform.workflows.models import WorkflowDefinition


def _when(days: int, hours: int = 10):
    moment = timezone.now() + datetime.timedelta(days=days)
    return moment.replace(hour=hours, minute=0, second=0, microsecond=0)


def seed_shell(world) -> None:
    family, ada, kwame = world.family, world.ada, world.kwame
    WidgetDefinition.objects.get_or_create(
        code="d02.member_count",
        defaults={
            "title": "Active members",
            "description": "Count of active family members",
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
        code="d01.notifications_unread",
        defaults={
            "title": "Unread notifications",
            "department": "D01",
            "data_source": "d01.notifications.unread_count",
            "required_permissions": [],
        },
    )
    layout = {
        "columns": 12,
        "widgets": ["d02.member_count", "d01.approvals_pending", "d01.notifications_unread"],
    }
    template, _ = DashboardTemplate.objects.get_or_create(
        code="personal_overview",
        defaults={
            "title": "Personal overview",
            "description": "Default personal landing template",
            "is_system": True,
            "layout": layout,
        },
    )
    if template.layout != layout:
        template.layout = layout
        template.is_system = True
        template.save(update_fields=["layout", "is_system", "updated_at"])
    for account in (ada, kwame):
        default = Dashboard.objects.filter(owner=account, is_default=True, is_archived=False).prefetch_related("widgets__widget").first()
        if default is None:
            apply_template(owner=account, template_code="personal_overview", family_context=family, is_default=True)
            continue
        if default.layout != layout or default.template_id != template.id:
            default.layout = layout
            default.template = template
            default.save(update_fields=["layout", "template", "updated_at"])
        existing = {placement.widget.code for placement in default.widgets.all()}
        for index, code in enumerate(layout["widgets"]):
            if code in existing:
                continue
            add_widget(dashboard=default, actor=account, widget_code=code, position_x=(index * 4) % 12, position_y=(index // 3) * 2)
    CommandDefinition.objects.get_or_create(
        code="d02.open_members",
        defaults={
            "title": "Open family members",
            "description": "Navigate to the family members directory",
            "department": "D02",
            "required_permissions": ["d02.members.view"],
            "operation_interface": "navigation",
            "requires_confirmation": False,
        },
    )
    CommandDefinition.objects.get_or_create(
        code="d01.open_approvals",
        defaults={
            "title": "Open approval centre",
            "department": "D01",
            "required_permissions": ["d01.approvals.act"],
            "operation_interface": "navigation",
            "requires_confirmation": False,
        },
    )
    WorkflowDefinition.objects.get_or_create(
        code="d01.cross_dept.coordination_shell",
        defaults={
            "title": "Cross-department coordination shell",
            "owning_department": "D01",
            "participating_departments": ["D02", "D05"],
            "is_enabled": False,
            "registered_by": ada,
        },
    )


def _approval(family, requester, assignee, title, summary):
    existing = ApprovalRequest.objects.filter(family_group=family, title=title).first()
    if existing:
        return existing
    req = ApprovalRequest.objects.create(
        family_group=family, department="D01", title=title, summary=summary, requester=requester,
    )
    ApprovalAssignment.objects.create(request=req, assignee=assignee)
    return submit_request(request=req, actor=requester)


def seed_today(world) -> None:
    family, ada, kwame = world.family, world.ada, world.kwame
    seed_shell(world)

    if not Task.objects.filter(family_group=family, title="Renew the Accra house insurance (Dev)").exists():
        create_task(
            account=ada, family_group=family, title="Renew the Accra house insurance (Dev)",
            description="Synthetic personal task.", due_date=timezone.localdate() + datetime.timedelta(days=21),
            assignee=ada, priority=Task.Priority.HIGH,
        )
    if not Task.objects.filter(family_group=family, title="File the Kumasi plot papers (Dev)").exists():
        overdue = create_task(
            account=ada, family_group=family, title="File the Kumasi plot papers (Dev)",
            description="Synthetic overdue task.", due_date=timezone.localdate() - datetime.timedelta(days=14),
            assignee=ada,
        )
        perform_action(account=ada, task=overdue, action="start")
    if not Task.objects.filter(family_group=family, title="Plan the family reunion (Dev)").exists():
        reunion = create_task(
            account=ada, family_group=family, title="Plan the family reunion (Dev)",
            description="Synthetic collective task.", owner_type=Task.OwnerType.FAMILY, assignee=ada,
            due_date=timezone.localdate() + datetime.timedelta(days=60),
        )
        perform_action(account=ada, task=reunion, action="start")
        perform_action(account=ada, task=reunion, action="submit")
    if not Task.objects.filter(family_group=family, title="Send reunion invitations (Dev)").exists():
        create_task(
            account=kwame, family_group=family, title="Send reunion invitations (Dev)",
            description="Synthetic task assigned to Kwame.", owner_type=Task.OwnerType.FAMILY, assignee=kwame,
        )

    personal = Calendar.objects.filter(family_group=family, name="Ada's calendar (Dev)").first()
    if personal is None:
        personal = create_calendar(
            account=ada, family_group=family, name="Ada's calendar (Dev)",
            category=Calendar.Category.PERSONAL, owner_type=Calendar.OwnerType.PERSONAL,
            visibility=Calendar.Visibility.PRIVATE, timezone_name="Africa/Accra",
            description="Synthetic personal calendar.",
        )
    shared = Calendar.objects.filter(family_group=family, name="Appiah family calendar (Dev)").first()
    if shared is None:
        shared = create_calendar(
            account=ada, family_group=family, name="Appiah family calendar (Dev)",
            category=Calendar.Category.FAMILY, owner_type=Calendar.OwnerType.FAMILY,
            visibility=Calendar.Visibility.FAMILY, timezone_name="Africa/Accra",
            description="Synthetic family calendar.",
        )
    if not Event.objects.filter(family_group=family, title="Dentist (Dev)").exists():
        create_event(
            account=ada, calendar=personal, title="Dentist (Dev)",
            starts_at=_when(-30), ends_at=_when(-30, 11), location="Accra",
            event_type=Event.EventType.APPOINTMENT, description="Synthetic past appointment.",
        )
    if not Event.objects.filter(family_group=family, title="Family lunch (Dev)").exists():
        create_event(
            account=ada, calendar=shared, title="Family lunch (Dev)",
            starts_at=_when(21), ends_at=_when(21, 14), location="Accra family house (Dev)",
            event_type=Event.EventType.GATHERING, description="Synthetic upcoming gathering.",
        )

    direct = direct_conversation(account=ada, family_group=family, other=kwame)
    if not Message.objects.filter(conversation=direct, body="Kwame, the reunion list is on the family calendar. (Dev)").exists():
        send_message(
            account=ada, conversation=direct, member=ConversationMember.objects.get(conversation=direct, account=ada),
            body="Kwame, the reunion list is on the family calendar. (Dev)",
        )
        send_message(
            account=kwame, conversation=direct, member=ConversationMember.objects.get(conversation=direct, account=kwame),
            body="I'll bring the Kumasi cousins. (Dev)",
        )
    group = Conversation.objects.filter(family_group=family, title="Accra siblings (Dev)").first()
    if group is None:
        group = create_group(
            account=ada, family_group=family, title="Accra siblings (Dev)", members=[kwame],
            category=Conversation.Category.SIBLINGS, description="Synthetic sibling thread.",
        )
    if not Message.objects.filter(conversation=group, body="Sunday lunch is confirmed. (Dev)").exists():
        send_message(
            account=ada, conversation=group, member=ConversationMember.objects.get(conversation=group, account=ada),
            body="Sunday lunch is confirmed. (Dev)",
        )

    _approval(family, kwame, ada, "Approve the reunion budget (Dev)", "Synthetic request raised by Kwame for Ada.")
    _approval(family, kwame, ada, "Approve the Kumasi plot fence (Dev)", "Synthetic request raised by Kwame for Ada.")
    _approval(family, ada, kwame, "Approve Ada's travel (Dev)", "Synthetic request raised by Ada for Kwame.")

    for title, department in (
        ("Task due: renew the house insurance (Dev)", "D09"),
        ("Approval waiting: reunion budget (Dev)", "D01"),
        ("New message from Kwame (Dev)", "D10"),
    ):
        if Notification.objects.filter(recipient=ada, title=title).exists():
            continue
        create_notification(
            recipient=ada, family_group=family, department=department, title=title,
            body="Synthetic unread notification for local development.",
        )
