"""D01 approval request visibility: the requester and active approvers only."""

from django.db.models import Q

from apps.platform.authz.record_visibility import register, valid_uuids

from .models import ApprovalRequest


@register("ApprovalRequest")
def visible_approval_requests(*, account, family_group, object_ids):
    return (
        ApprovalRequest.objects.filter(
            id__in=valid_uuids(object_ids), family_group=family_group, is_archived=False
        )
        .filter(Q(requester=account) | Q(assignments__assignee=account, assignments__is_active=True))
        .values_list("id", flat=True)
        .distinct()
    )
