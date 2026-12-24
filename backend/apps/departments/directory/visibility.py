"""D18 visibility for search, activity and notifications (§15)."""

from apps.platform.authz.record_visibility import register, valid_uuids

from .models import ApplicationListing, ServiceProvider
from .services import Ctx, can_see


@register("DirectoryApplication")
def visible_applications(*, account, family_group, object_ids):
    ctx = Ctx(account, family_group)
    items = ApplicationListing.objects.filter(family_group=family_group, id__in=valid_uuids(object_ids))
    return [str(x.id) for x in items if can_see(ctx, x)]


@register("DirectoryProvider")
def visible_providers(*, account, family_group, object_ids):
    ctx = Ctx(account, family_group)
    items = ServiceProvider.objects.filter(family_group=family_group, id__in=valid_uuids(object_ids))
    return [str(x.id) for x in items if can_see(ctx, x)]