"""D08 visibility, used by search, activity and notifications.

An event counts as visible only to people who may see its details; someone
who sees just 'busy' must not learn its title from search or activity.
"""

from apps.platform.authz.record_visibility import register, valid_uuids

from .models import Calendar, Event
from .services import _Context, _event_access, _level


@register("Calendar")
def visible_calendar_ids(*, account, family_group, object_ids):
    ctx = _Context(account, family_group)
    cals = Calendar.objects.filter(family_group=family_group, id__in=valid_uuids(object_ids))
    return [str(c.id) for c in cals if _level(ctx, c)]


@register("Event")
def visible_event_ids(*, account, family_group, object_ids):
    ctx = _Context(account, family_group)
    events = (
        Event.objects.filter(family_group=family_group, id__in=valid_uuids(object_ids))
        .select_related("calendar")
        .prefetch_related("organisers")
    )
    return [str(e.id) for e in events if _event_access(ctx, e)[0] == "full"]
