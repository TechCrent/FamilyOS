"""D17 visibility for notifications and links."""

from apps.platform.authz.record_visibility import register, valid_uuids

from .models import Household
from .services import Ctx, view_of


@register("Household")
def visible_households(*, account, family_group, object_ids):
    ctx = Ctx(account, family_group)
    households = Household.objects.filter(family_group=family_group, id__in=valid_uuids(object_ids))
    return [str(h.id) for h in households if view_of(ctx, h).level]


@register("HomeAsk")
def visible_home_asks(*, account, family_group, object_ids):
    """Whoever was asked, and whoever asked (the console and its holder count as one person, but the console is never the asker)."""
    from django.db.models import Q

    from .models import HomeAsk

    rows = HomeAsk.objects.filter(id__in=valid_uuids(object_ids), household__family_group=family_group)
    return [str(i) for i in rows.filter(Q(asked=account) | Q(asked_by=account)).values_list("id", flat=True)]
