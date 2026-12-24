"""D09 task visibility, used by search, activity and notifications."""

from apps.platform.authz.record_visibility import register, valid_uuids

from .models import Task
from .services import _Context, _can_view


@register("Task")
def visible_task_ids(*, account, family_group, object_ids):
    ctx = _Context(account, family_group)
    tasks = Task.objects.filter(family_group=family_group, id__in=valid_uuids(object_ids))
    return [str(t.id) for t in tasks if _can_view(ctx, t)]
