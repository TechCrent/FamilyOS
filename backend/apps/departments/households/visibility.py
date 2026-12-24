"""D17 visibility for notifications and links."""

from apps.platform.authz.record_visibility import register, valid_uuids

from .models import Household
from .services import Ctx, view_of


@register("Household")
def visible_households(*, account, family_group, object_ids):
    ctx = Ctx(account, family_group)
    households = Household.objects.filter(family_group=family_group, id__in=valid_uuids(object_ids))
    return [str(h.id) for h in households if view_of(ctx, h).level]