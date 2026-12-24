"""D16 visibility. Education records are never put in the shared search index."""

from apps.platform.authz.record_visibility import register, valid_uuids

from .models import Enrolment
from .services import view_of, visible_enrolments


@register("Enrolment")
def visible_enrolment_ids(*, account, family_group, object_ids):
    wanted = set(valid_uuids(object_ids))
    out = []
    for e in Enrolment.objects.filter(family_group=family_group, id__in=wanted).select_related("person"):
        view = view_of(account=account, person=e.person, family_group=family_group)
        if any(x.id == e.id for x in visible_enrolments(view=view, person=e.person, family_group=family_group)):
            out.append(str(e.id))
    return out