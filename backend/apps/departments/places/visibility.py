"""Who may see a request (and so its log entries): whoever asked or must answer it. A private one is never seen by anyone else,
whatever role they hold, the console included; a family one is also seen by the console."""

from django.db.models import Q

from apps.platform.authz.record_visibility import register, valid_uuids

from .models import PlaceRequest


@register("PlaceRequest")
def visible_place_requests(*, account, family_group, object_ids):
    from apps.surfaces.console import manages_family

    rows = PlaceRequest.objects.filter(id__in=valid_uuids(object_ids), family_group=family_group)
    who = Q(requester=account) | Q(approval__assignments__assignee=account)
    if manages_family(account, family_group):
        who |= Q(private=False)
    return rows.filter(who).values_list("id", flat=True).distinct()
