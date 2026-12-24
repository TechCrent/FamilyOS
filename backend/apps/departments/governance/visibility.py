"""D14 visibility for search, activity and notifications (§18)."""

from apps.platform.authz.record_visibility import register, valid_uuids

from .models import GovernanceBody, Instrument, Office
from .services import Ctx, can_see_body, can_see_instrument


@register("GovernanceBody")
def visible_bodies(*, account, family_group, object_ids):
    ctx = Ctx(account, family_group)
    bodies = GovernanceBody.objects.filter(family_group=family_group, id__in=valid_uuids(object_ids))
    return [str(b.id) for b in bodies if can_see_body(ctx, b)]


@register("GovernanceInstrument", "Instrument")
def visible_instruments(*, account, family_group, object_ids):
    ctx = Ctx(account, family_group)
    items = Instrument.objects.filter(family_group=family_group, id__in=valid_uuids(object_ids)).select_related("body")
    return [str(i.id) for i in items if can_see_instrument(ctx, i)]


@register("Office")
def visible_offices(*, account, family_group, object_ids):
    ctx = Ctx(account, family_group)
    offices = Office.objects.filter(family_group=family_group, id__in=valid_uuids(object_ids)).select_related("body")
    return [str(o.id) for o in offices if can_see_body(ctx, o.body)]
