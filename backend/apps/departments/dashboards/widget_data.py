"""Permission-aware widget data adapters.

Widgets never become authoritative stores; they call departmental sources.
"""

from __future__ import annotations

from apps.platform.approvals.services import open_queue_for
from apps.platform.authz.services import has_permission
from apps.platform.common.exceptions import PermissionDeniedError
from apps.departments.families.models import FamilyMembership
from apps.platform.notifications.models import Notification


ADAPTERS = {}


def register(data_source: str):
    def decorator(fn):
        ADAPTERS[data_source] = fn
        return fn

    return decorator


@register("d02.members.count")
def members_count(*, account, family_group, config):
    if not has_permission(
        account=account, family_group=family_group, permission_code="d02.members.view"
    ):
        raise PermissionDeniedError("Not authorised for member summary.")
    count = FamilyMembership.objects.filter(
        family_group=family_group,
        status=FamilyMembership.MembershipStatus.ACTIVE,
        is_archived=False,
    ).count()
    return {"label": "Active members", "value": count, "source": "d02.members.count"}


@register("d01.approvals.pending_count")
def approvals_pending(*, account, family_group, config):
    if not has_permission(
        account=account, family_group=family_group, permission_code="d01.approvals.act"
    ):
        raise PermissionDeniedError("Not authorised for approval summary.")
    count = open_queue_for(account=account, family_group=family_group).count()
    return {
        "label": "Pending approvals",
        "value": count,
        "source": "d01.approvals.pending_count",
    }


@register("d01.notifications.unread_count")
def notifications_unread(*, account, family_group, config):
    from django.utils import timezone

    count = Notification.objects.filter(
        recipient=account,
        status__in=[Notification.Status.PENDING, Notification.Status.DELIVERED],
    ).exclude(snoozed_until__gt=timezone.now()).exclude(  # snoozed ones don't count until they're back, nor ones held for later
        status=Notification.Status.PENDING, scheduled_for__gt=timezone.now()).count()
    return {
        "label": "Unread notifications",
        "value": count,
        "source": "d01.notifications.unread_count",
    }


def resolve_widget_data(*, account, family_group, data_source: str, config=None):
    adapter = ADAPTERS.get(data_source)
    if adapter is None:
        return {
            "label": data_source,
            "value": None,
            "source": data_source,
            "status": "adapter_missing",
            "note": "Departmental adapter not registered yet.",
        }
    return adapter(account=account, family_group=family_group, config=config or {})
